"""Integration tests for repository interval safety, WAF recovery, and worker scheduler."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.db.repository import (
    load_sku_observations,
    record_observation_interval,
    upsert_listing_and_sku,
)
from dealtruth.db.schema import IngestDeadLetter, PriceInterval, TrackedListing, TrackedSku
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.models import Platform, PriceObservation, SourceType
from dealtruth.worker import scheduler


async def test_repository_waf_recovery_out_of_order_and_old_cutoff(tmp_path):
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'repo.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)

    async with sf() as session:
        lid, sid = await upsert_listing_and_sku(
            session,
            platform="tiki",
            platform_item_id="t1",
            url="https://tiki.vn/old.html",
            title="t1",
            poll_mode="worker_24x7",
            target_price_vnd=400_000,
            alert_min_discount_pct=10.0,
        )
        listing = await session.get(TrackedListing, lid)
        assert listing is not None
        listing.poll_mode = "needs_extension_capture"
        listing.last_error_code = "WAF_BLOCKED"
        await session.flush()

        # Subsequent capture restores worker_24x7 and updates URL/target_price/min_discount
        await upsert_listing_and_sku(
            session,
            platform="tiki",
            platform_item_id="t1",
            url="https://tiki.vn/new.html",
            title="Real Tiki Title",
            poll_mode="worker_24x7",
            target_price_vnd=350_000,
            alert_min_discount_pct=12.0,
        )
        listing_after = await session.get(TrackedListing, lid)
        sku_after = await session.get(TrackedSku, sid)
        assert listing_after is not None and listing_after.poll_mode == "worker_24x7"
        assert listing_after.url == "https://tiki.vn/new.html"
        assert listing_after.title == "Real Tiki Title"
        assert listing_after.last_error_code is None
        assert sku_after is not None and sku_after.target_price_vnd == 350_000
        assert sku_after.alert_min_discount_pct == 12.0

        # Out-of-order insert never shifts last_confirmed_at backward or overlaps next interval
        await record_observation_interval(
            session,
            sid,
            PriceObservation(valid_from=now - timedelta(days=3), original_price_vnd=500_000, selling_price_vnd=450_000),
        )
        iv_id = await record_observation_interval(
            session,
            sid,
            PriceObservation(valid_from=now - timedelta(days=2), original_price_vnd=500_000, selling_price_vnd=450_000),
        )
        iv_id2 = await record_observation_interval(
            session,
            sid,
            PriceObservation(
                valid_from=now - timedelta(days=2, hours=12),
                original_price_vnd=500_000,
                selling_price_vnd=450_000,
            ),
        )
        assert iv_id2 == iv_id
        iv_obj = await session.get(PriceInterval, iv_id)
        assert iv_obj is not None
        assert iv_obj.last_confirmed_at.replace(tzinfo=UTC) == now - timedelta(days=2)

        # Backfill inserted before existing live point clamps valid_to cleanly
        bf_id = await record_observation_interval(
            session,
            sid,
            PriceObservation(
                valid_from=now - timedelta(days=4),
                valid_to=now - timedelta(days=1),
                original_price_vnd=500_000,
                selling_price_vnd=440_000,
                source_type=SourceType.BACKFILL_IMPORT,
            ),
        )
        bf_obj = await session.get(PriceInterval, bf_id)
        assert bf_obj is not None
        assert bf_obj.valid_to.replace(tzinfo=UTC) <= now - timedelta(days=3)

        # Historical data > 90 days ago still loads anchored to SKU's latest valid_to
        _, old_sid = await upsert_listing_and_sku(
            session, platform="tiki", platform_item_id="old95", url="https://tiki.vn/old95.html"
        )
        await record_observation_interval(
            session,
            old_sid,
            PriceObservation(
                valid_from=datetime(2025, 1, 10, tzinfo=UTC),
                original_price_vnd=500_000,
                selling_price_vnd=400_000,
            ),
        )
        loaded_old = await load_sku_observations(session, old_sid)
        assert len(loaded_old) == 1
        await session.commit()

    await engine.dispose()


async def test_scheduler_dec31_label_and_per_listing_exception_isolation(tmp_path, monkeypatch):
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'sched.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)

    # Dec 31 23:30 VN -> label must be 1.1 (not 32.12)
    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            base = datetime(2026, 12, 31, 23, 30, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
            return base.astimezone(tz) if tz else base.astimezone(UTC)

    monkeypatch.setattr(scheduler, "datetime", _FixedDatetime)
    digest = await scheduler.run_pre_0h_digest(sf, force=False)
    assert "1.1]" in digest
    assert "32.12" not in digest

    # Poll exception on listing 1 is isolated to dead-letter while listing 2 still succeeds
    monkeypatch.setattr(scheduler, "datetime", datetime)
    async with sf() as session:
        await upsert_listing_and_sku(
            session, platform="tiki", platform_item_id="bad-1", url="https://tiki.vn/bad-1.html", poll_mode="worker_24x7"
        )
        await upsert_listing_and_sku(
            session, platform="tiki", platform_item_id="good-2", url="https://tiki.vn/good-2.html", poll_mode="worker_24x7"
        )
        await session.commit()

    async def _fake_tiki_fetch(item_id: str, url: str = "") -> AdapterFetchResult:
        if item_id == "bad-1":
            raise RuntimeError("boom network")
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id="good-2",
                    platform_sku_id="good-2-sku",
                    title="Good Tiki Item",
                    url=url,
                    observation=PriceObservation(
                        valid_from=datetime.now(UTC),
                        original_price_vnd=600_000,
                        selling_price_vnd=500_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    async def _fast_sleep(_sec: float) -> None:
        return None

    monkeypatch.setattr(scheduler.asyncio, "sleep", _fast_sleep)
    monkeypatch.setattr(scheduler, "fetch_tiki_product", _fake_tiki_fetch)
    stats = await scheduler.poll_worker_listings_once(sf)
    assert stats["polled"] == 2
    assert stats["errors"] == 1
    assert stats["ok"] == 1

    async with sf() as session:
        dls = (await session.scalars(select(IngestDeadLetter))).all()
        assert len(dls) == 1
        assert "boom network" in dls[0].error_reason

    await engine.dispose()


async def test_configure_scheduler_sets_misfire_grace_and_immediate_startup_poll(tmp_path):
    from dealtruth.config import Settings

    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'sched_cfg.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    now_vn = datetime(2026, 12, 11, 8, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))

    sched = scheduler.configure_scheduler(sf, Settings(), now_vn=now_vn)
    reg = sched.get_job("regular_worker_poll")
    assert reg is not None
    assert reg.misfire_grace_time == 3600
    assert reg.coalesce is True
    assert reg.max_instances == 1
    assert reg.next_run_time == now_vn

    for job_id in ("accesstrade_voucher_sync", "accesstrade_campaign_sync", "pre_0h_digest", "peak_double_day_0"):
        job = sched.get_job(job_id)
        assert job is not None, job_id
        assert job.misfire_grace_time is not None and job.misfire_grace_time >= 1800

    await engine.dispose()


async def test_init_db_migrates_tracked_listing_thumbnail_and_upsert_validates(tmp_path) -> None:
    import sqlite3

    db_path = tmp_path / "legacy_listings.db"
    con = sqlite3.connect(db_path)
    con.execute(
        """
        CREATE TABLE tracked_listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_product_id INTEGER,
            platform VARCHAR(32) NOT NULL,
            platform_item_id VARCHAR(128) NOT NULL,
            shop_id VARCHAR(128) NOT NULL DEFAULT '',
            shop_name VARCHAR(255) NOT NULL DEFAULT '',
            is_official_mall BOOLEAN NOT NULL DEFAULT 0,
            title VARCHAR(512) NOT NULL DEFAULT '',
            url VARCHAR(1024) NOT NULL,
            poll_mode VARCHAR(32) NOT NULL DEFAULT 'extension_only',
            last_polled_at DATETIME,
            last_error_code VARCHAR(64),
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    con.execute(
        """
        INSERT INTO tracked_listings (platform, platform_item_id, title, url)
        VALUES ('cellphones', 'cps-legacy', 'Legacy Item', 'https://cellphones.com.vn/legacy.html')
        """
    )
    con.commit()
    con.close()

    engine = create_db_engine(f"sqlite:///{db_path}")
    try:
        await init_db(engine)
        await init_db(engine)
        sf = create_session_factory(engine)
        async with sf() as session:
            listing_id, _ = await upsert_listing_and_sku(
                session,
                platform="cellphones",
                platform_item_id="cps-legacy",
                url="https://cellphones.com.vn/legacy.html",
                thumbnail_url="  https://cdn2.cellphones.com.vn/img/xm5.jpg  ",
                description='  "Tai nghe chống ồn Sony WH-1000XM5 chính hãng pin 30 giờ."  ',
                specs_json=[
                    {"label": "Thương hiệu:", "value": "Sony"},
                    {"label": "Pin", "value": "N/A"},
                    {"label": "Thời lượng pin", "value": "30 giờ"},
                ],
            )
            listing_obj = await session.get(TrackedListing, listing_id)
            assert listing_obj is not None
            assert listing_obj.thumbnail_url == "https://cdn2.cellphones.com.vn/img/xm5.jpg"
            assert listing_obj.description == "Tai nghe chống ồn Sony WH-1000XM5 chính hãng pin 30 giờ."
            assert listing_obj.specs_json == [
                {"label": "Thương hiệu", "value": "Sony"},
                {"label": "Thời lượng pin", "value": "30 giờ"},
            ]

            _, _ = await upsert_listing_and_sku(
                session,
                platform="tiki",
                platform_item_id="tiki-bad-thumb",
                url="https://tiki.vn/item-p123.html",
                thumbnail_url="javascript:alert(1)",
                description="...",
                specs_json=[{"label": "Empty", "value": "--"}],
            )
            bad_listing_id, _ = await upsert_listing_and_sku(
                session,
                platform="tiki",
                platform_item_id="tiki-bad-thumb",
                url="https://tiki.vn/item-p123.html",
            )
            bad_obj = await session.get(TrackedListing, bad_listing_id)
            assert bad_obj is not None
            assert bad_obj.thumbnail_url == ""
            assert bad_obj.description == ""
            assert bad_obj.specs_json == []
    finally:
        await engine.dispose()
