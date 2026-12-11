"""Integration tests for AsyncCrawlRunner, DLQ quarantine, shared HTTP client, and Gold writes."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select

from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.adapters.retail_vn import RETAIL_HEADERS
from dealtruth.db.repository import upsert_listing_and_sku
from dealtruth.db.schema import (
    CrawlJob,
    CrawlRun,
    IngestDeadLetter,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
)
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.models import Platform, PriceObservation, SourceType
from dealtruth.platform import runner as runner_mod
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.contracts import CrawlSnapshotContract
from dealtruth.platform.queue import CrawlJobSpec, PostgresCrawlQueue
from dealtruth.platform.rate_limiter import AsyncDomainRateLimiter, DomainPolicy
from dealtruth.platform.runner import AsyncCrawlRunner


async def test_zero_price_schema_drift_quarantines_to_dlq_without_corrupting_intervals(
    tmp_path, monkeypatch
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_dlq.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)

    async with sf() as s:
        lid, _ = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="1001",
            url="https://tiki.vn/san-pham-p1001.html",
            title="Test Tiki Item",
            poll_mode="worker_24x7",
        )
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key=f"sku_refresh:{lid}:zero",
                    listing_id=lid,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/san-pham-p1001.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                    max_attempts=3,
                )
            ],
        )
        await s.commit()

    async def _fake_tiki_zero(
        platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
    ) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="sku-1001",
                    title="Test Tiki Item",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=500_000,
                        selling_price_vnd=0,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki_zero)

    metric_calls: list[dict] = []

    async def _on_metric(session, **kwargs) -> None:
        metric_calls.append(kwargs)

    runner = AsyncCrawlRunner(
        sf,
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
        extractor_version="tiki-test-v1",
        on_parse_metric=_on_metric,
    )
    try:
        stats = await runner.run_batch_once("w1", now_utc=t0)
    finally:
        await runner.aclose()

    assert stats["errors"] == 1
    assert stats["ok"] == 0

    async with sf() as s:
        iv_ids = (await s.scalars(select(PriceInterval.id))).all()
        assert iv_ids == []

        snap_ids = (await s.scalars(select(SkuDealSnapshot.sku_id))).all()
        assert snap_ids == []

        dl_rows = (
            await s.execute(
                select(IngestDeadLetter.error_code, IngestDeadLetter.platform, IngestDeadLetter.job_id)
            )
        ).all()
        assert len(dl_rows) == 1
        assert dl_rows[0].error_code == "SCHEMA_DRIFT_ZERO_PRICE"
        assert dl_rows[0].platform == "tiki"
        assert dl_rows[0].job_id is not None

        job_row = (
            await s.execute(
                select(CrawlJob.status, CrawlJob.attempt_count, CrawlJob.last_error_code)
            )
        ).one()
        assert job_row.status == "queued"
        assert job_row.attempt_count == 1
        assert job_row.last_error_code == "SCHEMA_DRIFT_ZERO_PRICE"

        run_row = (
            await s.execute(select(CrawlRun.jobs_claimed, CrawlRun.jobs_ok, CrawlRun.jobs_error))
        ).one()
        assert run_row.jobs_claimed == 1
        assert run_row.jobs_ok == 0
        assert run_row.jobs_error == 1

    assert len(metric_calls) == 1
    assert metric_calls[0]["zero_price"] is True
    await engine.dispose()


async def test_async_runner_reuses_shared_http_client_and_updates_gold_snapshot(
    tmp_path, monkeypatch
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_ok.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 16, 0, tzinfo=UTC)

    async with sf() as s:
        tiki_lid, _ = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="2001",
            url="https://tiki.vn/tai-nghe-p2001.html",
            title="Tai nghe Sony WH-1000XM5",
            poll_mode="worker_24x7",
        )
        cps_lid, _ = await upsert_listing_and_sku(
            s,
            platform="cellphones",
            platform_item_id="iphone-16",
            url="https://cellphones.com.vn/iphone-16.html",
            title="iPhone 16 128GB",
            poll_mode="worker_24x7",
        )
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key=f"sku_refresh:{tiki_lid}:1",
                    listing_id=tiki_lid,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/tai-nghe-p2001.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                ),
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key=f"sku_refresh:{cps_lid}:1",
                    listing_id=cps_lid,
                    platform="cellphones",
                    domain_host="cellphones.com.vn",
                    target_url="https://cellphones.com.vn/iphone-16.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                ),
            ],
        )
        await s.commit()

    open_sessions = 0

    @asynccontextmanager
    async def _counting_sf():
        nonlocal open_sessions
        async with sf() as session:
            open_sessions += 1
            try:
                yield session
            finally:
                open_sessions -= 1

    seen_clients: list[httpx.AsyncClient | None] = []
    open_during_http: list[int] = []

    async def _fake_tiki(
        platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
    ) -> AdapterFetchResult:
        seen_clients.append(client)
        open_during_http.append(open_sessions)
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="sku-2001",
                    title="Tai nghe Sony WH-1000XM5",
                    shop_name="Tiki Trading",
                    is_official_mall=True,
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=6_990_000,
                        selling_price_vnd=5_490_000,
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
        seen_clients.append(client)
        open_during_http.append(open_sessions)
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=platform,
                    platform_item_id=platform_item_id,
                    platform_sku_id="sku-cps-1",
                    title="iPhone 16 128GB",
                    shop_name="CellphoneS",
                    is_official_mall=True,
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=22_990_000,
                        selling_price_vnd=21_490_000,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki)
    monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_retail)

    archived_contracts: list[CrawlSnapshotContract] = []
    fast_limiter = AsyncDomainRateLimiter(
        {
            "tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=600, min_delay_sec=0.0),
            "cellphones.com.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0),
        }
    )
    runner = AsyncCrawlRunner(
        _counting_sf,  # type: ignore[arg-type]
        queue,
        fast_limiter,
        DomainCircuitBreaker(),
        on_snapshot=archived_contracts.append,
    )

    try:
        stats = await runner.run_batch_once("w-main", now_utc=t0)
        assert stats == {"claimed": 2, "ok": 2, "waf": 0, "errors": 0, "snapshots": 2}
        assert len(seen_clients) == 2
        assert seen_clients[0] is not None and seen_clients[1] is not None
        assert id(seen_clients[0]) == id(seen_clients[1])
        assert seen_clients[0].headers.get("User-Agent") == RETAIL_HEADERS["User-Agent"]
        assert open_during_http == [0, 0]
        assert len(archived_contracts) == 2

        async with sf() as s:
            intervals = (await s.scalars(select(PriceInterval.id))).all()
            snaps = (await s.scalars(select(SkuDealSnapshot.sku_id))).all()
            runs = (
                await s.execute(
                    select(
                        CrawlRun.worker_id,
                        CrawlRun.jobs_claimed,
                        CrawlRun.jobs_ok,
                        CrawlRun.snapshots_archived,
                    )
                )
            ).all()
            assert len(intervals) == 2
            assert len(snaps) == 2
            assert len(runs) == 1
            assert runs[0].worker_id == "w-main"
            assert runs[0].jobs_claimed == 2
            assert runs[0].jobs_ok == 2
            assert runs[0].snapshots_archived == 2

        # Trigger 2 WAF_BLOCKED failures on cellphones.com.vn -> poll_mode shifts to needs_extension_capture
        async def _fake_retail_waf(
            platform: Platform,
            platform_item_id: str,
            url: str,
            client: httpx.AsyncClient | None = None,
        ) -> AdapterFetchResult:
            return AdapterFetchResult(
                status=FetchStatus.WAF_BLOCKED,
                error_message="403 Forbidden",
                raw_snippet="Just a moment...",
            )

        monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_retail_waf)

        for attempt, ts_waf in enumerate((t0 + timedelta(minutes=1), t0 + timedelta(minutes=2)), start=1):
            async with sf() as s:
                await queue.enqueue_batch(
                    s,
                    [
                        CrawlJobSpec(
                            job_type="sku_refresh",
                            dedupe_key=f"sku_refresh:{cps_lid}:waf:{attempt}",
                            listing_id=cps_lid,
                            platform="cellphones",
                            domain_host="cellphones.com.vn",
                            target_url="https://cellphones.com.vn/iphone-16.html",
                            crawl_tier="hot",
                            priority=10,
                            scheduled_at=ts_waf,
                        )
                    ],
                )
                await s.commit()

            waf_stats = await runner.run_batch_once("w-main", now_utc=ts_waf)
            assert waf_stats["waf"] == 1

            async with sf() as s:
                row = (
                    await s.execute(
                        select(TrackedListing.poll_mode, TrackedListing.consecutive_failures).where(
                            TrackedListing.id == cps_lid
                        )
                    )
                ).one()
                if attempt == 1:
                    assert row.consecutive_failures == 1
                    assert row.poll_mode == "worker_24x7"
                else:
                    assert row.consecutive_failures == 2
                    assert row.poll_mode == "needs_extension_capture"
    finally:
        await runner.aclose()

    await engine.dispose()


async def test_throttled_domain_batch_does_not_starve_healthy_domain_behind_global_semaphore(
    tmp_path, monkeypatch
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_hol.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)

    specs: list[CrawlJobSpec] = [
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key=f"tgdd:hol:{i}",
            listing_id=None,
            platform="tgdd",
            domain_host="thegioididong.com",
            target_url=f"https://www.thegioididong.com/dtdd/hol-{i}",
            crawl_tier="hot",
            priority=10,
            scheduled_at=t0,
        )
        for i in range(1, 5)
    ] + [
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key=f"tiki:hol:{i}",
            listing_id=None,
            platform="tiki",
            domain_host="tiki.vn",
            target_url=f"https://tiki.vn/hol-p{i}.html",
            crawl_tier="warm",
            priority=50,
            scheduled_at=t0,
        )
        for i in range(1, 3)
    ]

    async with sf() as s:
        assert await queue.enqueue_batch(s, specs) == 6
        await s.commit()

    tiki_completed = 0
    both_tiki_done = asyncio.Event()

    async def _blocking_tgdd(
        platform: Platform,
        platform_item_id: str,
        url: str,
        client: httpx.AsyncClient | None = None,
    ) -> AdapterFetchResult:
        # Must NOT starve Tiki jobs behind global_max_concurrency=2 while TGDD holds its 1-slot domain gate
        await asyncio.wait_for(both_tiki_done.wait(), timeout=2.0)
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=platform,
                    platform_item_id=platform_item_id,
                    platform_sku_id=f"sku-{platform_item_id}",
                    title=f"TGDD {platform_item_id}",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=12_000_000,
                        selling_price_vnd=10_500_000,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    async def _fast_tiki(
        platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
    ) -> AdapterFetchResult:
        nonlocal tiki_completed
        tiki_completed += 1
        if tiki_completed >= 2:
            both_tiki_done.set()
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id=f"sku-{platform_item_id}",
                    title=f"Tiki {platform_item_id}",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=900_000,
                        selling_price_vnd=750_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_retail_product", _blocking_tgdd)
    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fast_tiki)

    limiter = AsyncDomainRateLimiter(
        {
            "thegioididong.com": DomainPolicy(
                max_concurrency=1, requests_per_min=600, min_delay_sec=0.0
            ),
            "tiki.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0),
        }
    )
    runner = AsyncCrawlRunner(
        sf,
        queue,
        limiter,
        DomainCircuitBreaker(),
        global_max_concurrency=2,
    )
    try:
        stats = await runner.run_batch_once("w-hol", batch_size=10, now_utc=t0)
    finally:
        await runner.aclose()

    assert stats == {"claimed": 6, "ok": 6, "waf": 0, "errors": 0, "snapshots": 6}
    await engine.dispose()


async def test_empty_skus_ok_response_records_parse_error_and_empty_skus_code(
    tmp_path, monkeypatch
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_empty_skus.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)

    async with sf() as s:
        lid, _ = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="empty-1",
            url="https://tiki.vn/empty-p1.html",
            title="Empty SKU Item",
            poll_mode="worker_24x7",
        )
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key=f"sku_refresh:{lid}:empty",
                    listing_id=lid,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/empty-p1.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                )
            ],
        )
        await s.commit()

    async def _fake_empty_tiki(
        platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
    ) -> AdapterFetchResult:
        return AdapterFetchResult(status=FetchStatus.OK, skus=[])

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_empty_tiki)

    from dealtruth.db.schema import ParserHealthMetric

    async with AsyncCrawlRunner(
        sf,
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
    ) as runner:
        stats = await runner.run_batch_once("w-empty", now_utc=t0)

    assert stats["errors"] == 1
    assert stats["ok"] == 0
    async with sf() as s:
        dl = (
            await s.execute(select(IngestDeadLetter.error_code))
        ).one()
        assert dl.error_code == "EMPTY_SKUS"
        job = (await s.execute(select(CrawlJob.last_error_code, CrawlJob.status))).one()
        assert job.last_error_code == "EMPTY_SKUS"
        assert job.status == "queued"
        metric = (
            await s.execute(
                select(ParserHealthMetric.ok_count, ParserHealthMetric.parse_error_count)
            )
        ).one()
        assert metric.ok_count == 0
        assert metric.parse_error_count == 1
    await engine.dispose()


async def test_discovery_job_without_listing_id_preserves_canonical_peer_quotes_and_resets_failures(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.db.repository import record_observation_interval
    from dealtruth.db.schema import CanonicalProduct

    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_disc.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 18, 30, tzinfo=UTC)

    async with sf() as s:
        canon = CanonicalProduct(
            slug="sony-xm5-disc",
            name="Tai nghe Sony WH-1000XM5",
            brand="Sony",
            model_code="WH-1000XM5",
            category="tech_appliance",
        )
        s.add(canon)
        await s.flush()

        _, peer_sku = await upsert_listing_and_sku(
            s,
            platform="cellphones",
            platform_item_id="cps-peer-xm5",
            url="https://cellphones.com.vn/xm5.html",
            title="Sony WH-1000XM5",
            shop_name="CellphoneS",
            canonical_product_id=canon.id,
        )
        await record_observation_interval(
            s,
            peer_sku,
            PriceObservation(
                valid_from=t0 - timedelta(hours=1),
                original_price_vnd=6_990_000,
                selling_price_vnd=5_990_000,
                source_type=SourceType.WORKER_HTML,
            ),
        )

        target_lid, target_sku = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="9001",
            url="https://tiki.vn/sony-xm5-p9001.html",
            title="Sony WH-1000XM5",
            shop_name="Tiki Trading",
            poll_mode="worker_24x7",
            canonical_product_id=canon.id,
        )
        listing = await s.get(TrackedListing, target_lid)
        assert listing is not None
        listing.consecutive_failures = 2
        listing.last_error_code = "HTTP_ERROR"

        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="catalog_sitemap",
                    dedupe_key="sitemap:tiki:9001",
                    listing_id=None,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/sony-xm5-p9001.html",
                    crawl_tier="warm",
                    priority=50,
                    scheduled_at=t0,
                    payload_json={"platform_item_id": "9001"},
                )
            ],
        )
        await s.commit()

    async def _fake_tiki(
        platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
    ) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="default",
                    title="Sony WH-1000XM5",
                    shop_name="Tiki Trading",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=6_990_000,
                        selling_price_vnd=5_490_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki)
    async with AsyncCrawlRunner(
        sf,
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
    ) as runner:
        stats = await runner.run_batch_once("w-disc", now_utc=t0)

    assert stats["ok"] == 1
    async with sf() as s:
        snap = await s.get(SkuDealSnapshot, target_sku)
        assert snap is not None
        assert snap.peer_count == 1
        assert snap.peer_min_price_vnd == 5_990_000

        listing_after = await s.get(TrackedListing, target_lid)
        assert listing_after is not None
        assert listing_after.consecutive_failures == 0
        assert listing_after.last_error_code is None
        assert listing_after.last_polled_at is not None
    await engine.dispose()


async def test_per_job_savepoint_isolates_db_failure_from_healthy_sibling_jobs(
    tmp_path, monkeypatch
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_savepoint.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 19, 0, tzinfo=UTC)

    async with sf() as s:
        lid_ok, sku_ok = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="ok-item",
            url="https://tiki.vn/ok-p1.html",
            title="OK Item",
            poll_mode="worker_24x7",
        )
        lid_bad, sku_bad = await upsert_listing_and_sku(
            s,
            platform="cellphones",
            platform_item_id="bad-item",
            url="https://cellphones.com.vn/bad-item.html",
            title="Bad Item",
            poll_mode="worker_24x7",
        )
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="sp:ok",
                    listing_id=lid_ok,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/ok-p1.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                ),
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="sp:bad",
                    listing_id=lid_bad,
                    platform="cellphones",
                    domain_host="cellphones.com.vn",
                    target_url="https://cellphones.com.vn/bad-item.html",
                    crawl_tier="hot",
                    priority=20,
                    scheduled_at=t0,
                ),
            ],
        )
        await s.commit()

    async def _fake_tiki(platform_item_id: str, url: str = "", client=None) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="default",
                    title="OK Item",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=1_000_000,
                        selling_price_vnd=800_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    async def _fake_retail(platform, platform_item_id: str, url: str, client=None) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=platform,
                    platform_item_id=platform_item_id,
                    platform_sku_id="default",
                    title="Bad Item",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=2_000_000,
                        selling_price_vnd=1_500_000,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    real_upsert_snapshot = runner_mod.upsert_sku_deal_snapshot

    async def _failing_snapshot(session, sku_id, analysis, observed_at):
        if sku_id == sku_bad:
            raise RuntimeError("simulated DB failure on bad SKU")
        return await real_upsert_snapshot(session, sku_id, analysis, observed_at)

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki)
    monkeypatch.setattr(runner_mod, "fetch_retail_product", _fake_retail)
    monkeypatch.setattr(runner_mod, "upsert_sku_deal_snapshot", _failing_snapshot)

    emitted: list[CrawlSnapshotContract] = []
    async with AsyncCrawlRunner(
        sf,
        queue,
        AsyncDomainRateLimiter(
            {
                "tiki.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0),
                "cellphones.com.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0),
            }
        ),
        DomainCircuitBreaker(),
        on_snapshot=emitted.append,
    ) as runner:
        stats = await runner.run_batch_once("w-sp", now_utc=t0)

    assert stats == {"claimed": 2, "ok": 1, "waf": 0, "errors": 1, "snapshots": 1}
    assert len(emitted) == 1 and emitted[0].platform == Platform.TIKI

    async with sf() as s:
        assert (await s.scalars(select(PriceInterval.id).where(PriceInterval.sku_id == sku_ok))).all() != []
        assert (await s.scalars(select(PriceInterval.id).where(PriceInterval.sku_id == sku_bad))).all() == []
        jobs = {
            r.dedupe_key: (r.status, r.last_error_code)
            for r in (await s.execute(select(CrawlJob.dedupe_key, CrawlJob.status, CrawlJob.last_error_code))).all()
        }
        assert jobs["sp:ok"][0] == "done"
        assert jobs["sp:bad"][0] == "queued"
        assert jobs["sp:bad"][1] == "PERSISTENCE_ERROR"
        dls = (await s.scalars(select(IngestDeadLetter.error_code))).all()
        assert dls == ["PERSISTENCE_ERROR"]
    await engine.dispose()


async def test_post_commit_bronze_append_failure_preserves_remaining_contracts(
    tmp_path, monkeypatch
) -> None:
    import pyarrow.parquet as pq

    from dealtruth.platform import bronze_archiver as archiver_mod
    from dealtruth.platform.bronze_archiver import BronzeSnapshotArchiver

    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_bronze_err.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 19, 30, tzinfo=UTC)

    async with sf() as s:
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key=f"br:{i}",
                    listing_id=None,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url=f"https://tiki.vn/br-p{i}.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                )
                for i in range(1, 4)
            ],
        )
        await s.commit()

    async def _fake_tiki(platform_item_id: str, url: str = "", client=None) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id=f"sku-{platform_item_id}",
                    title=f"Item {platform_item_id}",
                    url=url,
                    observation=PriceObservation(
                        valid_from=t0,
                        original_price_vnd=1_000_000,
                        selling_price_vnd=800_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki)

    real_write_table = pq.write_table

    def _always_fail_write(*args, **kwargs):
        raise OSError("simulated disk full during auto-flush")

    monkeypatch.setattr(archiver_mod.pq, "write_table", _always_fail_write)

    archiver = BronzeSnapshotArchiver(tmp_path / "lake", flush_rows=2, flush_interval_sec=300)
    async with AsyncCrawlRunner(
        sf,
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
        on_snapshot=archiver.append,
    ) as runner:
        stats = await runner.run_batch_once("w-bronze", now_utc=t0)

    assert stats["ok"] == 3 and stats["snapshots"] == 3
    assert archiver._total_buffered == 3

    monkeypatch.setattr(archiver_mod.pq, "write_table", real_write_table)
    flushed = archiver.flush(force=True)
    assert len(flushed) == 1
    assert pq.read_table(flushed[0]).num_rows == 3

    # Verify explicit bronze_archiver= kwarg remains backward-compatible and flushes cleanly without duplicate appends
    async with sf() as s:
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="br:direct-kwarg",
                    listing_id=None,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/br-p4.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                )
            ],
        )
        await s.commit()

    direct_archiver = BronzeSnapshotArchiver(tmp_path / "lake_direct", flush_rows=1, flush_interval_sec=300)
    async with AsyncCrawlRunner(
        sf,
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
        bronze_archiver=direct_archiver,
        on_snapshot=direct_archiver.append,
    ) as runner:
        direct_stats = await runner.run_batch_once("w-bronze-direct", now_utc=t0)
    assert direct_stats["ok"] == 1
    direct_parts = list((tmp_path / "lake_direct" / "bronze" / "snapshots").rglob("part-*.parquet"))
    assert len(direct_parts) == 1
    assert pq.read_table(direct_parts[0]).num_rows == 1
    await engine.dispose()


async def test_async_crawl_runner_dispatches_instant_telegram_alert_with_cooldown_dedup(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.config import Settings
    from dealtruth.db.repository import record_observation_interval
    from dealtruth.db.schema import AlertEvent

    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'runner_alert.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    queue = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 20, 0, tzinfo=UTC)

    async with sf() as s:
        lid, sid = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="alert-1",
            url="https://tiki.vn/alert-p1.html",
            title="Deal Alert Item",
            shop_name="Tiki Trading",
            poll_mode="worker_24x7",
            target_price_vnd=5_500_000,
        )
        for d in range(30, 0, -1):
            await record_observation_interval(
                s,
                sid,
                PriceObservation(
                    valid_from=t0 - timedelta(days=d),
                    original_price_vnd=8_000_000,
                    selling_price_vnd=7_000_000,
                    source_type=SourceType.BACKFILL_IMPORT,
                ),
            )
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="alert:run1",
                    listing_id=lid,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/alert-p1.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                )
            ],
        )
        await s.commit()

    obs_ts = {"val": t0}

    async def _fake_tiki(platform_item_id: str, url: str = "", client=None) -> AdapterFetchResult:
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="default",
                    title="Deal Alert Item",
                    shop_name="Tiki Trading",
                    url=url,
                    observation=PriceObservation(
                        valid_from=obs_ts["val"],
                        original_price_vnd=8_000_000,
                        selling_price_vnd=5_000_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    sent_messages: list[tuple[str, str, str]] = []
    open_sessions = 0
    sessions_during_tg: list[int] = []

    @asynccontextmanager
    async def _counting_sf():
        nonlocal open_sessions
        async with sf() as session:
            open_sessions += 1
            try:
                yield session
            finally:
                open_sessions -= 1

    async def _fake_send_tg(token: str, chat_id: str, text: str) -> bool:
        sessions_during_tg.append(open_sessions)
        sent_messages.append((token, chat_id, text))
        return True

    monkeypatch.setattr(runner_mod, "fetch_tiki_product", _fake_tiki)
    monkeypatch.setattr(runner_mod, "send_telegram_message", _fake_send_tg)
    monkeypatch.setattr(
        runner_mod,
        "get_settings",
        lambda: Settings(telegram_bot_token="bot-tok", telegram_chat_id="-100123", alert_cooldown_hours=6),
    )

    async with AsyncCrawlRunner(
        _counting_sf,  # type: ignore[arg-type]
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
    ) as runner:
        s1 = await runner.run_batch_once("w-alert", now_utc=t0)
        assert s1["ok"] == 1
        assert len(sent_messages) == 1
        assert sessions_during_tg == [0]

        # Second poll within cooldown must NOT send duplicate instant alert
        obs_ts["val"] = t0 + timedelta(minutes=15)
        async with sf() as s:
            await queue.enqueue_batch(
                s,
                [
                    CrawlJobSpec(
                        job_type="sku_refresh",
                        dedupe_key="alert:run2",
                        listing_id=lid,
                        platform="tiki",
                        domain_host="tiki.vn",
                        target_url="https://tiki.vn/alert-p1.html",
                        crawl_tier="hot",
                        priority=10,
                        scheduled_at=obs_ts["val"],
                    )
                ],
            )
            await s.commit()

        s2 = await runner.run_batch_once("w-alert", now_utc=obs_ts["val"])
        assert s2["ok"] == 1
        assert len(sent_messages) == 1

    async with sf() as s:
        events = (await s.scalars(select(AlertEvent.id))).all()
        assert len(events) == 1

    # Blank telegram credentials must never fire send_telegram_message
    monkeypatch.setattr(
        runner_mod,
        "get_settings",
        lambda: Settings(telegram_bot_token="", telegram_chat_id="-100123", alert_cooldown_hours=6),
    )
    async with sf() as s:
        lid_blank, _ = await upsert_listing_and_sku(
            s,
            platform="tiki",
            platform_item_id="alert-blank",
            url="https://tiki.vn/alert-blank-p2.html",
            title="Deal Alert Blank Token",
            shop_name="Tiki Trading",
            poll_mode="worker_24x7",
            target_price_vnd=5_500_000,
        )
        await queue.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="alert:blank",
                    listing_id=lid_blank,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/alert-blank-p2.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                )
            ],
        )
        await s.commit()

    async with AsyncCrawlRunner(
        _counting_sf,  # type: ignore[arg-type]
        queue,
        AsyncDomainRateLimiter({"tiki.vn": DomainPolicy(max_concurrency=2, requests_per_min=600, min_delay_sec=0.0)}),
        DomainCircuitBreaker(),
    ) as runner:
        s3 = await runner.run_batch_once("w-alert-blank", now_utc=t0)
        assert s3["ok"] == 1
        assert len(sent_messages) == 1
    await engine.dispose()
