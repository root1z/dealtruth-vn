"""Unit tests for tiered crawl frontier classification, due-listing enqueueing, and discovery feeding."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.adapters.discovery import DiscoveredProduct
from dealtruth.db.repository import upsert_listing_and_sku
from dealtruth.db.schema import CrawlJob, TrackedListing, TrackedSku
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.models import Platform, PriceObservation, SourceType
from dealtruth.platform import frontier as frontier_mod
from dealtruth.platform import runner as runner_mod
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.frontier import (
    CrawlTier,
    DiscoveryFeeder,
    classify_listing_tier,
    compute_next_poll_at,
    enqueue_due_listings,
)
from dealtruth.platform.queue import PostgresCrawlQueue
from dealtruth.platform.rate_limiter import AsyncDomainRateLimiter
from dealtruth.platform.runner import AsyncCrawlRunner
from dealtruth.worker.scheduler import _frontier_enqueue_job, _lease_reaper_job


def test_tier_classification_and_double_day_cadence() -> None:
    assert classify_listing_tier(True, False, 0, 30.0, 20.0) == CrawlTier.HOT
    assert classify_listing_tier(False, True, 0, 30.0, 20.0) == CrawlTier.HOT
    assert classify_listing_tier(False, False, 3, 30.0, 20.0) == CrawlTier.HOT
    assert classify_listing_tier(False, False, 0, 10.0, 20.0) == CrawlTier.WARM
    assert classify_listing_tier(False, False, 0, 30.0, 10.0) == CrawlTier.WARM
    assert classify_listing_tier(False, False, 0, 30.0, 20.0) == CrawlTier.COLD

    # 12.12 00:05 VN == 2026-12-11 17:05 UTC (double-day peak hour 0h -> HOT 15m <= 30m)
    peak_utc = datetime(2026, 12, 11, 17, 5, tzinfo=UTC)
    assert compute_next_poll_at(CrawlTier.HOT, peak_utc) - peak_utc == timedelta(minutes=15)
    assert compute_next_poll_at(CrawlTier.WARM, peak_utc) - peak_utc == timedelta(hours=4)

    # 12.12 09:00 VN == 2026-12-12 02:00 UTC (campaign day non-peak hour -> HOT 30m)
    campaign_non_peak_utc = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)
    assert compute_next_poll_at(CrawlTier.HOT, campaign_non_peak_utc) - campaign_non_peak_utc == timedelta(
        minutes=30
    )

    # Normal day 2026-12-08 10:00 VN == 2026-12-08 03:00 UTC
    normal_utc = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    assert compute_next_poll_at(CrawlTier.HOT, normal_utc) - normal_utc == timedelta(minutes=60)
    assert compute_next_poll_at(CrawlTier.WARM, normal_utc) - normal_utc == timedelta(hours=6)
    assert compute_next_poll_at(CrawlTier.COLD, normal_utc) - normal_utc == timedelta(hours=24)


async def test_enqueue_due_listings_updates_next_poll_and_skips_disallowed_platforms(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'frontier_due.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    normal_utc = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)

    try:
        async with sf() as s:
            tiki_lid, tiki_sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="111",
                url="https://www.tiki.vn/san-pham-p111.html",
                title="Tiki Target Item",
                poll_mode="worker_24x7",
                target_price_vnd=900_000,
            )
            future_lid, _ = await upsert_listing_and_sku(
                s,
                platform="cellphones",
                platform_item_id="cps-future",
                url="https://cellphones.com.vn/cps-future.html",
                title="Future Poll Item",
                poll_mode="worker_24x7",
            )
            future_obj = await s.get(TrackedListing, future_lid)
            assert future_obj is not None
            future_obj.next_poll_at = normal_utc + timedelta(hours=2)

            # Even if misconfigured as worker_24x7, shopee/lazada/tiktok_shop must never enter worker queue
            shopee_lid, _ = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="shp-bad",
                url="https://shopee.vn/item-i.1.2",
                title="Shopee Item",
                poll_mode="worker_24x7",
            )
            unwatched_lid, unwatched_sid = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="fpt-off",
                url="https://fptshop.com.vn/dien-thoai/test",
                title="Unwatched FPT Item",
                poll_mode="worker_24x7",
            )
            unwatched_sku = await s.get(TrackedSku, unwatched_sid)
            assert unwatched_sku is not None
            unwatched_sku.watch_active = False
            await s.commit()

        async with sf() as s:
            enqueued = await enqueue_due_listings(s, queue, now_utc=normal_utc, limit=100)
            assert enqueued == 1
            # Immediate second call finds 0 due listings because next_poll_at was stamped
            assert await enqueue_due_listings(s, queue, now_utc=normal_utc, limit=100) == 0
            await s.commit()

        async with sf() as s:
            jobs = (
                await s.execute(
                    select(
                        CrawlJob.job_type,
                        CrawlJob.dedupe_key,
                        CrawlJob.listing_id,
                        CrawlJob.domain_host,
                        CrawlJob.crawl_tier,
                        CrawlJob.priority,
                    )
                )
            ).all()
            assert len(jobs) == 1
            assert jobs[0].job_type == "sku_refresh"
            assert jobs[0].listing_id == tiki_lid
            assert jobs[0].dedupe_key.startswith(f"sku_refresh:{tiki_lid}:")
            assert jobs[0].domain_host == "tiki.vn"
            assert jobs[0].crawl_tier == "hot"
            assert jobs[0].priority == 10

            tiki_listing = await s.get(TrackedListing, tiki_lid)
            assert tiki_listing is not None
            assert tiki_listing.next_poll_at is not None
            assert tiki_listing.next_poll_at.replace(tzinfo=UTC) == normal_utc + timedelta(minutes=60)
            assert tiki_listing.crawl_tier == "hot"

            shopee_listing = await s.get(TrackedListing, shopee_lid)
            assert shopee_listing is not None and shopee_listing.next_poll_at is None

            unwatched_listing = await s.get(TrackedListing, unwatched_lid)
            assert unwatched_listing is not None and unwatched_listing.next_poll_at is None
            _ = tiki_sid
    finally:
        await engine.dispose()


async def test_discovery_feeder_tiki_queries_and_shopee_affiliate_offers(tmp_path, monkeypatch) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'feeder_api.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    now_utc = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)

    async def fake_search_tiki(query: str, limit: int = 12, category: str = "tech_appliance", client=None):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="276118815",
                title="Tai nghe Sony WH-1000XM5",
                url="https://www.tiki.vn/tai-nghe-sony-p276118815.html",
                shop_name="Tiki Trading",
                is_official_mall=True,
                selling_price_vnd=5_490_000,
                original_price_vnd=6_990_000,
                discount_rate_pct=21,
                rating_average=4.9,
                quantity_sold=120,
                thumbnail_url="",
                category=category,
            )
        ]

    async def fake_shopee_offers(app_id: str, secret: str, keyword: str = "", limit: int = 10, *, client=None):
        return [
            {
                "item_id": "25912345678",
                "product_name": "Loa Bluetooth JBL Go 4",
                "shop_name": "JBL Official",
                "price_min_vnd": 890_000,
                "commission_rate_pct": 8.0,
                "seller_commission_rate_pct": 5.0,
                "shopee_commission_rate_pct": 3.0,
                "image_url": "",
                "product_link": "https://shopee.vn/product-i.88201679.25912345678",
                "offer_link": "https://s.shopee.vn/abc",
            }
        ]

    monkeypatch.setattr(frontier_mod, "search_tiki_catalog", fake_search_tiki)
    monkeypatch.setattr(frontier_mod, "fetch_shopee_xtra_offers", fake_shopee_offers)

    try:
        feeder = DiscoveryFeeder(queue=queue)
        async with sf() as s:
            tiki_cnt = await feeder.feed_tiki_queries(
                s, [("sony xm5", "tech_appliance", 2)], now_utc=now_utc
            )
            assert tiki_cnt == 1
            assert (
                await feeder.feed_tiki_queries(s, [("sony xm5", "tech_appliance", 2)], now_utc=now_utc)
                == 0
            )

            shp_cnt = await feeder.feed_shopee_affiliate_offers(
                s, "app-id", "app-secret", limit=10, now_utc=now_utc
            )
            assert shp_cnt == 1
            assert (
                await feeder.feed_shopee_affiliate_offers(
                    s, "app-id", "app-secret", limit=10, now_utc=now_utc
                )
                == 0
            )
            await s.commit()

        async with sf() as s:
            rows = (
                await s.execute(
                    select(CrawlJob.job_type, CrawlJob.platform, CrawlJob.domain_host)
                    .order_by(CrawlJob.id.asc())
                )
            ).all()
            assert [(r.job_type, r.platform, r.domain_host) for r in rows] == [
                ("catalog_search", "tiki", "tiki.vn"),
                ("affiliate_feed", "shopee", "open-api.affiliate.shopee.vn"),
            ]

        # Smoke-check scheduler job wrappers run cleanly
        assert await _frontier_enqueue_job(sf) == 0
        assert await _lease_reaper_job(sf) == {"requeued": 0, "dead_lettered": 0}

        # AsyncCrawlRunner processes catalog_search but skips affiliate_feed so Shopee offers never dead-letter
        async def fake_tiki_product(item_id: str, url: str = "", client=None) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.TIKI,
                        platform_item_id=item_id,
                        platform_sku_id="default",
                        title="Tai nghe Sony WH-1000XM5",
                        url=url or f"https://tiki.vn/p{item_id}.html",
                        observation=PriceObservation(
                            valid_from=now_utc,
                            original_price_vnd=6_990_000,
                            selling_price_vnd=5_490_000,
                            source_type=SourceType.WORKER_API,
                        ),
                    )
                ],
            )

        monkeypatch.setattr(runner_mod, "fetch_tiki_product", fake_tiki_product)
        async with AsyncCrawlRunner(
            sf,
            queue,
            AsyncDomainRateLimiter(),
            DomainCircuitBreaker(),
        ) as runner:
            batch_stats = await runner.run_batch_once("w-test", batch_size=10, now_utc=now_utc)
        assert batch_stats["claimed"] == 1
        assert batch_stats["ok"] == 1
        async with sf() as s:
            aff_status = await s.scalar(
                select(CrawlJob.status).where(CrawlJob.job_type == "affiliate_feed")
            )
            assert aff_status == "queued"
    finally:
        await engine.dispose()


async def test_enqueue_due_listings_does_not_starve_active_behind_inactive_skus(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'frontier_starve.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    normal_utc = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)

    try:
        async with sf() as s:
            # Seed 5 inactive listings first (lower IDs, next_poll_at=None)
            for idx in range(5):
                _, sid = await upsert_listing_and_sku(
                    s,
                    platform="tiki",
                    platform_item_id=f"inactive-{idx}",
                    url=f"https://tiki.vn/inactive-p{idx}.html",
                    title=f"Inactive {idx}",
                    poll_mode="worker_24x7",
                )
                sku = await s.get(TrackedSku, sid)
                assert sku is not None
                sku.watch_active = False

            # Seed 1 active listing after them
            active_lid, _ = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="active-999",
                url="https://tiki.vn/active-p999.html",
                title="Active Item",
                poll_mode="worker_24x7",
            )
            await s.commit()

        # With limit=2, active listing must NOT be starved behind the 5 inactive listings
        async with sf() as s:
            enqueued = await enqueue_due_listings(s, queue, now_utc=normal_utc, limit=2)
            assert enqueued == 1
            await s.commit()

        async with sf() as s:
            job_lids = list((await s.scalars(select(CrawlJob.listing_id))).all())
            assert job_lids == [active_lid]
    finally:
        await engine.dispose()
