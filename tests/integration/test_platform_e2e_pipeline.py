"""End-to-end integration test across Frontier, Runner, Silver/Gold, Bronze, Compaction, and Health API."""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pyarrow.parquet as pq
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from fastapi.testclient import TestClient
from sqlalchemy import select

from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.api.app import create_app
from dealtruth.db.repository import record_observation_interval, upsert_listing_and_sku
from dealtruth.db.schema import (
    ParserHealthMetric,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
)
from dealtruth.engine.models import Platform, PriceObservation, SourceType
from dealtruth.platform import runner as runner_mod
from dealtruth.platform.bronze_archiver import BronzeSnapshotArchiver
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.drift_detector import clear_ops_alert_cooldown_cache, record_parse_metrics
from dealtruth.platform.frontier import enqueue_due_listings
from dealtruth.platform.queue import PostgresCrawlQueue
from dealtruth.platform.rate_limiter import AsyncDomainRateLimiter, DomainPolicy
from dealtruth.platform.runner import AsyncCrawlRunner
from dealtruth.vn_sale_calendar import to_vn_time


async def test_end_to_end_frontier_crawl_silver_gold_bronze_and_compaction_api(
    tmp_path: Path, monkeypatch
) -> None:
    clear_ops_alert_cooldown_cache()
    db_file = tmp_path / "e2e_platform.db"
    lake_dir = tmp_path / "lake"
    lake_dir.mkdir(parents=True, exist_ok=True)
    token = "tok-e2e-platform"

    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token=token)
    app.state.lake_root_dir = str(lake_dir)

    # Yesterday UTC guarantees dt < today_vn for default compaction; recent_utc stays inside 24h health window
    recent_utc = datetime.now(UTC)
    yesterday_utc = recent_utc - timedelta(days=1)
    obs_ts = {"val": yesterday_utc}

    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        sf = client.app.state.session_factory

        # 1) Seed active hot worker listing + baseline history so Gold verdict computes cleanly
        async with sf() as s:
            lid, sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="99101",
                url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p99101.html",
                title="Tai nghe Sony WH-1000XM5",
                shop_name="Tiki Trading",
                is_official_mall=True,
                poll_mode="worker_24x7",
                platform_sku_id="sku-99101",
            )
            listing = await s.get(TrackedListing, lid)
            assert listing is not None
            listing.crawl_tier = "hot"
            listing.next_poll_at = yesterday_utc - timedelta(hours=1)
            for d in range(30, 1, -1):
                await record_observation_interval(
                    s,
                    sid,
                    PriceObservation(
                        valid_from=yesterday_utc - timedelta(days=d),
                        original_price_vnd=7_990_000,
                        selling_price_vnd=6_490_000,
                        source_type=SourceType.BACKFILL_IMPORT,
                    ),
                )
            await s.commit()

        # 2) Enqueue due listings into PostgresCrawlQueue
        queue = PostgresCrawlQueue()
        async with sf() as s:
            enqueued = await enqueue_due_listings(s, queue, now_utc=yesterday_utc)
            await s.commit()
        assert enqueued == 1

        # 3) Run AsyncCrawlRunner wired with BronzeSnapshotArchiver & record_parse_metrics
        async def _fake_tiki_fetch(
            platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
        ) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.TIKI,
                        platform_item_id=platform_item_id,
                        platform_sku_id="sku-99101",
                        title="Tai nghe Sony WH-1000XM5",
                        shop_name="Tiki Trading",
                        is_official_mall=True,
                        url=url,
                        observation=PriceObservation(
                            valid_from=obs_ts["val"],
                            original_price_vnd=7_990_000,
                            selling_price_vnd=5_290_000,
                            source_type=SourceType.WORKER_API,
                        ),
                    )
                ],
            )

        monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki_fetch)
        archiver = BronzeSnapshotArchiver(lake_dir, flush_rows=10, flush_interval_sec=300)
        fast_limiter = AsyncDomainRateLimiter(
            {"tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=600, min_delay_sec=0.0)}
        )

        async with AsyncCrawlRunner(
            sf,
            queue,
            fast_limiter,
            DomainCircuitBreaker(),
            on_snapshot=archiver.append,
            on_parse_metric=record_parse_metrics,
        ) as runner:
            stats = await runner.run_batch_once("e2e-worker", now_utc=yesterday_utc)
            assert stats == {"claimed": 1, "ok": 1, "waf": 0, "errors": 0, "snapshots": 1}

            # Enqueue and run a recent poll so parser_health_24h has a live bucket within 24h
            async with sf() as s:
                listing_row = await s.get(TrackedListing, lid)
                assert listing_row is not None
                listing_row.next_poll_at = recent_utc - timedelta(minutes=1)
                await s.commit()
            async with sf() as s:
                assert await enqueue_due_listings(s, queue, now_utc=recent_utc) == 1
                await s.commit()
            obs_ts["val"] = recent_utc
            stats_now = await runner.run_batch_once("e2e-worker", now_utc=recent_utc)
            assert stats_now == {"claimed": 1, "ok": 1, "waf": 0, "errors": 0, "snapshots": 1}

        flushed_files = archiver.flush(force=True)
        assert len(flushed_files) == 2
        assert all(p.exists() for p in flushed_files)

        # Verify Silver, Gold, and ParserHealthMetric rows were written
        async with sf() as s:
            iv_rows = (await s.scalars(select(PriceInterval.id).where(PriceInterval.sku_id == sid))).all()
            assert len(iv_rows) >= 2
            gold_row = await s.get(SkuDealSnapshot, sid)
            assert gold_row is not None
            assert gold_row.selling_price_vnd == 5_290_000
            assert gold_row.verdict == "GENUINE_DEEP_DEAL"
            metric_rows = (
                await s.scalars(select(ParserHealthMetric).where(ParserHealthMetric.platform == "tiki"))
            ).all()
            assert sum(m.requests_total for m in metric_rows) == 2

        # 4) Trigger compaction via protected Ops API (default compacts dt < today_vn only)
        unauth_compact = client.post("/api/v1/platform/compaction/run")
        assert unauth_compact.status_code == 401

        compact_resp = client.post("/api/v1/platform/compaction/run", headers=headers)
        assert compact_resp.status_code == 200
        compact_data = compact_resp.json()
        assert compact_data["partitions_compacted"] == 1
        assert compact_data["rows_out"] == 1

        yesterday_vn = to_vn_time(yesterday_utc).date().isoformat()
        today_vn = to_vn_time(recent_utc).date().isoformat()
        yesterday_dir = lake_dir / "bronze" / "snapshots" / "platform=tiki" / f"dt={yesterday_vn}"
        today_dir = lake_dir / "bronze" / "snapshots" / "platform=tiki" / f"dt={today_vn}"
        compacted_yesterday = yesterday_dir / f"compacted-{yesterday_vn}.parquet"
        assert compacted_yesterday.exists()
        assert pq.ParquetFile(compacted_yesterday).metadata.num_rows == 1
        assert list(yesterday_dir.glob("part-*.parquet")) == []
        # Today's active partition remains uncompacted until targeted or next day
        assert len(list(today_dir.glob("part-*.parquet"))) == 1

        # 5) Verify GET /api/v1/platform/health reflects metrics and alerts
        health_resp = client.get("/api/v1/platform/health", headers=headers)
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert any(m["platform"] == "tiki" and m["requests_total"] >= 1 for m in health_data["parser_health_24h"])
        assert isinstance(health_data["drift_alerts"], list)


async def test_scheduler_registers_compaction_drift_jobs_and_flushes_bronze_on_shutdown(
    tmp_path: Path, monkeypatch
) -> None:
    from dealtruth.config import Settings
    from dealtruth.db.session import create_db_engine, create_session_factory, init_db
    from dealtruth.platform.contracts import CrawlSnapshotContract, compute_event_id
    from dealtruth.worker import scheduler as sched_mod

    clear_ops_alert_cooldown_cache()
    lake_dir = tmp_path / "sched_lake"
    db_file = tmp_path / "sched.db"
    cfg = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        lake_root_dir=str(lake_dir),
        bronze_flush_rows=500,
        bronze_flush_interval_sec=300,
        accesstrade_api_key="",
        telegram_bot_token="",
    )

    engine = create_db_engine(cfg.database_url)
    await init_db(engine)
    sf = create_session_factory(engine)
    try:
        now_vn = datetime(2026, 12, 11, 8, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
        sched = sched_mod.configure_scheduler(sf, cfg, now_vn=now_vn)

        compact_job = sched.get_job("bronze_daily_compaction")
        drift_job = sched.get_job("parser_drift_check")
        assert compact_job is not None
        assert isinstance(compact_job.trigger, CronTrigger)
        assert drift_job is not None
        assert isinstance(drift_job.trigger, IntervalTrigger)
        assert drift_job.trigger.interval == timedelta(minutes=15)

        # Exercise scheduler batch runner, daily compaction, and drift check helpers directly
        yesterday_utc = datetime.now(UTC) - timedelta(days=1)
        async with sf() as s:
            lid, _ = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="88001",
                url="https://tiki.vn/sched-item-p88001.html",
                title="Scheduler Batch Test Item",
                poll_mode="worker_24x7",
            )
            row = await s.get(TrackedListing, lid)
            assert row is not None
            row.next_poll_at = yesterday_utc - timedelta(minutes=5)
            await s.commit()

        async with sf() as s:
            assert await enqueue_due_listings(s, PostgresCrawlQueue(), now_utc=yesterday_utc) == 1
            await s.commit()

        async def _fake_sched_tiki(
            platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
        ) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.TIKI,
                        platform_item_id=platform_item_id,
                        platform_sku_id="sku-88001",
                        title="Scheduler Batch Test Item",
                        url=url,
                        observation=PriceObservation(
                            valid_from=yesterday_utc,
                            original_price_vnd=1_500_000,
                            selling_price_vnd=1_200_000,
                            source_type=SourceType.WORKER_API,
                        ),
                    )
                ],
            )

        monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_sched_tiki)
        job_archiver = BronzeSnapshotArchiver(lake_dir, flush_rows=10, flush_interval_sec=300)
        fast_limiter = AsyncDomainRateLimiter(
            {"tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=600, min_delay_sec=0.0)}
        )
        batch_stats = await sched_mod._crawl_runner_batch_job(
            sf, rate_limiter=fast_limiter, settings=cfg, archiver=job_archiver
        )
        assert batch_stats["ok"] == 1

        compacted_summaries = await sched_mod._bronze_daily_compaction_job(job_archiver, cfg)
        assert len(compacted_summaries) == 1
        assert compacted_summaries[0]["rows_out"] == 1
        assert await sched_mod._parser_drift_check_job(sf, cfg) == 0
    finally:
        await engine.dispose()

    # Verify run_scheduler_forever force-flushes buffered snapshots in finally block on shutdown
    buffered_contract = CrawlSnapshotContract(
        schema_version="1.0",
        event_id=compute_event_id(
            Platform.TIKI,
            "777",
            "sku-777",
            datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
            SourceType.WORKER_API,
        ),
        observed_at=datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
        platform=Platform.TIKI,
        platform_item_id="777",
        platform_sku_id="sku-777",
        title="Shutdown Flush Test Item",
        url="https://tiki.vn/p777.html",
        selling_price_vnd=1_000_000,
        original_price_vnd=1_200_000,
        source_type=SourceType.WORKER_API,
        source_confidence=1.0,
        extractor_version="v1",
    )

    def _fake_configure(session_factory, settings, *, now_vn=None, archiver=None):
        assert archiver is not None
        archiver.append(buffered_contract)

        class _DummySched:
            def start(self) -> None:
                pass

            def shutdown(self, wait: bool = False) -> None:
                pass

        return _DummySched()

    async def _interrupt_sleep(_sec: float) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(sched_mod, "get_settings", lambda: cfg)
    monkeypatch.setattr(sched_mod, "configure_scheduler", _fake_configure)
    monkeypatch.setattr(sched_mod.asyncio, "sleep", _interrupt_sleep)

    with contextlib.suppress(asyncio.CancelledError):
        await sched_mod.run_scheduler_forever()

    flushed_parts = list((lake_dir / "bronze" / "snapshots").rglob("part-*.parquet"))
    assert len(flushed_parts) == 1
    assert pq.read_table(flushed_parts[0]).num_rows == 1

