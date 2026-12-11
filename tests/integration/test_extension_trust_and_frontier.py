"""Integration tests for Extension Trust Guard, DiscoveryFeeder robots/sitemaps, Pending Lease, and Gold Watchlist."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from dealtruth.api.app import create_app
from dealtruth.api.schemas import SnapshotIngestRequest
from dealtruth.config import Settings
from dealtruth.db.repository import (
    record_observation_interval,
    upsert_listing_and_sku,
)
from dealtruth.db.schema import (
    CrawlJob,
    IngestDeadLetter,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
)
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.models import (
    ConfidenceLevel,
    DealVerdict,
    Platform,
    PriceObservation,
    SourceType,
    TrapCode,
)
from dealtruth.platform.extension_trust import (
    evaluate_extension_snapshot,
    record_corroborated_observation,
)
from dealtruth.platform.frontier import DiscoveryFeeder
from dealtruth.platform.queue import PostgresCrawlQueue
from dealtruth.worker import scheduler


async def test_extension_trust_rejects_domain_mismatch_and_quarantines_uncorroborated_crash_price(
    tmp_path,
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'trust.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    try:
        async with sf() as s:
            # 1) Platform/domain mismatch -> rejected immediately
            mismatch_req = SnapshotIngestRequest(
                platform=Platform.SHOPEE,
                platform_item_id="12345",
                platform_sku_id="sku-1",
                title="Tai nghe Sony",
                url="https://tiki.vn/p1.html",
                original_price_vnd=5_000_000,
                selling_price_vnd=4_000_000,
                observed_at=now,
            )
            res1 = await evaluate_extension_snapshot(
                s, mismatch_req, client_fingerprint_hash="fp-a", now_utc=now, strict_clock_skew=True
            )
            assert res1.accepted is False
            assert res1.quarantine_reason == "DOMAIN_PLATFORM_MISMATCH"

            # 2) Clock skew > 600s: strict=True -> rejected TIMESTAMP_SKEW; strict=False -> 0.50 + suppress alert
            skew_req = SnapshotIngestRequest(
                platform=Platform.SHOPEE,
                platform_item_id="88201679.25912345678",
                platform_sku_id="sku-a",
                title="Loa JBL",
                url="https://shopee.vn/loa-jbl-i.88201679.25912345678",
                original_price_vnd=1_200_000,
                selling_price_vnd=900_000,
                observed_at=now - timedelta(seconds=601),
            )
            res2_strict = await evaluate_extension_snapshot(
                s, skew_req, client_fingerprint_hash="fp-a", now_utc=now, strict_clock_skew=True
            )
            assert res2_strict.accepted is False
            assert res2_strict.quarantine_reason == "TIMESTAMP_SKEW"

            res2_hist = await evaluate_extension_snapshot(
                s, skew_req, client_fingerprint_hash="fp-a", now_utc=now, strict_clock_skew=False
            )
            assert res2_hist.accepted is True
            assert res2_hist.source_confidence == 0.50
            assert res2_hist.suppress_instant_alert is True

            # Seed SKU with 30-day median selling price of 10,000,000 VND
            _, sku_id = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="88201679.999999",
                url="https://shopee.vn/dien-thoai-i.88201679.999999",
                title="Điện thoại Flagship",
                poll_mode="extension_only",
                platform_sku_id="sku-10m",
            )
            for d in (20, 15, 10, 5):
                await record_observation_interval(
                    s,
                    sku_id,
                    PriceObservation(
                        valid_from=now - timedelta(days=d),
                        original_price_vnd=12_000_000,
                        selling_price_vnd=10_000_000,
                        source_type=SourceType.EXTENSION_CAPTURE,
                        source_confidence=0.85,
                    ),
                )
            await s.commit()

            # 3) Uncorroborated 70% drop (3M vs 10M median) -> quarantined at confidence=0.30 & alert suppressed
            crash_req = SnapshotIngestRequest(
                platform=Platform.SHOPEE,
                platform_item_id="88201679.999999",
                platform_sku_id="sku-10m",
                title="Điện thoại Flagship",
                url="https://shopee.vn/dien-thoai-i.88201679.999999",
                original_price_vnd=12_000_000,
                selling_price_vnd=3_000_000,
                observed_at=now,
            )
            res3 = await evaluate_extension_snapshot(
                s, crash_req, client_fingerprint_hash="fp-client-1", now_utc=now, strict_clock_skew=True
            )
            assert res3.accepted is True
            assert res3.source_confidence == 0.30
            assert res3.suppress_instant_alert is True
            assert res3.quarantine_reason == "PRICE_ANOMALY_QUARANTINE"
            record_corroborated_observation(
                s, crash_req, client_fingerprint_hash="fp-client-1", now_utc=now
            )

            # Same client retrying the crash price must NOT self-corroborate
            res3_same = await evaluate_extension_snapshot(
                s, crash_req, client_fingerprint_hash="fp-client-1", now_utc=now + timedelta(minutes=5), strict_clock_skew=True
            )
            assert res3_same.source_confidence == 0.30
            assert res3_same.quarantine_reason == "PRICE_ANOMALY_QUARANTINE"

            # 4) Independent client confirming within ±2% inside 24h boosts confidence to 0.95
            corr_req = crash_req.model_copy(
                update={
                    "selling_price_vnd": 3_030_000,
                    "observed_at": now + timedelta(minutes=10),
                }
            )
            res4 = await evaluate_extension_snapshot(
                s, corr_req, client_fingerprint_hash="fp-client-2", now_utc=now + timedelta(minutes=10), strict_clock_skew=True
            )
            assert res4.accepted is True
            assert res4.source_confidence == 0.95
            assert res4.suppress_instant_alert is False
            assert res4.quarantine_reason is None

            # 5) DB worker_api corroboration remains active even when mem_entries is non-empty,
            #    while DB extension_capture alone (empty mem_entries) must NOT self-corroborate
            _, worker_sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="300001",
                url="https://tiki.vn/worker-corr-p300001.html",
                title="Worker Corroborated Product",
                poll_mode="worker_24x7",
                platform_sku_id="sku-wc",
            )
            await record_observation_interval(
                s,
                worker_sid,
                PriceObservation(
                    valid_from=now - timedelta(hours=1),
                    original_price_vnd=6_000_000,
                    selling_price_vnd=5_000_000,
                    source_type=SourceType.WORKER_API,
                    source_confidence=1.0,
                ),
            )
            worker_req = SnapshotIngestRequest(
                platform=Platform.TIKI,
                platform_item_id="300001",
                platform_sku_id="sku-wc",
                title="Worker Corroborated Product",
                url="https://tiki.vn/worker-corr-p300001.html",
                original_price_vnd=6_000_000,
                selling_price_vnd=5_000_000,
                observed_at=now,
            )
            # Populate mem_entries with a non-matching price from the same client
            record_corroborated_observation(
                s,
                worker_req.model_copy(update={"selling_price_vnd": 6_000_000}),
                client_fingerprint_hash="fp-same",
                now_utc=now - timedelta(minutes=30),
            )
            res_worker = await evaluate_extension_snapshot(
                s, worker_req, client_fingerprint_hash="fp-same", now_utc=now, strict_clock_skew=True
            )
            assert res_worker.source_confidence == 0.95

            _, ext_only_sid = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="88201679.555555",
                url="https://shopee.vn/ext-only-i.88201679.555555",
                title="Ext Self Corr Guard",
                poll_mode="extension_only",
                platform_sku_id="sku-ext-only",
            )
            await record_observation_interval(
                s,
                ext_only_sid,
                PriceObservation(
                    valid_from=now - timedelta(hours=1),
                    original_price_vnd=6_000_000,
                    selling_price_vnd=5_000_000,
                    source_type=SourceType.EXTENSION_CAPTURE,
                    source_confidence=0.85,
                ),
            )
            ext_only_req = SnapshotIngestRequest(
                platform=Platform.SHOPEE,
                platform_item_id="88201679.555555",
                platform_sku_id="sku-ext-only",
                title="Ext Self Corr Guard",
                url="https://shopee.vn/ext-only-i.88201679.555555",
                original_price_vnd=6_000_000,
                selling_price_vnd=5_000_000,
                observed_at=now,
            )
            res_no_self = await evaluate_extension_snapshot(
                s, ext_only_req, client_fingerprint_hash="fp-same", now_utc=now, strict_clock_skew=True
            )
            assert res_no_self.source_confidence == 0.85
    finally:
        await engine.dispose()

    # Also verify HTTP /api/v1/ingest/snapshot boundary enforcement + DLQ logging + strict header gating
    db_file = tmp_path / "trust_http.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token="tok-trust")
    with TestClient(app) as client:
        auth_headers = {"Authorization": "Bearer tok-trust"}
        ext_headers = {**auth_headers, "X-DealTruth-Client": "chrome-extension"}

        # Domain mismatch -> 422 + DLQ DOMAIN_PLATFORM_MISMATCH
        r_bad_dom = client.post(
            "/api/v1/ingest/snapshot",
            headers=ext_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "p1",
                "title": "Test",
                "url": "https://tiki.vn/p1.html",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
            },
        )
        assert r_bad_dom.status_code == 422

        # Live extension with >600s skew (+605s and -30m) -> 422 + DLQ TIMESTAMP_SKEW
        r_skew = client.post(
            "/api/v1/ingest/snapshot",
            headers=ext_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.111",
                "title": "Test Skew",
                "url": "https://shopee.vn/item-i.88201679.111",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
                "observed_at": (datetime.now(UTC) - timedelta(minutes=30)).isoformat(),
            },
        )
        assert r_skew.status_code == 422

        r_skew_future_bad = client.post(
            "/api/v1/ingest/snapshot",
            headers=ext_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.111",
                "title": "Test Future Skew Bad",
                "url": "https://shopee.vn/item-i.88201679.111",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
                "observed_at": (datetime.now(UTC) + timedelta(seconds=605)).isoformat(),
            },
        )
        assert r_skew_future_bad.status_code == 422

        # Live extension with +450s future skew (<= 600s) -> aligned and accepted (200)
        r_skew_450_ok = client.post(
            "/api/v1/ingest/snapshot",
            headers=ext_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.112",
                "title": "Test Future Skew 450s OK",
                "url": "https://shopee.vn/item-i.88201679.112",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
                "observed_at": (datetime.now(UTC) + timedelta(seconds=450)).isoformat(),
            },
        )
        assert r_skew_450_ok.status_code == 200

        # Seed 30d history (10M) for HTTP anomaly quarantine, 422 cache isolation, and identical-price upgrade
        live_now = datetime.now(UTC)
        async with client.app.state.session_factory() as s:
            http_lid, http_sid = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="88201679.777777",
                url="https://shopee.vn/laptop-i.88201679.777777",
                title="Laptop HTTP Trust Test",
                poll_mode="extension_only",
                platform_sku_id="sku-http",
                target_price_vnd=9_000_000,
            )
            for d in (20, 14, 7, 2):
                await record_observation_interval(
                    s,
                    http_sid,
                    PriceObservation(
                        valid_from=live_now - timedelta(days=d),
                        original_price_vnd=12_000_000,
                        selling_price_vnd=10_000_000,
                        source_type=SourceType.EXTENSION_CAPTURE,
                        source_confidence=0.85,
                    ),
                )
            await s.commit()

        # Client 0 sends crash price with invalid pack_quantity=600 -> rejected 422 by contract validator;
        # must NOT pollute _RECENT_CLIENT_OBSERVATIONS!
        r_rejected_contract = client.post(
            "/api/v1/ingest/snapshot",
            headers={**ext_headers, "X-Forwarded-For": "203.0.113.5", "User-Agent": "ClientZero/1.0"},
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.777777",
                "platform_sku_id": "sku-http",
                "title": "Laptop HTTP Trust Test",
                "url": "https://shopee.vn/laptop-i.88201679.777777",
                "pack_quantity": 600.0,
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": live_now.isoformat(),
            },
        )
        assert r_rejected_contract.status_code == 422

        # Client 1 sends crash price (3M vs 10M) -> still quarantined at 0.30 (not corroborated by rejected Client 0!)
        r_crash = client.post(
            "/api/v1/ingest/snapshot",
            headers={**ext_headers, "X-Forwarded-For": "203.0.113.10", "User-Agent": "ClientOne/1.0"},
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.777777",
                "platform_sku_id": "sku-http",
                "title": "Laptop HTTP Trust Test",
                "url": "https://shopee.vn/laptop-i.88201679.777777",
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": (live_now + timedelta(seconds=20)).isoformat(),
            },
        )
        assert r_crash.status_code == 200
        assert r_crash.json()["alert_sent"] is False

        async with client.app.state.session_factory() as s:
            l_crash = await s.get(TrackedListing, http_lid)
            assert l_crash is not None and l_crash.source_trust_score == 0.30

        # Client 2 (different fingerprint) confirms IDENTICAL 3_000_000 price -> PriceInterval.source_confidence upgrades 0.30 -> 0.95
        r_corr = client.post(
            "/api/v1/ingest/snapshot",
            headers={**ext_headers, "X-Forwarded-For": "203.0.113.20", "User-Agent": "ClientTwo/1.0"},
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.777777",
                "platform_sku_id": "sku-http",
                "title": "Laptop HTTP Trust Test",
                "url": "https://shopee.vn/laptop-i.88201679.777777",
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": (live_now + timedelta(seconds=60)).isoformat(),
            },
        )
        assert r_corr.status_code == 200
        async with client.app.state.session_factory() as s:
            l_corr = await s.get(TrackedListing, http_lid)
            assert l_corr is not None and l_corr.source_trust_score == 0.95
            latest_conf = await s.scalar(
                select(PriceInterval.source_confidence)
                .where(PriceInterval.sku_id == http_sid)
                .order_by(PriceInterval.last_confirmed_at.desc())
                .limit(1)
            )
            assert latest_conf == 0.95

    engine_check = create_db_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        sf_check = create_session_factory(engine_check)
        async with sf_check() as s:
            codes = list((await s.scalars(select(IngestDeadLetter.error_code).order_by(IngestDeadLetter.id.asc()))).all())
            assert codes == [
                "DOMAIN_PLATFORM_MISMATCH",
                "TIMESTAMP_SKEW",
                "TIMESTAMP_SKEW",
                "CONTRACT_VALIDATION_ERROR",
                "PRICE_ANOMALY_QUARANTINE",
            ]
    finally:
        await engine_check.dispose()


async def test_discovery_feeder_respects_robots_disallow_and_dedupes_sitemap(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'feeder_sitemap.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    now_utc = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)

    sitemap_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://cellphones.com.vn/private/x</loc></url>
      <url><loc>https://cellphones.com.vn/iphone-16-pro-128gb.html</loc></url>
      <url><loc>https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5.html</loc></url>
    </urlset>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, text=sitemap_xml)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    try:
        async with httpx.AsyncClient(transport=transport) as http_client:
            feeder = DiscoveryFeeder(queue=queue, http_client=http_client)
            robots_txt = "User-agent: *\nDisallow: /private/\n"
            async with sf() as s:
                first_count = await feeder.feed_sitemap_urls(
                    s,
                    "https://cellphones.com.vn/sitemap.xml",
                    Platform.CELLPHONES,
                    robots_txt=robots_txt,
                    now_utc=now_utc,
                )
                assert first_count == 2

                second_count = await feeder.feed_sitemap_urls(
                    s,
                    "https://cellphones.com.vn/sitemap.xml",
                    Platform.CELLPHONES,
                    robots_txt=robots_txt,
                    now_utc=now_utc,
                )
                assert second_count == 0
                await s.commit()

        async with sf() as s:
            urls = list((await s.scalars(select(CrawlJob.target_url).order_by(CrawlJob.id.asc()))).all())
            assert urls == [
                "https://cellphones.com.vn/iphone-16-pro-128gb.html",
                "https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5.html",
            ]
    finally:
        await engine.dispose()


async def test_extension_pending_prioritizes_hot_and_stamps_5min_lease(tmp_path) -> None:
    db_file = tmp_path / "ext_pending.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token="tok-pending")
    base_ts = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)

    with TestClient(app) as client:
        # Seed 3 extension_only listings directly: cold, warm, hot
        async with client.app.state.session_factory() as s:
            cold_lid, cold_sid = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="100.1",
                url="https://shopee.vn/cold-i.100.1",
                title="Cold Listing",
                poll_mode="extension_only",
            )
            warm_lid, warm_sid = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="100.2",
                url="https://shopee.vn/warm-i.100.2",
                title="Warm Listing",
                poll_mode="extension_only",
            )
            hot_lid, hot_sid = await upsert_listing_and_sku(
                s,
                platform="lazada",
                platform_item_id="i200",
                url="https://www.lazada.vn/products/hot-i200.html",
                title="Hot Listing",
                poll_mode="extension_only",
            )
            for lid, tier in ((cold_lid, "cold"), (warm_lid, "warm"), (hot_lid, "hot")):
                l_obj = await s.get(TrackedListing, lid)
                assert l_obj is not None
                l_obj.crawl_tier = tier
            await record_observation_interval(
                s,
                cold_sid,
                PriceObservation(valid_from=base_ts, original_price_vnd=500_000, selling_price_vnd=450_000),
            )
            await record_observation_interval(
                s,
                warm_sid,
                PriceObservation(valid_from=base_ts, original_price_vnd=500_000, selling_price_vnd=450_000),
            )
            await record_observation_interval(
                s,
                hot_sid,
                PriceObservation(valid_from=base_ts, original_price_vnd=500_000, selling_price_vnd=450_000),
            )
            await s.commit()

        headers = {"Authorization": "Bearer tok-pending"}
        r1 = client.get("/api/v1/extension/pending", params={"limit": 2}, headers=headers)
        assert r1.status_code == 200
        items1 = r1.json()
        assert [it["title"] for it in items1] == ["Hot Listing", "Warm Listing"]

        # Verify extension_claimed_until was stamped (~5 minutes ahead)
        async def _check_leases() -> None:
            async with client.app.state.session_factory() as s:
                hot_obj = await s.get(TrackedListing, hot_lid)
                warm_obj = await s.get(TrackedListing, warm_lid)
                cold_obj = await s.get(TrackedListing, cold_lid)
                assert hot_obj is not None and hot_obj.extension_claimed_until is not None
                assert warm_obj is not None and warm_obj.extension_claimed_until is not None
                assert cold_obj is not None and cold_obj.extension_claimed_until is None

        await _check_leases()

        # Immediate second call skips leased hot & warm listings and returns only cold
        r2 = client.get("/api/v1/extension/pending", params={"limit": 2}, headers=headers)
        assert r2.status_code == 200
        items2 = r2.json()
        assert [it["title"] for it in items2] == ["Cold Listing"]


async def test_watchlist_reads_materialized_gold_snapshot_and_scheduler_registers_frontier_jobs(
    tmp_path,
) -> None:
    db_file = tmp_path / "gold_watchlist.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token="tok-gold")
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    with TestClient(app) as client:
        async with client.app.state.session_factory() as s:
            _, gold_sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="gold-1",
                url="https://tiki.vn/gold-p1.html",
                title="Gold Materialized Product",
                poll_mode="worker_24x7",
            )
            # Insert an intentionally distinct Gold snapshot without writing PriceInterval
            # so /api/v1/watchlist proves it serves directly from sku_deal_snapshots
            s.add(
                SkuDealSnapshot(
                    sku_id=gold_sid,
                    verdict=DealVerdict.GENUINE_DEEP_DEAL.value,
                    confidence=ConfidenceLevel.HIGH.value,
                    effective_public_price_vnd=4_500_000,
                    selling_price_vnd=4_800_000,
                    original_price_vnd=6_000_000,
                    conditional_promo_price_vnd=4_200_000,
                    old_normal_price_vnd=5_500_000,
                    min_30d_price_vnd=4_500_000,
                    min_90d_price_vnd=4_400_000,
                    delta_vs_old_vnd=-1_000_000,
                    delta_vs_old_pct=-18.18,
                    traps_json=[TrapCode.T1_MSRP_INFLATION.value],
                    summary_vi="Gold snapshot materialized summary",
                    clean_observed_days=28.4,
                    peer_count=2,
                    peer_min_price_vnd=4_700_000,
                    peer_min_shop="CellphoneS",
                    last_observed_at=now,
                    computed_at=now,
                )
            )
            # Second SKU has PriceInterval only (no Gold row) -> tests fallback path
            _, fallback_sid = await upsert_listing_and_sku(
                s,
                platform="cellphones",
                platform_item_id="fb-2",
                url="https://cellphones.com.vn/fb-2.html",
                title="Fallback Dynamic Product",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                fallback_sid,
                PriceObservation(
                    valid_from=now,
                    original_price_vnd=2_000_000,
                    selling_price_vnd=1_800_000,
                    source_type=SourceType.WORKER_HTML,
                ),
            )
            await s.commit()

        wl_resp = client.get("/api/v1/watchlist")
        assert wl_resp.status_code == 200
        by_id = {item["sku_id"]: item for item in wl_resp.json()}
        assert by_id[gold_sid]["verdict"] == "GENUINE_DEEP_DEAL"
        assert by_id[gold_sid]["effective_public_price_vnd"] == 4_500_000
        assert by_id[gold_sid]["clean_observed_days"] == 28
        assert by_id[gold_sid]["traps"] == ["T1_MSRP_INFLATION"]
        assert by_id[gold_sid]["summary_vi"] == "Gold snapshot materialized summary"
        assert by_id[gold_sid]["peer_min_shop"] == "CellphoneS"

        assert by_id[fallback_sid]["verdict"] == "INSUFFICIENT_HISTORY"
        assert by_id[fallback_sid]["selling_price_vnd"] == 1_800_000

        # Verify configure_scheduler registers both legacy jobs and new Task 3 frontier/runner/reaper jobs
        now_vn = datetime(2026, 12, 11, 8, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
        sched = scheduler.configure_scheduler(
            client.app.state.session_factory, Settings(), now_vn=now_vn
        )
        expected_ids = {
            "regular_worker_poll",
            "peak_double_day_0",
            "peak_double_day_12",
            "peak_double_day_20",
            "pre_0h_digest",
            "accesstrade_voucher_sync",
            "accesstrade_campaign_sync",
            "golden_hour_broadcast_8",
            "golden_hour_broadcast_11",
            "golden_hour_broadcast_19",
            "golden_hour_broadcast_23",
            "frontier_enqueue",
            "crawl_runner_batch",
            "lease_reaper",
        }
        registered_ids = {job.id for job in sched.get_jobs()}
        assert expected_ids.issubset(registered_ids)
        for new_id in ("frontier_enqueue", "crawl_runner_batch", "lease_reaper"):
            job = sched.get_job(new_id)
            assert job is not None
            assert job.misfire_grace_time == 1800
            assert job.coalesce is True
            assert job.max_instances == 1

        # Verify import_backfill refreshes sku_deal_snapshots so Gold watchlist stays up-to-date
        bf_records = [
            {
                "timestamp": (now - timedelta(days=d)).isoformat(),
                "selling_price_vnd": 2_500_000,
                "original_price_vnd": 2_900_000,
            }
            for d in range(35, 0, -1)
        ]
        bf_resp = client.post(
            "/api/v1/backfill/import",
            headers={"Authorization": "Bearer tok-gold"},
            json={"sku_id": fallback_sid, "records": bf_records},
        )
        assert bf_resp.status_code == 200
        assert bf_resp.json()["analysis"]["verdict"] == "GENUINE_DEEP_DEAL"

        async def _check_gold_refreshed() -> None:
            async with client.app.state.session_factory() as s:
                snap = await s.get(SkuDealSnapshot, fallback_sid)
                assert snap is not None
                assert snap.verdict == "GENUINE_DEEP_DEAL"
                assert snap.selling_price_vnd == 1_800_000

        await _check_gold_refreshed()
        wl_after = {item["sku_id"]: item for item in client.get("/api/v1/watchlist").json()}
        assert wl_after[fallback_sid]["verdict"] == "GENUINE_DEEP_DEAL"


async def test_legacy_poll_and_manual_poll_refresh_gold_snapshots(tmp_path, monkeypatch) -> None:
    from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
    from dealtruth.api import routes as routes_mod

    db_file = tmp_path / "gold_refresh_polls.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token="tok-poll")
    now = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)
    poll_price = {"val": 420_000}

    async def fake_tiki_fetch(item_id: str, url: str = "", client=None) -> AdapterFetchResult:
        ts = now if poll_price["val"] == 420_000 else now + timedelta(hours=1)
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=item_id,
                    platform_sku_id="default",
                    title="Tiki Poll Gold Item",
                    shop_name="Tiki Trading",
                    is_official_mall=True,
                    url=url or f"https://tiki.vn/p{item_id}.html",
                    observation=PriceObservation(
                        valid_from=ts,
                        original_price_vnd=650_000,
                        selling_price_vnd=poll_price["val"],
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    async def _fast_sleep(_sec: float) -> None:
        return None

    monkeypatch.setattr(routes_mod, "fetch_tiki_product", fake_tiki_fetch)
    monkeypatch.setattr(scheduler, "fetch_tiki_product", fake_tiki_fetch)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _fast_sleep)

    with TestClient(app) as client:
        async with client.app.state.session_factory() as s:
            _, sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="55501",
                url="https://tiki.vn/gold-poll-p55501.html",
                title="Tiki Poll Gold Item",
                poll_mode="worker_24x7",
            )
            for d in range(35, 0, -1):
                await record_observation_interval(
                    s,
                    sid,
                    PriceObservation(
                        valid_from=now - timedelta(days=d),
                        original_price_vnd=650_000,
                        selling_price_vnd=500_000,
                        source_type=SourceType.BACKFILL_IMPORT,
                    ),
                )
            await s.commit()

        # 1) Manual poll refreshes Gold snapshot & watchlist immediately
        r_poll = client.post(
            f"/api/v1/skus/{sid}/poll", headers={"Authorization": "Bearer tok-poll"}
        )
        assert r_poll.status_code == 200
        wl1 = {it["sku_id"]: it for it in client.get("/api/v1/watchlist").json()}
        assert wl1[sid]["selling_price_vnd"] == 420_000
        assert wl1[sid]["verdict"] == "GENUINE_DEEP_DEAL"

        # 2) Legacy poll_worker_listings_once refreshes Gold snapshot & watchlist immediately
        poll_price["val"] = 390_000
        stats = await scheduler.poll_worker_listings_once(client.app.state.session_factory)
        assert stats["ok"] == 1
        wl2 = {it["sku_id"]: it for it in client.get("/api/v1/watchlist").json()}
        assert wl2[sid]["selling_price_vnd"] == 390_000
        assert wl2[sid]["verdict"] == "GENUINE_DEEP_DEAL"
