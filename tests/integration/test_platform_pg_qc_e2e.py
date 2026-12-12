"""End-to-end QC regression suite against real PostgreSQL 16 and FastAPI ASGI app."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import psycopg
import pyarrow.parquet as pq
import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.api.app import create_app
from dealtruth.config import Settings, get_settings
from dealtruth.db.repository import (
    record_observation_interval,
    upsert_canonical_product,
    upsert_listing_and_sku,
    upsert_sku_deal_snapshot,
)
from dealtruth.db.schema import (
    Base,
    CanonicalProduct,
    CrawlJob,
    CrawlRun,
    DomainCircuitState,
    IngestDeadLetter,
    ParserHealthMetric,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
)
from dealtruth.db.session import create_db_engine, create_session_factory
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import Platform, PriceObservation, SourceType
from dealtruth.platform import drift_detector as drift_mod
from dealtruth.platform import runner as runner_mod
from dealtruth.platform.bronze_archiver import BRONZE_SNAPSHOT_COLUMNS, BronzeSnapshotArchiver
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.contracts import CrawlSnapshotContract, compute_event_id
from dealtruth.platform.drift_detector import (
    clear_ops_alert_cooldown_cache,
    dispatch_ops_alerts,
    record_parse_metrics,
)
from dealtruth.platform.entity_resolution import resolve_listing_canonical
from dealtruth.platform.frontier import enqueue_due_listings
from dealtruth.platform.queue import CrawlJobSpec, PostgresCrawlQueue
from dealtruth.platform.rate_limiter import AsyncDomainRateLimiter, DomainPolicy
from dealtruth.platform.runner import AsyncCrawlRunner
from dealtruth.vn_sale_calendar import to_vn_time
from dealtruth.worker import scheduler as sched_mod

pytestmark = pytest.mark.postgres

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ALEMBIC_INI = _REPO_ROOT / "apps" / "api" / "alembic.ini"


def _to_psycopg_dsn(url_str: str) -> str:
    parsed = make_url(url_str)
    if parsed.drivername.startswith("postgresql+"):
        parsed = parsed.set(drivername="postgresql")
    return parsed.render_as_string(hide_password=False)


def _to_async_pg_url(url_str: str, database: str | None = None) -> str:
    parsed = make_url(url_str).set(drivername="postgresql+psycopg")
    if database is not None:
        parsed = parsed.set(database=database)
    return parsed.render_as_string(hide_password=False)


def _extract_mapped_port(port_output: str) -> int:
    for line in port_output.splitlines():
        m = re.search(r":(\d+)\s*$", line.strip())
        if m:
            return int(m.group(1))
    raise RuntimeError(f"Could not parse mapped port from docker output: {port_output!r}")


@pytest.fixture(scope="session")
def pg_admin_url() -> Iterator[tuple[str, bool]]:
    """Provide an isolated PostgreSQL 16 admin DSN (external env or ephemeral Docker tmpfs)."""
    external_url = os.environ.get("DEALTRUTH_PG_TEST_URL", "").strip()
    if external_url:
        dsn = _to_psycopg_dsn(external_url)
        with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as conn:
            conn.execute("SELECT 1")
        yield dsn, False
        return

    if os.environ.get("DEALTRUTH_SKIP_DOCKER_PG", "").strip() == "1":
        pytest.skip("PostgreSQL 16 tests skipped via DEALTRUTH_SKIP_DOCKER_PG=1")

    if not shutil.which("docker"):
        pytest.skip("PostgreSQL 16 test backend unavailable (docker CLI not found and DEALTRUTH_PG_TEST_URL unset)")

    inspect_res = subprocess.run(
        ["docker", "image", "inspect", "postgres:16-alpine"],
        capture_output=True,
        text=True,
        check=False,
    )
    if inspect_res.returncode != 0:
        pytest.skip(
            "PostgreSQL 16 test backend unavailable (postgres:16-alpine image not present and DEALTRUTH_PG_TEST_URL unset)"
        )

    run_res = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-d",
            "--label",
            "dealtruth.qc_test=1",
            "-p",
            "127.0.0.1::5432",
            "--tmpfs",
            "/var/lib/postgresql/data:size=256m",
            "-e",
            "POSTGRES_USER=dt_qc",
            "-e",
            "POSTGRES_PASSWORD=dt_qc",
            "-e",
            "POSTGRES_DB=postgres",
            "postgres:16-alpine",
            "postgres",
            "-c",
            "fsync=off",
            "-c",
            "synchronous_commit=off",
            "-c",
            "full_page_writes=off",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if run_res.returncode != 0:
        raise RuntimeError(f"Failed starting ephemeral postgres:16-alpine: {run_res.stderr}")

    cid = run_res.stdout.strip()
    try:
        port_res = subprocess.run(
            ["docker", "port", cid, "5432/tcp"],
            capture_output=True,
            text=True,
            check=True,
        )
        host_port = _extract_mapped_port(port_res.stdout)
        admin_dsn = f"postgresql://dt_qc:dt_qc@127.0.0.1:{host_port}/postgres"

        deadline = time.monotonic() + 20.0
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            ready = subprocess.run(
                ["docker", "exec", cid, "pg_isready", "-U", "dt_qc", "-d", "postgres"],
                capture_output=True,
                check=False,
            )
            if ready.returncode == 0:
                try:
                    with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=2) as conn:
                        conn.execute("SELECT 1")
                    break
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
            time.sleep(0.25)
        else:
            raise RuntimeError(f"Ephemeral postgres:16-alpine failed readiness check: {last_err}")

        yield admin_dsn, True
    finally:
        subprocess.run(["docker", "stop", "-t", "2", cid], check=False, capture_output=True)


@pytest.fixture()
def pg_empty_db_url(pg_admin_url: tuple[str, bool]) -> Iterator[tuple[str, str]]:
    """Create a fresh empty PostgreSQL 16 database for one test function."""
    admin_dsn, is_docker_ephemeral = pg_admin_url
    db_name = f"dt_qc_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{db_name}"')

    async_url = _to_async_pg_url(admin_dsn, database=db_name)
    try:
        yield async_url, db_name
    finally:
        if not is_docker_ephemeral:
            with psycopg.connect(admin_dsn, autocommit=True) as conn:
                conn.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')


@pytest.fixture()
def pg_alembic_db_url(
    pg_empty_db_url: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    """Upgrade a fresh PostgreSQL 16 database using Alembic synchronously before async tests run."""
    async_url, _ = pg_empty_db_url
    monkeypatch.setenv("DATABASE_URL", async_url)
    get_settings.cache_clear()
    command.upgrade(Config(str(_ALEMBIC_INI)), "head")
    try:
        yield async_url
    finally:
        get_settings.cache_clear()


@asynccontextmanager
async def _open_pg_api(
    db_url: str,
    *,
    token: str,
    lake_dir: Path,
) -> AsyncIterator[tuple[object, httpx.AsyncClient]]:
    """Mount FastAPI app and ASGI client sharing the pytest event loop and PG16 connection pool."""
    lake_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(database_url=db_url, ext_ingest_token=token)
    app.state.lake_root_dir = str(lake_dir)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield app, client


def _make_fast_limiter() -> AsyncDomainRateLimiter:
    return AsyncDomainRateLimiter(
        {
            "tiki.vn": DomainPolicy(max_concurrency=4, requests_per_min=600, min_delay_sec=0.0),
            "cellphones.com.vn": DomainPolicy(max_concurrency=4, requests_per_min=600, min_delay_sec=0.0),
            "fptshop.com.vn": DomainPolicy(max_concurrency=4, requests_per_min=600, min_delay_sec=0.0),
            "thegioididong.com": DomainPolicy(max_concurrency=4, requests_per_min=600, min_delay_sec=0.0),
        }
    )


def test_pg16_alembic_fresh_upgrade_downgrade_and_frontier_bootstrap(
    pg_empty_db_url: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify 0001_data_platform_v1 migrates a blank PG16 DB with all 16 tables, indexes, and downgrades safely."""
    async_url, _ = pg_empty_db_url
    psycopg_url = _to_psycopg_dsn(async_url)
    alembic_cfg = Config(str(_ALEMBIC_INI))

    monkeypatch.setenv("DATABASE_URL", async_url)
    get_settings.cache_clear()
    try:
        command.upgrade(alembic_cfg, "head")

        with psycopg.connect(psycopg_url) as conn:
            pg_tables = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            extensions = {
                r[0] for r in conn.execute("SELECT extname FROM pg_extension").fetchall()
            }
            pg_indexes = {
                r[0]
                for r in conn.execute(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
                ).fetchall()
            }

        expected_tables = set(Base.metadata.tables.keys())
        missing_tables = expected_tables - pg_tables
        assert not missing_tables, f"Alembic upgrade head missing ORM tables on blank PG16: {missing_tables}"
        assert "pg_trgm" in extensions
        assert {
            "ix_canonical_norm_name_trgm",
            "ix_price_interval_valid_from_brin",
            "uq_crawl_jobs_active_dedupe",
            "ix_listing_frontier_due",
            "ix_em_status_score",
            "ix_gold_verdict_delta",
        }.issubset(pg_indexes)

        # Exercise upsert_listing_and_sku + enqueue_due_listings directly without calling init_db()
        async def _exercise_frontier_without_init_db() -> tuple[int, int]:
            eng = create_db_engine(async_url)
            sf = create_session_factory(eng)
            try:
                async with sf() as s:
                    lid, sid = await upsert_listing_and_sku(
                        s,
                        platform="tiki",
                        platform_item_id="alembic-boot-1",
                        url="https://tiki.vn/alembic-boot-p1001.html",
                        title="Alembic Bootstrap Test Item",
                        poll_mode="worker_24x7",
                    )
                    row = await s.get(TrackedListing, lid)
                    assert row is not None
                    row.next_poll_at = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
                    await s.commit()

                async with sf() as s:
                    enq = await enqueue_due_listings(
                        s,
                        PostgresCrawlQueue(),
                        now_utc=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
                    )
                    await s.commit()
                    return enq, sid
            finally:
                await eng.dispose()

        enqueued_cnt, created_sid = asyncio.run(_exercise_frontier_without_init_db())
        assert enqueued_cnt == 1
        assert created_sid >= 1

        # Downgrade drops only additive v1 tables while preserving all baseline tables
        command.downgrade(alembic_cfg, "base")
        with psycopg.connect(psycopg_url) as conn:
            tables_after_down = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }

        assert {
            "canonical_products",
            "tracked_listings",
            "tracked_skus",
            "price_intervals",
            "ingest_dead_letters",
            "alert_events",
            "voucher_offers",
            "affiliate_campaigns",
            "affiliate_clicks",
        }.issubset(tables_after_down)
        assert {
            "crawl_jobs",
            "crawl_runs",
            "domain_circuit_states",
            "parser_health_metrics",
            "entity_match_candidates",
            "sku_deal_snapshots",
        }.isdisjoint(tables_after_down)

        # Idempotent re-upgrade restores all v1 tables and indexes cleanly
        command.upgrade(alembic_cfg, "head")
        with psycopg.connect(psycopg_url) as conn:
            tables_re_up = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
        assert expected_tables.issubset(tables_re_up)
    finally:
        get_settings.cache_clear()


async def test_pg16_frontier_concurrent_skip_locked_runner_silver_gold_watchlist(
    pg_alembic_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify tiering, PG partial unique dedupe, concurrent SKIP LOCKED claiming, Silver/Gold, Watchlist & Reaper."""
    now_utc = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)  # Non-campaign VN day
    token = "tok-pg-qc-frontier"
    fetched_items: list[str] = []

    async with _open_pg_api(pg_alembic_db_url, token=token, lake_dir=tmp_path / "lake") as (
        app,
        client,
    ):
        sf = app.state.session_factory
        queue = PostgresCrawlQueue()

        # 1) Seed Hot (target_price), Warm (<21d), Cold (>21d & stale change >14d), and Shopee (extension_only)
        async with sf() as s:
            hot_lid, hot_sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="500001",
                url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p500001.html",
                title="Tai nghe Sony WH-1000XM5",
                shop_name="Tiki Trading",
                is_official_mall=True,
                poll_mode="worker_24x7",
                platform_sku_id="sku-tiki-500001",
                target_price_vnd=5_500_000,
            )
            for d in range(30, 0, -1):
                await record_observation_interval(
                    s,
                    hot_sid,
                    PriceObservation(
                        valid_from=now_utc - timedelta(days=d),
                        original_price_vnd=7_990_000,
                        selling_price_vnd=6_490_000,
                        source_type=SourceType.BACKFILL_IMPORT,
                    ),
                )

            warm_lid, warm_sid = await upsert_listing_and_sku(
                s,
                platform="cellphones",
                platform_item_id="cps-warm-500002",
                url="https://cellphones.com.vn/cps-warm-500002.html",
                title="Chuột Logitech MX Master 3S",
                shop_name="CellphoneS",
                poll_mode="worker_24x7",
                platform_sku_id="sku-cps-warm",
            )
            warm_obs = PriceObservation(
                valid_from=now_utc - timedelta(days=2),
                original_price_vnd=2_990_000,
                selling_price_vnd=2_490_000,
                source_type=SourceType.WORKER_HTML,
            )
            await record_observation_interval(s, warm_sid, warm_obs)
            await upsert_sku_deal_snapshot(
                s,
                warm_sid,
                evaluate_sku_deal(warm_obs, [], now_ts=warm_obs.valid_from).model_copy(
                    deep=True
                ),
                warm_obs.valid_from,
            )
            # Mark clean_observed_days=10.0 on warm Gold snapshot explicitly
            warm_snap = await s.get(SkuDealSnapshot, warm_sid)
            assert warm_snap is not None
            warm_snap.clean_observed_days = 10.0

            cold_lid, cold_sid = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="fpt-cold-500003",
                url="https://fptshop.com.vn/phu-kien/fpt-cold-500003",
                title="Cáp sạc Anker USB-C",
                shop_name="FPT Shop",
                poll_mode="worker_24x7",
                platform_sku_id="sku-fpt-cold",
            )
            cold_obs = PriceObservation(
                valid_from=now_utc - timedelta(days=20),
                original_price_vnd=390_000,
                selling_price_vnd=290_000,
                source_type=SourceType.WORKER_HTML,
            )
            await record_observation_interval(s, cold_sid, cold_obs)
            await upsert_sku_deal_snapshot(
                s,
                cold_sid,
                evaluate_sku_deal(cold_obs, [], now_ts=cold_obs.valid_from),
                cold_obs.valid_from,
            )
            cold_snap = await s.get(SkuDealSnapshot, cold_sid)
            assert cold_snap is not None
            cold_snap.clean_observed_days = 30.0

            ext_lid, _ = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="88201679.500004",
                url="https://shopee.vn/item-i.88201679.500004",
                title="Shopee Extension Only SKU",
                poll_mode="extension_only",
            )

            for lid in (hot_lid, warm_lid, cold_lid, ext_lid):
                l_row = await s.get(TrackedListing, lid)
                assert l_row is not None
                l_row.next_poll_at = now_utc - timedelta(minutes=5)
            await s.commit()

        # 2) Enqueue due listings and verify tiering + partial unique dedupe
        async with sf() as s:
            enq1 = await enqueue_due_listings(s, queue, now_utc=now_utc)
            await s.commit()
        assert enq1 == 3

        async with sf() as s:
            job_rows = (
                await s.execute(
                    select(CrawlJob.listing_id, CrawlJob.crawl_tier, CrawlJob.priority, CrawlJob.dedupe_key)
                    .order_by(CrawlJob.priority.asc())
                )
            ).all()
            assert [(r.listing_id, r.crawl_tier, r.priority) for r in job_rows] == [
                (hot_lid, "hot", 10),
                (warm_lid, "warm", 50),
                (cold_lid, "cold", 90),
            ]
            tiki_dedupe_key = job_rows[0].dedupe_key

            # Reset next_poll_at inside the same 5m bucket -> ON CONFLICT DO NOTHING inserts 0
            for lid in (hot_lid, warm_lid, cold_lid):
                l_row = await s.get(TrackedListing, lid)
                assert l_row is not None
                l_row.next_poll_at = now_utc
            await s.commit()

        async with sf() as s:
            enq2 = await enqueue_due_listings(s, queue, now_utc=now_utc)
            await s.commit()
        assert enq2 == 0

        # 3) Concurrent SKIP LOCKED batch execution across two AsyncCrawlRunner workers
        async def _fake_tiki(
            platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
        ) -> AdapterFetchResult:
            fetched_items.append(platform_item_id)
            await asyncio.sleep(0.05)
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.TIKI,
                        platform_item_id=platform_item_id,
                        platform_sku_id="sku-tiki-500001",
                        title="Tai nghe Sony WH-1000XM5",
                        shop_name="Tiki Trading",
                        is_official_mall=True,
                        url=url,
                        thumbnail_url="https://salt.tikicdn.com/ts/product/xm5.jpg",
                        observation=PriceObservation(
                            valid_from=now_utc,
                            original_price_vnd=7_990_000,
                            selling_price_vnd=5_290_000,
                            source_type=SourceType.WORKER_API,
                        ),
                    )
                ],
            )

        async def _fake_retail(
            platform: Platform,
            platform_item_id: str,
            url: str,
            client: httpx.AsyncClient | None = None,
        ) -> AdapterFetchResult:
            fetched_items.append(platform_item_id)
            await asyncio.sleep(0.05)
            price = 2_390_000 if platform == Platform.CELLPHONES else 280_000
            orig = 2_990_000 if platform == Platform.CELLPHONES else 390_000
            sku_id = "sku-cps-warm" if platform == Platform.CELLPHONES else "sku-fpt-cold"
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=platform,
                        platform_item_id=platform_item_id,
                        platform_sku_id=sku_id,
                        title=f"Retail {platform_item_id}",
                        shop_name=platform.value,
                        url=url,
                        observation=PriceObservation(
                            valid_from=now_utc,
                            original_price_vnd=orig,
                            selling_price_vnd=price,
                            source_type=SourceType.WORKER_HTML,
                        ),
                    )
                ],
            )

        monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki)
        monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_retail)

        limiter = _make_fast_limiter()
        breaker = DomainCircuitBreaker()
        async with (
            AsyncCrawlRunner(sf, queue, limiter, breaker, on_parse_metric=record_parse_metrics) as r1,
            AsyncCrawlRunner(sf, queue, limiter, breaker, on_parse_metric=record_parse_metrics) as r2,
        ):
            s1, s2 = await asyncio.gather(
                r1.run_batch_once("pg-w1", batch_size=2, now_utc=now_utc),
                r2.run_batch_once("pg-w2", batch_size=2, now_utc=now_utc),
            )

        assert s1["claimed"] + s2["claimed"] == 3
        assert s1["ok"] + s2["ok"] == 3
        assert s1["errors"] + s2["errors"] == 0
        assert len(fetched_items) == 3
        assert len(set(fetched_items)) == 3

        # Re-enqueueing same dedupe_key succeeds once previous job is 'done'
        async with sf() as s:
            re_enq = await queue.enqueue_batch(
                s,
                [
                    CrawlJobSpec(
                        job_type="sku_refresh",
                        dedupe_key=tiki_dedupe_key,
                        listing_id=hot_lid,
                        platform="tiki",
                        domain_host="tiki.vn",
                        target_url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p500001.html",
                        crawl_tier="hot",
                        priority=10,
                        scheduled_at=now_utc + timedelta(hours=1),
                    )
                ],
            )
            await s.commit()
        assert re_enq == 1

        # 4) Verify Silver, Gold, CrawlRun, and HTTP GET /api/v1/watchlist
        async with sf() as s:
            hot_iv_count = await s.scalar(
                select(func.count(PriceInterval.id)).where(PriceInterval.sku_id == hot_sid)
            )
            assert (hot_iv_count or 0) >= 2
            hot_gold = await s.get(SkuDealSnapshot, hot_sid)
            assert hot_gold is not None
            assert hot_gold.verdict == "GENUINE_DEEP_DEAL"
            assert hot_gold.selling_price_vnd == 5_290_000
            run_count = await s.scalar(select(func.count(CrawlRun.id)))
            assert (run_count or 0) >= 1

        wl_resp = await client.get("/api/v1/watchlist")
        assert wl_resp.status_code == 200
        by_sku = {item["sku_id"]: item for item in wl_resp.json()}
        assert by_sku[hot_sid]["verdict"] == "GENUINE_DEEP_DEAL"
        assert by_sku[hot_sid]["selling_price_vnd"] == 5_290_000

        # 5) PG16 Lease Reaper: 1 requeued + 1 dead_lettered with job_id FK recorded in DLQ
        async with sf() as s:
            j_requeue = CrawlJob(
                job_type="sku_refresh",
                dedupe_key="reaper:pg:req",
                listing_id=hot_lid,
                platform="tiki",
                domain_host="tiki.vn",
                target_url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p500001.html",
                crawl_tier="hot",
                priority=10,
                status="leased",
                scheduled_at=now_utc - timedelta(minutes=10),
                leased_until=now_utc - timedelta(minutes=2),
                leased_by="dead-worker",
                attempt_count=0,
                max_attempts=2,
                payload_json={},
            )
            j_dlq = CrawlJob(
                job_type="sku_refresh",
                dedupe_key="reaper:pg:dlq",
                listing_id=warm_lid,
                platform="cellphones",
                domain_host="cellphones.com.vn",
                target_url="https://cellphones.com.vn/cps-warm-500002.html",
                crawl_tier="warm",
                priority=50,
                status="leased",
                scheduled_at=now_utc - timedelta(minutes=10),
                leased_until=now_utc - timedelta(minutes=2),
                leased_by="dead-worker",
                attempt_count=1,
                max_attempts=2,
                payload_json={},
            )
            s.add_all([j_requeue, j_dlq])
            await s.commit()
            requeue_id, dlq_job_id = j_requeue.id, j_dlq.id

        async with sf() as s:
            reap_stats = await queue.reap_expired_leases(s, now_utc=now_utc)
            await s.commit()
        assert reap_stats == {"requeued": 1, "dead_lettered": 1}

        async with sf() as s:
            r_obj = await s.get(CrawlJob, requeue_id)
            d_obj = await s.get(CrawlJob, dlq_job_id)
            assert r_obj is not None and r_obj.status == "queued" and r_obj.attempt_count == 1
            assert d_obj is not None and d_obj.status == "dead_letter"
            dlq_row = await s.scalar(
                select(IngestDeadLetter).where(IngestDeadLetter.job_id == dlq_job_id)
            )
            assert dlq_row is not None
            assert dlq_row.source == "crawl_queue_reaper"


async def test_pg16_waf_circuit_concurrent_probe_reset_and_extension_handoff_freshness(
    pg_alembic_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify WAF tripping on PG16, domain isolation, concurrent probe race, reset, and Extension freshness recovery."""
    clear_ops_alert_cooldown_cache()
    token = "tok-pg-qc-circuit"
    headers = {"Authorization": f"Bearer {token}"}
    now = datetime.now(UTC)

    async with _open_pg_api(pg_alembic_db_url, token=token, lake_dir=tmp_path / "lake") as (
        app,
        client,
    ):
        sf = app.state.session_factory
        queue = PostgresCrawlQueue()
        limiter = _make_fast_limiter()
        breaker = DomainCircuitBreaker()

        async with sf() as s:
            tgdd_lid, tgdd_sid = await upsert_listing_and_sku(
                s,
                platform="tgdd",
                platform_item_id="tgdd-airpods-qc",
                url="https://www.thegioididong.com/tai-nghe/tgdd-airpods-qc",
                title="Tai nghe Apple AirPods QC",
                shop_name="Thế Giới Di Động",
                poll_mode="worker_24x7",
                platform_sku_id="sku-tgdd-qc",
            )
            tiki_lid, _ = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="510001",
                url="https://tiki.vn/tiki-healthy-p510001.html",
                title="Tiki Healthy Product QC",
                shop_name="Tiki Trading",
                poll_mode="worker_24x7",
                platform_sku_id="sku-tiki-qc",
            )
            for lid in (tgdd_lid, tiki_lid):
                l_row = await s.get(TrackedListing, lid)
                assert l_row is not None
                l_row.crawl_tier = "hot"
                l_row.last_polled_at = now - timedelta(minutes=5)
            await s.commit()

        async def _fake_tgdd_waf(
            platform: Platform,
            platform_item_id: str,
            url: str,
            client: httpx.AsyncClient | None = None,
        ) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.WAF_BLOCKED,
                error_message="Cloudflare HTTP 403",
                raw_snippet="Attention Required! | Cloudflare",
            )

        async def _fake_tiki_ok(
            platform_item_id: str,
            url: str = "",
            client: httpx.AsyncClient | None = None,
        ) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.TIKI,
                        platform_item_id=platform_item_id,
                        platform_sku_id="sku-tiki-qc",
                        title="Tiki Healthy Product QC",
                        shop_name="Tiki Trading",
                        url=url,
                        observation=PriceObservation(
                            valid_from=now,
                            original_price_vnd=2_500_000,
                            selling_price_vnd=2_100_000,
                            source_type=SourceType.WORKER_API,
                        ),
                    )
                ],
            )

        monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_tgdd_waf)
        monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki_ok)

        # Trigger 3 consecutive WAF failures on thegioididong.com
        async with AsyncCrawlRunner(
            sf, queue, limiter, breaker, on_parse_metric=record_parse_metrics
        ) as runner:
            for idx in range(3):
                t_step = now + timedelta(seconds=idx * 10)
                async with sf() as s:
                    await queue.enqueue_batch(
                        s,
                        [
                            CrawlJobSpec(
                                job_type="sku_refresh",
                                dedupe_key=f"tgdd-waf-trip:{idx}",
                                listing_id=tgdd_lid,
                                platform="tgdd",
                                domain_host="thegioididong.com",
                                target_url="https://www.thegioididong.com/tai-nghe/tgdd-airpods-qc",
                                crawl_tier="hot",
                                priority=10,
                                scheduled_at=t_step,
                            )
                        ],
                    )
                    await s.commit()
                st = await runner.run_batch_once("waf-worker", batch_size=5, now_utc=t_step)
                assert st["waf"] == 1

            async with sf() as s:
                cb = await s.get(DomainCircuitState, "thegioididong.com")
                tgdd_obj = await s.get(TrackedListing, tgdd_lid)
                assert cb is not None and cb.state == "open" and cb.trip_count == 1
                assert tgdd_obj is not None and tgdd_obj.poll_mode == "needs_extension_capture"
                dlq_codes = list(
                    (await s.scalars(select(IngestDeadLetter.error_code))).all()
                )
                assert dlq_codes.count("WAF_BLOCKED") == 3

            # Enqueue 1 TGDD + 1 Tiki job while TGDD is open: Tiki succeeds while TGDD stays queued
            async with sf() as s:
                await queue.enqueue_batch(
                    s,
                    [
                        CrawlJobSpec(
                            job_type="sku_refresh",
                            dedupe_key="tgdd-blocked-check",
                            listing_id=tgdd_lid,
                            platform="tgdd",
                            domain_host="thegioididong.com",
                            target_url="https://www.thegioididong.com/tai-nghe/tgdd-airpods-qc",
                            crawl_tier="hot",
                            priority=10,
                            scheduled_at=now + timedelta(seconds=40),
                        ),
                        CrawlJobSpec(
                            job_type="sku_refresh",
                            dedupe_key="tiki-unblocked-check",
                            listing_id=tiki_lid,
                            platform="tiki",
                            domain_host="tiki.vn",
                            target_url="https://tiki.vn/tiki-healthy-p510001.html",
                            crawl_tier="hot",
                            priority=10,
                            scheduled_at=now + timedelta(seconds=40),
                        ),
                    ],
                )
                await s.commit()
            isolated_stats = await runner.run_batch_once(
                "waf-worker", batch_size=5, now_utc=now + timedelta(seconds=40)
            )
            assert isolated_stats["claimed"] == 1
            assert isolated_stats["ok"] == 1

            async with sf() as s:
                blocked_status = await s.scalar(
                    select(CrawlJob.status).where(CrawlJob.dedupe_key == "tgdd-blocked-check")
                )
                assert blocked_status == "queued"

        # Verify health shows CIRCUIT_OPEN
        h_open = await client.get("/api/v1/platform/health", headers=headers)
        assert h_open.status_code == 200
        h_open_data = h_open.json()
        assert h_open_data["status"] == "degraded"
        assert any(
            a["alert_kind"] == "CIRCUIT_OPEN" and a["platform"] == "tgdd"
            for a in h_open_data["drift_alerts"]
        )

        # Manual reset transitions open -> half_open
        reset_resp = await client.post(
            "/api/v1/platform/circuits/thegioididong.com/reset", headers=headers
        )
        assert reset_resp.status_code == 200
        assert reset_resp.json()["state"] == "half_open"

        # PG16 concurrent probe race: two independent sessions call get_domain_gate simultaneously
        async def _probe_gate() -> tuple[set[str], set[str]]:
            async with sf() as s:
                blocked_d, half_open_d = await breaker.get_domain_gate(
                    s, now_utc=datetime.now(UTC), probe_lease_sec=120
                )
                await s.commit()
                return blocked_d, half_open_d

        (b1, ho1), (b2, ho2) = await asyncio.gather(_probe_gate(), _probe_gate())
        winners = [ho for ho in (ho1, ho2) if "thegioididong.com" in ho]
        blockers = [b for b in (b1, b2) if "thegioididong.com" in b]
        assert len(winners) == 1, f"Expected single half_open probe winner, got {(ho1, ho2)}"
        assert len(blockers) == 1, f"Expected concurrent caller blocked during probe, got {(b1, b2)}"

        # Expire probe lease back to half_open unleased and let runner probe succeed -> closed
        async with sf() as s:
            cb_row = await s.get(DomainCircuitState, "thegioididong.com")
            assert cb_row is not None
            cb_row.last_probe_at = None
            await s.commit()

        async def _fake_tgdd_ok(
            platform: Platform,
            platform_item_id: str,
            url: str,
            client: httpx.AsyncClient | None = None,
        ) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.TGDD,
                        platform_item_id=platform_item_id,
                        platform_sku_id="sku-tgdd-qc",
                        title="Tai nghe Apple AirPods QC",
                        shop_name="Thế Giới Di Động",
                        url=url,
                        observation=PriceObservation(
                            valid_from=now + timedelta(minutes=2),
                            original_price_vnd=4_990_000,
                            selling_price_vnd=3_990_000,
                            source_type=SourceType.WORKER_HTML,
                        ),
                    )
                ],
            )

        monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_tgdd_ok)
        async with AsyncCrawlRunner(sf, queue, limiter, breaker) as runner_recover:
            rec_stats = await runner_recover.run_batch_once(
                "probe-worker", batch_size=5, now_utc=now + timedelta(minutes=2)
            )
            assert rec_stats["ok"] >= 1

        async with sf() as s:
            cb_closed = await s.get(DomainCircuitState, "thegioididong.com")
            assert cb_closed is not None
            assert cb_closed.state == "closed"
            assert cb_closed.trip_count == 0

            # Force stale hot needs_extension_capture state and verify Extension recovery clears HOT_FRESHNESS_BREACH
            tgdd_stale = await s.get(TrackedListing, tgdd_lid)
            assert tgdd_stale is not None
            tgdd_stale.poll_mode = "needs_extension_capture"
            tgdd_stale.consecutive_failures = 2
            tgdd_stale.last_polled_at = now - timedelta(hours=4)
            await s.commit()

        pending_resp = await client.get("/api/v1/extension/pending", headers=headers)
        assert pending_resp.status_code == 200
        assert [item["sku_id"] for item in pending_resp.json()] == [tgdd_sid]

        ingest_resp = await client.post(
            "/api/v1/ingest/snapshot",
            headers={**headers, "X-DealTruth-Client": "chrome-extension"},
            json={
                "platform": "tgdd",
                "platform_item_id": "tgdd-airpods-qc",
                "platform_sku_id": "sku-tgdd-qc",
                "title": "Tai nghe Apple AirPods QC",
                "url": "https://www.thegioididong.com/tai-nghe/tgdd-airpods-qc",
                "shop_name": "Thế Giới Di Động",
                "original_price_vnd": 4_990_000,
                "selling_price_vnd": 3_890_000,
                "observed_at": datetime.now(UTC).isoformat(),
            },
        )
        assert ingest_resp.status_code == 200

        async with sf() as s:
            tgdd_recovered = await s.get(TrackedListing, tgdd_lid)
            assert tgdd_recovered is not None
            assert tgdd_recovered.poll_mode == "worker_24x7"
            assert tgdd_recovered.consecutive_failures == 0
            assert tgdd_recovered.last_polled_at is not None
            assert tgdd_recovered.last_polled_at >= now - timedelta(minutes=5)

        h_recovered = await client.get("/api/v1/platform/health", headers=headers)
        assert h_recovered.status_code == 200
        breach_alerts = [
            a for a in h_recovered.json()["drift_alerts"] if a["alert_kind"] == "HOT_FRESHNESS_BREACH"
        ]
        assert breach_alerts == []


async def test_pg16_bronze_archival_multi_platform_duckdb_compaction_and_crash_recovery(
    pg_alembic_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Bronze ZSTD Parquet archival, DuckDB deduplication, PII sanitization, and crash/late-part compaction."""
    lake_dir = tmp_path / "lake"
    token = "tok-pg-qc-bronze"
    headers = {"Authorization": f"Bearer {token}"}
    recent_utc = datetime.now(UTC)
    yesterday_utc = recent_utc - timedelta(days=1)
    yesterday_vn = to_vn_time(yesterday_utc).date().isoformat()
    today_vn = to_vn_time(recent_utc).date().isoformat()
    assert yesterday_vn < today_vn

    obs_ts_ref = {"val": yesterday_utc}

    async def _fake_tiki_bronze(
        platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
    ) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="sku-bronze-tiki",
                    title="Tiki Bronze Test Item",
                    url=url,
                    observation=PriceObservation(
                        valid_from=obs_ts_ref["val"],
                        original_price_vnd=1_500_000,
                        selling_price_vnd=1_200_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    async def _fake_cps_bronze(
        platform: Platform,
        platform_item_id: str,
        url: str,
        client: httpx.AsyncClient | None = None,
    ) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.CELLPHONES,
                    platform_item_id=platform_item_id,
                    platform_sku_id="sku-bronze-cps",
                    title="CellphoneS Bronze Test Item",
                    url=url,
                    observation=PriceObservation(
                        valid_from=obs_ts_ref["val"],
                        original_price_vnd=2_500_000,
                        selling_price_vnd=2_190_000,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki_bronze)
    monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_cps_bronze)

    async with _open_pg_api(pg_alembic_db_url, token=token, lake_dir=lake_dir) as (app, client):
        sf = app.state.session_factory
        queue = PostgresCrawlQueue()
        archiver = BronzeSnapshotArchiver(lake_dir, flush_rows=10, flush_interval_sec=300)

        async with sf() as s:
            await queue.enqueue_batch(
                s,
                [
                    CrawlJobSpec(
                        job_type="sku_refresh",
                        dedupe_key="bronze:tiki:yest",
                        platform="tiki",
                        domain_host="tiki.vn",
                        target_url="https://tiki.vn/bronze-p600001.html",
                        scheduled_at=yesterday_utc,
                        payload_json={"platform_item_id": "600001"},
                    ),
                    CrawlJobSpec(
                        job_type="sku_refresh",
                        dedupe_key="bronze:cps:yest",
                        platform="cellphones",
                        domain_host="cellphones.com.vn",
                        target_url="https://cellphones.com.vn/bronze-cps-1.html",
                        scheduled_at=yesterday_utc,
                        payload_json={"platform_item_id": "bronze-cps-1"},
                    ),
                ],
            )
            await s.commit()

        async with AsyncCrawlRunner(
            sf, queue, _make_fast_limiter(), DomainCircuitBreaker(), bronze_archiver=archiver
        ) as runner:
            res_yest = await runner.run_batch_once("bronze-w1", batch_size=5, now_utc=yesterday_utc)
            assert res_yest["ok"] == 2
            archiver.flush(force=True)

            # Append duplicate event_id contract + extra contract carrying PII/secret keys for yesterday_vn
            dup_contract = CrawlSnapshotContract(
                schema_version="1.0",
                event_id=compute_event_id(
                    Platform.TIKI, "600001", "sku-bronze-tiki", yesterday_utc, SourceType.WORKER_API
                ),
                observed_at=yesterday_utc,
                platform=Platform.TIKI,
                platform_item_id="600001",
                platform_sku_id="sku-bronze-tiki",
                title="Tiki Bronze Test Item",
                url="https://tiki.vn/bronze-p600001.html",
                selling_price_vnd=1_200_000,
                original_price_vnd=1_500_000,
                source_type=SourceType.WORKER_API,
                source_confidence=1.0,
                extractor_version="v1",
            )
            ts_600002 = yesterday_utc + timedelta(minutes=2)
            # Strict contract validation rejects forbidden keys, and Bronze archiver defensively strips them too
            with pytest.raises(ValidationError):
                CrawlSnapshotContract(
                    schema_version="1.0",
                    event_id=compute_event_id(
                        Platform.TIKI, "600002", "sku-bronze-tiki-2", ts_600002, SourceType.WORKER_API
                    ),
                    observed_at=ts_600002,
                    platform=Platform.TIKI,
                    platform_item_id="600002",
                    platform_sku_id="sku-bronze-tiki-2",
                    title="Tiki Sanitized Meta Item",
                    url="https://tiki.vn/bronze-p600002.html",
                    selling_price_vnd=890_000,
                    original_price_vnd=1_000_000,
                    source_type=SourceType.WORKER_API,
                    source_confidence=1.0,
                    extractor_version="v1",
                    raw_metadata={"cookie": "secret", "authorization": "Bearer x", "safe": 1},
                )
            sanitized_contract = CrawlSnapshotContract.model_construct(
                schema_version="1.0",
                event_id=compute_event_id(
                    Platform.TIKI, "600002", "sku-bronze-tiki-2", ts_600002, SourceType.WORKER_API
                ),
                observed_at=ts_600002,
                platform=Platform.TIKI,
                platform_item_id="600002",
                platform_sku_id="sku-bronze-tiki-2",
                title="Tiki Sanitized Meta Item",
                url="https://tiki.vn/bronze-p600002.html",
                selling_price_vnd=890_000,
                original_price_vnd=1_000_000,
                pack_quantity=1.0,
                unit_label="sản phẩm",
                public_vouchers=[],
                conditional_offers=[],
                gifts=[],
                stock_status="in_stock",
                source_type=SourceType.WORKER_API,
                source_confidence=1.0,
                extractor_version="v1",
                client_fingerprint_hash=None,
                raw_metadata={"cookie": "secret", "authorization": "Bearer x", "safe": 1},
            )
            archiver.append(dup_contract)
            archiver.append(sanitized_contract)
            archiver.flush(force=True)

            # Write a today_vn snapshot that must stay uncompacted by default compaction
            obs_ts_ref["val"] = recent_utc
            async with sf() as s:
                await queue.enqueue_batch(
                    s,
                    [
                        CrawlJobSpec(
                            job_type="sku_refresh",
                            dedupe_key="bronze:tiki:today",
                            platform="tiki",
                            domain_host="tiki.vn",
                            target_url="https://tiki.vn/bronze-p600001.html",
                            scheduled_at=recent_utc,
                            payload_json={"platform_item_id": "600001"},
                        )
                    ],
                )
                await s.commit()
            res_today = await runner.run_batch_once("bronze-w1", batch_size=5, now_utc=recent_utc)
            assert res_today["ok"] == 1
            archiver.flush(force=True)

        # Auth + invalid date validation + default compaction across both closed partitions
        assert (await client.post("/api/v1/platform/compaction/run")).status_code == 401
        assert (
            await client.post(
                "/api/v1/platform/compaction/run", headers=headers, json={"dt": "2026-02-31"}
            )
        ).status_code == 400

        comp_resp = await client.post("/api/v1/platform/compaction/run", headers=headers)
        assert comp_resp.status_code == 200
        comp_data = comp_resp.json()
        assert comp_data["partitions_compacted"] == 2
        assert comp_data["rows_in"] == 4
        assert comp_data["rows_out"] == 3
        assert comp_data["parts_removed"] == 3

        tiki_yest_dir = lake_dir / "bronze" / "snapshots" / "platform=tiki" / f"dt={yesterday_vn}"
        tiki_today_dir = lake_dir / "bronze" / "snapshots" / "platform=tiki" / f"dt={today_vn}"
        compacted_tiki = tiki_yest_dir / f"compacted-{yesterday_vn}.parquet"
        assert compacted_tiki.exists()
        assert list(tiki_yest_dir.glob("part-*.parquet")) == []
        assert len(list(tiki_today_dir.glob("part-*.parquet"))) == 1

        table = pq.read_table(compacted_tiki)
        assert tuple(table.column_names) == BRONZE_SNAPSHOT_COLUMNS
        assert table.num_rows == 2
        metas = table.column("raw_metadata_json").to_pylist()
        assert any('"safe": 1' in m and "cookie" not in m and "authorization" not in m for m in metas)

        # Crash recovery + late part merge: orphan .tmp + 1 duplicate + 1 new event_id
        orphan_tmp = tiki_yest_dir / f"compacted-{yesterday_vn}.dead.parquet.tmp"
        orphan_tmp.write_bytes(b"corrupt-orphan-tmp")

        ts_600003 = yesterday_utc + timedelta(minutes=5)
        late_new = CrawlSnapshotContract(
            schema_version="1.0",
            event_id=compute_event_id(
                Platform.TIKI, "600003", "sku-bronze-tiki-3", ts_600003, SourceType.WORKER_API
            ),
            observed_at=ts_600003,
            platform=Platform.TIKI,
            platform_item_id="600003",
            platform_sku_id="sku-bronze-tiki-3",
            title="Tiki Late Arrival Item",
            url="https://tiki.vn/bronze-p600003.html",
            selling_price_vnd=1_050_000,
            original_price_vnd=1_300_000,
            source_type=SourceType.WORKER_API,
            source_confidence=1.0,
            extractor_version="v1",
        )
        archiver.append(dup_contract)
        archiver.append(late_new)
        archiver.flush(force=True)

        recompact = await client.post(
            "/api/v1/platform/compaction/run",
            headers=headers,
            json={"platform": "tiki", "dt": yesterday_vn},
        )
        assert recompact.status_code == 200
        recompact_data = recompact.json()
        assert recompact_data["partitions_compacted"] == 1
        assert recompact_data["rows_out"] == 3
        assert recompact_data["parts_removed"] == 1
        assert not orphan_tmp.exists()

        merged_ids = pq.read_table(compacted_tiki, columns=["event_id"]).column("event_id").to_pylist()
        assert len(merged_ids) == 3 and len(set(merged_ids)) == 3

        idempotent = await client.post(
            "/api/v1/platform/compaction/run",
            headers=headers,
            json={"platform": "tiki", "dt": yesterday_vn},
        )
        assert idempotent.status_code == 200
        assert idempotent.json()["rows_out"] == 3
        assert idempotent.json()["parts_removed"] == 0


async def test_pg16_entity_resolution_pg_trgm_vetoes_hitl_and_gold_watchlist_sync(
    pg_alembic_db_url: str,
    tmp_path: Path,
) -> None:
    """Verify PG16 pg_trgm + model_code blocking parity, 7 hard vetoes, HITL Gold sync, and sticky reject."""
    token = "tok-pg-qc-entity"
    headers = {"Authorization": f"Bearer {token}"}
    now = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)

    async with _open_pg_api(pg_alembic_db_url, token=token, lake_dir=tmp_path / "lake") as (
        app,
        client,
    ):
        sf = app.state.session_factory

        async with sf() as s:
            canon_sony_id = await upsert_canonical_product(
                s,
                slug="sony-wh-1000xm5-legacy",
                name="Tai nghe Bluetooth choàng đầu Sony WH-1000XM5 Chính hãng VN/A Bảo hành 12 tháng Nhập khẩu Fullbox",
                brand="Sony",
                model_code="WH-1000XM5",
            )
            canon_ip16 = CanonicalProduct(
                slug="apple-iphone-16-128gb",
                name="iPhone 16 128GB",
                brand="Apple",
                model_code="IPHONE-16",
                category="tech_appliance",
                standard_unit="chiếc",
                variant_key="base|128gb",
                normalized_name="iphone 16 128gb",
                attributes_json={"reference_price_vnd": 22_000_000},
            )
            s.add(canon_ip16)
            await s.flush()

            # Sibling Tiki Sony listing with initial Gold snapshot (peer_count=0)
            _, sib_sid = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="tiki-xm5-sib",
                url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p700001.html",
                title="Tai nghe Sony WH-1000XM5 Chính hãng",
                shop_name="Tiki Trading",
                poll_mode="worker_24x7",
                canonical_product_id=canon_sony_id,
            )
            sib_obs = PriceObservation(
                valid_from=now,
                original_price_vnd=7_990_000,
                selling_price_vnd=5_990_000,
                source_type=SourceType.WORKER_API,
            )
            await record_observation_interval(s, sib_sid, sib_obs)
            await upsert_sku_deal_snapshot(s, sib_sid, evaluate_sku_deal(sib_obs, [], now_ts=now), now)

            # Terse FPT listing targeting legacy canonical row (normalized_name == "" + noisy title)
            lid_terse, sku_terse = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="fpt-xm5-terse",
                url="https://fptshop.com.vn/phu-kien/sony-wh-1000xm5-terse",
                title="Sony WH-1000XM5",
                shop_name="FPT Shop",
                poll_mode="worker_24x7",
            )
            terse_obs = PriceObservation(
                valid_from=now,
                original_price_vnd=7_990_000,
                selling_price_vnd=5_890_000,
                source_type=SourceType.WORKER_HTML,
            )
            await record_observation_interval(s, sku_terse, terse_obs)
            await upsert_sku_deal_snapshot(s, sku_terse, evaluate_sku_deal(terse_obs, [], now_ts=now), now)

            # 4 Hard-veto test listings
            lid_acc, sku_acc = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="veto-acc",
                url="https://fptshop.com.vn/phu-kien/op-lung-iphone-16",
                title="Ốp lưng iPhone 16 128GB",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_acc,
                PriceObservation(valid_from=now, original_price_vnd=500_000, selling_price_vnd=250_000),
            )
            lid_tier, sku_tier = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="veto-tier",
                url="https://fptshop.com.vn/dien-thoai/iphone-16-pro-128gb",
                title="iPhone 16 Pro 128GB",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_tier,
                PriceObservation(valid_from=now, original_price_vnd=28_000_000, selling_price_vnd=25_990_000),
            )
            lid_sto, sku_sto = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="veto-sto",
                url="https://fptshop.com.vn/dien-thoai/iphone-16-256gb",
                title="iPhone 16 256GB",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_sto,
                PriceObservation(valid_from=now, original_price_vnd=26_000_000, selling_price_vnd=24_990_000),
            )
            lid_outlier, sku_outlier = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="veto-price",
                url="https://fptshop.com.vn/phu-kien/sony-wh-1000xm5-fake",
                title="Tai nghe Sony WH-1000XM5",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_outlier,
                PriceObservation(valid_from=now, original_price_vnd=790_000, selling_price_vnd=200_000),
            )

            # Borderline Sony listing for HITL review (cheapest shop at 5,590,000đ)
            lid_border, sku_border = await upsert_listing_and_sku(
                s,
                platform="cellphones",
                platform_item_id="cps-xm5-border",
                url="https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5-den-bac.html",
                title="Tai nghe Sony WH-1000XM5 Màu Đen Bạc",
                shop_name="CellphoneS",
                poll_mode="worker_24x7",
            )
            border_obs = PriceObservation(
                valid_from=now,
                original_price_vnd=7_990_000,
                selling_price_vnd=5_590_000,
                source_type=SourceType.WORKER_HTML,
            )
            await record_observation_interval(s, sku_border, border_obs)
            await upsert_sku_deal_snapshot(
                s, sku_border, evaluate_sku_deal(border_obs, [], now_ts=now), now
            )
            await s.commit()

        # Run resolver under real PostgreSQL 16 pg_trgm + model_code blocking
        async with sf() as s:
            terse_res = await resolve_listing_canonical(s, lid_terse)
            for veto_lid in (lid_acc, lid_tier, lid_sto, lid_outlier):
                await resolve_listing_canonical(s, veto_lid)
            border_res = await resolve_listing_canonical(s, lid_border)
            await s.commit()

            assert terse_res is not None
            assert terse_res.decision == "auto_approved"
            assert terse_res.match_score >= 0.90
            terse_listing = await s.get(TrackedListing, lid_terse)
            assert terse_listing is not None and terse_listing.canonical_product_id == canon_sony_id

            for veto_lid in (lid_acc, lid_tier, lid_sto, lid_outlier):
                v_row = await s.get(TrackedListing, veto_lid)
                assert v_row is not None and v_row.canonical_product_id is None

            assert border_res is not None and border_res.decision == "pending_review"

        # Pending queue returns only borderline candidate; none of the vetoed listings appear
        pending_resp = await client.get(
            "/api/v1/platform/entity-matches",
            params={"status": "pending_review"},
            headers=headers,
        )
        assert pending_resp.status_code == 200
        pending_items = pending_resp.json()
        assert [it["listing_id"] for it in pending_items] == [lid_border]
        cand_id = pending_items[0]["id"]

        # HITL approve -> updates Gold snapshots and /api/v1/watchlist cross-shop peer quote
        app_resp = await client.post(
            f"/api/v1/platform/entity-matches/{cand_id}/decision",
            headers=headers,
            json={"decision": "approved", "reviewed_by": "qc-bot"},
        )
        assert app_resp.status_code == 200
        assert app_resp.json()["canonical_product_id"] == canon_sony_id

        wl_after_app = {item["sku_id"]: item for item in (await client.get("/api/v1/watchlist")).json()}
        assert wl_after_app[sib_sid]["peer_count"] == 2
        assert wl_after_app[sib_sid]["peer_min_price_vnd"] == 5_590_000
        assert wl_after_app[sib_sid]["peer_min_shop"] == "CellphoneS"

        # HITL reject -> unlinks borderline listing, reverts sibling peer quote, and stays sticky
        rej_resp = await client.post(
            f"/api/v1/platform/entity-matches/{cand_id}/decision",
            headers=headers,
            json={"decision": "rejected", "reviewed_by": "qc-bot"},
        )
        assert rej_resp.status_code == 200

        async with sf() as s:
            sib_gold = await s.get(SkuDealSnapshot, sib_sid)
            assert sib_gold is not None
            assert sib_gold.peer_count == 1
            assert sib_gold.peer_min_price_vnd == 5_890_000

            b_obj = await s.get(TrackedListing, lid_border)
            assert b_obj is not None and b_obj.canonical_product_id is None
            b_obj.title = "Sony WH-1000XM5"
            await s.commit()

            assert await resolve_listing_canonical(s, lid_border) is None
            assert (await s.get(TrackedListing, lid_border)).canonical_product_id is None  # type: ignore[union-attr]


async def test_pg16_extension_ingest_security_quarantine_corroboration_and_pending_lease(
    pg_alembic_db_url: str,
    tmp_path: Path,
) -> None:
    """Verify Extension API auth, anti-tamper guards, cross-client corroboration upgrade, and pending leases."""
    token = "tok-pg-qc-ext"
    auth_headers = {"Authorization": f"Bearer {token}"}
    ext_headers = {**auth_headers, "X-DealTruth-Client": "chrome-extension"}
    now = datetime.now(UTC)

    async with _open_pg_api(pg_alembic_db_url, token=token, lake_dir=tmp_path / "lake") as (
        app,
        client,
    ):
        sf = app.state.session_factory

        # 1) Unauthenticated snapshot rejected with 401
        unauth = await client.post(
            "/api/v1/ingest/snapshot",
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.10",
                "title": "Test",
                "url": "https://shopee.vn/item-i.88201679.10",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
            },
        )
        assert unauth.status_code == 401

        # 2) Domain-platform mismatch -> 422 + DLQ
        r_dom = await client.post(
            "/api/v1/ingest/snapshot",
            headers=ext_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "999",
                "title": "Mismatch",
                "url": "https://tiki.vn/mismatch-p999.html",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
            },
        )
        assert r_dom.status_code == 422

        # 3) Live extension >600s clock skew -> 422 + DLQ
        r_skew = await client.post(
            "/api/v1/ingest/snapshot",
            headers=ext_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.11",
                "title": "Skew",
                "url": "https://shopee.vn/item-i.88201679.11",
                "original_price_vnd": 500_000,
                "selling_price_vnd": 400_000,
                "observed_at": (now - timedelta(minutes=30)).isoformat(),
            },
        )
        assert r_skew.status_code == 422

        # 4) Seed Shopee SKU with 30d median 10,000,000đ for quarantine & corroboration tests
        async with sf() as s:
            lid, sid = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="88201679.9001",
                url="https://shopee.vn/flagship-i.88201679.9001",
                title="Flagship Phone Extension QC",
                poll_mode="extension_only",
                platform_sku_id="sku-ext-9001",
                target_price_vnd=9_000_000,
            )
            for d in (20, 14, 7, 2):
                await record_observation_interval(
                    s,
                    sid,
                    PriceObservation(
                        valid_from=now - timedelta(days=d),
                        original_price_vnd=12_000_000,
                        selling_price_vnd=10_000_000,
                        source_type=SourceType.EXTENSION_CAPTURE,
                        source_confidence=0.85,
                    ),
                )
            await s.commit()

        # Invalid contract (pack_quantity=600) must fail 422 and NOT populate corroboration cache
        r_bad_contract = await client.post(
            "/api/v1/ingest/snapshot",
            headers={**ext_headers, "X-Forwarded-For": "203.0.113.1", "User-Agent": "ClientZero/1.0"},
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.9001",
                "platform_sku_id": "sku-ext-9001",
                "title": "Flagship Phone Extension QC",
                "url": "https://shopee.vn/flagship-i.88201679.9001",
                "pack_quantity": 600.0,
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": now.isoformat(),
            },
        )
        assert r_bad_contract.status_code == 422

        # Client 1 sends 3M crash price -> quarantined at 0.30, alert suppressed
        c1_headers = {**ext_headers, "X-Forwarded-For": "203.0.113.10", "User-Agent": "ClientOne/1.0"}
        r_c1 = await client.post(
            "/api/v1/ingest/snapshot",
            headers=c1_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.9001",
                "platform_sku_id": "sku-ext-9001",
                "title": "Flagship Phone Extension QC",
                "url": "https://shopee.vn/flagship-i.88201679.9001",
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": (now + timedelta(seconds=15)).isoformat(),
            },
        )
        assert r_c1.status_code == 200
        assert r_c1.json()["alert_sent"] is False

        # Client 1 retrying must NOT self-corroborate
        r_c1_retry = await client.post(
            "/api/v1/ingest/snapshot",
            headers=c1_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.9001",
                "platform_sku_id": "sku-ext-9001",
                "title": "Flagship Phone Extension QC",
                "url": "https://shopee.vn/flagship-i.88201679.9001",
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": (now + timedelta(seconds=30)).isoformat(),
            },
        )
        assert r_c1_retry.status_code == 200

        async with sf() as s:
            l_q = await s.get(TrackedListing, lid)
            assert l_q is not None and l_q.source_trust_score == 0.30
            iv_conf_q = await s.scalar(
                select(PriceInterval.source_confidence)
                .where(PriceInterval.sku_id == sid)
                .order_by(PriceInterval.last_confirmed_at.desc())
                .limit(1)
            )
            assert iv_conf_q == 0.30

        # Independent Client 2 confirms identical 3M price -> upgrades trust_score & PriceInterval confidence to 0.95
        c2_headers = {**ext_headers, "X-Forwarded-For": "203.0.113.20", "User-Agent": "ClientTwo/1.0"}
        r_c2 = await client.post(
            "/api/v1/ingest/snapshot",
            headers=c2_headers,
            json={
                "platform": "shopee",
                "platform_item_id": "88201679.9001",
                "platform_sku_id": "sku-ext-9001",
                "title": "Flagship Phone Extension QC",
                "url": "https://shopee.vn/flagship-i.88201679.9001",
                "original_price_vnd": 12_000_000,
                "selling_price_vnd": 3_000_000,
                "observed_at": (now + timedelta(seconds=60)).isoformat(),
            },
        )
        assert r_c2.status_code == 200

        async with sf() as s:
            l_corr = await s.get(TrackedListing, lid)
            assert l_corr is not None and l_corr.source_trust_score == 0.95
            iv_conf_corr = await s.scalar(
                select(PriceInterval.source_confidence)
                .where(PriceInterval.sku_id == sid)
                .order_by(PriceInterval.last_confirmed_at.desc())
                .limit(1)
            )
            assert iv_conf_corr == 0.95

            dlq_codes = list(
                (await s.scalars(select(IngestDeadLetter.error_code).order_by(IngestDeadLetter.id.asc()))).all()
            )
            assert dlq_codes == [
                "DOMAIN_PLATFORM_MISMATCH",
                "TIMESTAMP_SKEW",
                "CONTRACT_VALIDATION_ERROR",
                "PRICE_ANOMALY_QUARANTINE",
                "PRICE_ANOMALY_QUARANTINE",
            ]

            # 5) Extension pending tier priority (hot -> warm -> cold) and 5-minute lease
            l_existing = await s.get(TrackedListing, lid)
            assert l_existing is not None
            l_existing.crawl_tier = "warm"
            l_existing.extension_claimed_until = None

            cold_lid, cold_sid = await upsert_listing_and_sku(
                s,
                platform="shopee",
                platform_item_id="88201679.9002",
                url="https://shopee.vn/cold-i.88201679.9002",
                title="Cold Pending Item",
                poll_mode="extension_only",
            )
            hot_lid, hot_sid = await upsert_listing_and_sku(
                s,
                platform="lazada",
                platform_item_id="i9003",
                url="https://www.lazada.vn/products/hot-i9003.html",
                title="Hot Pending Item",
                poll_mode="extension_only",
            )
            (await s.get(TrackedListing, cold_lid)).crawl_tier = "cold"  # type: ignore[union-attr]
            (await s.get(TrackedListing, hot_lid)).crawl_tier = "hot"  # type: ignore[union-attr]
            await record_observation_interval(
                s, cold_sid, PriceObservation(valid_from=now - timedelta(days=1), original_price_vnd=500_000, selling_price_vnd=450_000)
            )
            await record_observation_interval(
                s, hot_sid, PriceObservation(valid_from=now - timedelta(days=1), original_price_vnd=500_000, selling_price_vnd=450_000)
            )
            await s.commit()

        p1 = await client.get("/api/v1/extension/pending", params={"limit": 2}, headers=auth_headers)
        assert p1.status_code == 200
        assert [it["title"] for it in p1.json()] == ["Hot Pending Item", "Flagship Phone Extension QC"]

        p2 = await client.get("/api/v1/extension/pending", params={"limit": 2}, headers=auth_headers)
        assert p2.status_code == 200
        assert [it["title"] for it in p2.json()] == ["Cold Pending Item"]


async def test_pg16_parser_telemetry_upsert_drift_alerts_and_ops_cooldown(
    pg_alembic_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify PG16 pg_insert metrics accumulation, PARSER_DRIFT_CRITICAL thresholds, and 60m Ops alert cooldown."""
    clear_ops_alert_cooldown_cache()
    token = "tok-pg-qc-drift"
    headers = {"Authorization": f"Bearer {token}"}
    now = datetime.now(UTC)

    async def _fake_retail_drift(
        platform: Platform,
        platform_item_id: str,
        url: str,
        client: httpx.AsyncClient | None = None,
    ) -> AdapterFetchResult:
        if platform == Platform.FPTSHOP:
            if platform_item_id.startswith("fpt-err-"):
                return AdapterFetchResult(
                    status=FetchStatus.PARSE_ERROR,
                    error_message="Missing __NEXT_DATA__ price",
                    raw_snippet="<html>drifted</html>",
                )
            return AdapterFetchResult(
                status=FetchStatus.OK,
                skus=[
                    AdapterSkuPayload(
                        platform=Platform.FPTSHOP,
                        platform_item_id=platform_item_id,
                        platform_sku_id=f"sku-{platform_item_id}",
                        title="FPT Valid Drift Sample",
                        url=url,
                        observation=PriceObservation(
                            valid_from=now,
                            original_price_vnd=1_000_000,
                            selling_price_vnd=900_000,
                            source_type=SourceType.WORKER_HTML,
                        ),
                    )
                ],
            )

        # CellphoneS: 9 OK + 1 zero-price contract error
        sell_price = 0 if platform_item_id == "cps-zero-0" else 2_000_000
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.CELLPHONES,
                    platform_item_id=platform_item_id,
                    platform_sku_id=f"sku-{platform_item_id}",
                    title="CPS Drift Sample",
                    url=url,
                    observation=PriceObservation(
                        valid_from=now,
                        original_price_vnd=2_500_000,
                        selling_price_vnd=sell_price,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_retail_drift)

    async with _open_pg_api(pg_alembic_db_url, token=token, lake_dir=tmp_path / "lake") as (
        app,
        client,
    ):
        sf = app.state.session_factory
        queue = PostgresCrawlQueue()
        jobs: list[CrawlJobSpec] = []

        for idx in range(10):
            item_id = f"fpt-ok-{idx}"
            jobs.append(
                CrawlJobSpec(
                    job_type="catalog_sitemap",
                    dedupe_key=f"drift:{item_id}",
                    platform="fptshop",
                    domain_host="fptshop.com.vn",
                    target_url=f"https://fptshop.com.vn/phu-kien/{item_id}",
                    scheduled_at=now,
                    payload_json={"platform_item_id": item_id},
                )
            )
        for idx in range(2):
            item_id = f"fpt-err-{idx}"
            jobs.append(
                CrawlJobSpec(
                    job_type="catalog_sitemap",
                    dedupe_key=f"drift:{item_id}",
                    platform="fptshop",
                    domain_host="fptshop.com.vn",
                    target_url=f"https://fptshop.com.vn/phu-kien/{item_id}",
                    scheduled_at=now,
                    payload_json={"platform_item_id": item_id},
                )
            )
        for idx in range(10):
            item_id = f"cps-zero-{idx}" if idx == 0 else f"cps-ok-{idx}"
            jobs.append(
                CrawlJobSpec(
                    job_type="catalog_sitemap",
                    dedupe_key=f"drift:{item_id}",
                    platform="cellphones",
                    domain_host="cellphones.com.vn",
                    target_url=f"https://cellphones.com.vn/{item_id}.html",
                    scheduled_at=now,
                    payload_json={"platform_item_id": item_id},
                )
            )

        async with sf() as s:
            assert await queue.enqueue_batch(s, jobs) == 22
            await s.commit()

        async with AsyncCrawlRunner(
            sf, queue, _make_fast_limiter(), DomainCircuitBreaker(), on_parse_metric=record_parse_metrics
        ) as runner:
            stats = await runner.run_batch_once("drift-worker", batch_size=30, now_utc=now)
            assert stats["claimed"] == 22
            assert stats["ok"] == 19
            assert stats["errors"] == 3

        async with sf() as s:
            fpt_row = await s.scalar(
                select(ParserHealthMetric).where(ParserHealthMetric.platform == "fptshop")
            )
            cps_row = await s.scalar(
                select(ParserHealthMetric).where(ParserHealthMetric.platform == "cellphones")
            )
            assert fpt_row is not None
            assert fpt_row.requests_total == 12 and fpt_row.parse_error_count == 2
            assert cps_row is not None
            assert cps_row.requests_total == 10 and cps_row.zero_price_count == 1

        health_resp = await client.get("/api/v1/platform/health", headers=headers)
        assert health_resp.status_code == 200
        h_data = health_resp.json()
        assert h_data["status"] == "degraded"

        ph_by_plat = {m["platform"]: m for m in h_data["parser_health_24h"]}
        assert ph_by_plat["fptshop"]["requests_total"] == 12
        assert ph_by_plat["fptshop"]["parse_error_count"] == 2
        assert ph_by_plat["cellphones"]["requests_total"] == 10
        assert ph_by_plat["cellphones"]["zero_price_count"] == 1

        drift_by_plat = {
            a["platform"]: a
            for a in h_data["drift_alerts"]
            if a["alert_kind"] == "PARSER_DRIFT_CRITICAL"
        }
        assert set(drift_by_plat.keys()) == {"cellphones", "fptshop"}
        assert drift_by_plat["fptshop"]["threshold"] == 0.15
        assert drift_by_plat["cellphones"]["threshold"] == 0.10

        # Ops Telegram alert dispatch + 60-minute cooldown verification
        sent_ops: list[tuple[str, str]] = []

        async def _fake_send_ops(bot_token: str, chat_id: str, text: str) -> bool:
            sent_ops.append((chat_id, text))
            return True

        monkeypatch.setattr(drift_mod, "send_telegram_message", _fake_send_ops)
        cfg = Settings(
            database_url=pg_alembic_db_url,
            lake_root_dir=str(tmp_path / "lake"),
            telegram_bot_token="123456:fake-ops-bot",
            telegram_ops_chat_id="-100999888",
        )

        first_sent = await sched_mod._parser_drift_check_job(sf, cfg)
        assert first_sent == 2
        assert len(sent_ops) == 2
        assert all(chat == "-100999888" for chat, _ in sent_ops)

        second_sent = await sched_mod._parser_drift_check_job(sf, cfg)
        assert second_sent == 0

        async with sf() as s:
            future_alerts = await drift_mod.evaluate_parser_drift(
                s, now_utc=datetime.now(UTC), lake_root=cfg.lake_root_dir
            )
        re_dispatched = await dispatch_ops_alerts(
            future_alerts,
            cfg,
            cooldown_minutes=60,
            now_utc=datetime.now(UTC) + timedelta(minutes=61),
        )
        assert re_dispatched == 2


async def test_pg16_voucher_vault_ranking_and_platform_backfill(
    pg_alembic_db_url: str,
    tmp_path: Path,
) -> None:
    """Verify query_voucher_offers SQL float cast, COALESCE ranking, and platform backfill on PostgreSQL 16."""
    from dealtruth.db.schema import AffiliateCampaign, VoucherOffer

    async with _open_pg_api(
        pg_alembic_db_url,
        token="qc-tok",
        lake_dir=tmp_path / "lake_vouchers",
    ) as (app, client):
        future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
        now_utc = datetime.now(UTC)
        async with app.state.session_factory() as s:
            s.add_all(
                [
                    AffiliateCampaign(
                        campaign_id="pg-qc-shopee",
                        merchant="shopee",
                        platform="shopee",
                        name="Shopee",
                        domain="https://shopee.vn",
                        approval="successful",
                    ),
                    AffiliateCampaign(
                        campaign_id="pg-qc-tiki",
                        merchant="tikivn",
                        platform="tiki",
                        name="Tiki",
                        domain="https://tiki.vn",
                        approval="successful",
                    ),
                ]
            )
            rows = [
                VoucherOffer(
                    external_id="pg-shp-2pct-uncapped",
                    source="accesstrade",
                    platform="shopee",
                    scope="shop_public",
                    shop_name="Shop Thời Trang PG",
                    shop_name_norm="shop thoi trang pg",
                    coupon_code="PG2PCT",
                    title="Giảm 2% tối thiểu 150k",
                    discount_type="percent",
                    discount_value=2.0,
                    max_discount_vnd=None,
                    min_spend_vnd=150_000,
                    category_hint="all",
                    link="https://shopee.vn",
                    aff_link="",
                    end_time=future,
                    active=True,
                    synced_at=now_utc,
                ),
                VoucherOffer(
                    external_id="pg-tiki-100k",
                    source="accesstrade",
                    platform="tiki",
                    scope="shop_public",
                    shop_name="Tiki Trading",
                    shop_name_norm="tiki trading",
                    coupon_code="PGTIKI100",
                    title="[Tiki Trading] Giảm 100.000đ",
                    discount_type="fixed_vnd",
                    discount_value=100_000.0,
                    max_discount_vnd=100_000,
                    min_spend_vnd=500_000,
                    category_hint="tech_appliance",
                    link="https://tiki.vn",
                    aff_link="",
                    end_time=future,
                    active=True,
                    synced_at=now_utc - timedelta(hours=2),
                ),
                VoucherOffer(
                    external_id="pg-tiki-30k",
                    source="accesstrade",
                    platform="tiki",
                    scope="platform_public",
                    shop_name="Tiki",
                    shop_name_norm="tiki",
                    coupon_code="PGTIKI30",
                    title="Tiki giảm 30.000đ mọi đơn",
                    discount_type="fixed_vnd",
                    discount_value=30_000.0,
                    max_discount_vnd=30_000,
                    min_spend_vnd=200_000,
                    category_hint="all",
                    link="https://tiki.vn",
                    aff_link="",
                    end_time=future,
                    active=True,
                    synced_at=now_utc - timedelta(hours=3),
                ),
            ]
            for idx in range(1, 10):
                rows.append(
                    VoucherOffer(
                        external_id=f"pg-shp-official-{idx}",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name=f"Official Brand PG {idx}",
                        shop_name_norm=f"official brand pg {idx}",
                        coupon_code=f"PGSHP{idx}",
                        title=f"[Official Brand PG {idx}] Giảm {30_000 + idx * 10_000}đ",
                        discount_type="fixed_vnd",
                        discount_value=float(30_000 + idx * 10_000),
                        max_discount_vnd=30_000 + idx * 10_000,
                        min_spend_vnd=300_000,
                        category_hint="tech_appliance",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(minutes=idx + 1),
                    )
                )
            s.add_all(rows)
            await s.commit()

        resp = await client.get("/api/v1/vouchers?platform=ALL&limit=6")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 6
        codes = [it["coupon_code"] for it in items]
        assert "PGTIKI30" in codes and "PGTIKI100" in codes
        assert sum(1 for it in items if it["platform"] == "shopee") == 4
        assert "PG2PCT" not in codes
