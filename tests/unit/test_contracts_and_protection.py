"""Unit tests for CrawlSnapshotContract, AsyncDomainRateLimiter, and DomainCircuitBreaker."""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from dealtruth.adapters.base import AdapterSkuPayload, FetchStatus
from dealtruth.api.schemas import SnapshotIngestRequest
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.models import Platform, PriceObservation, SourceType
from dealtruth.platform.circuit_breaker import CircuitState, DomainCircuitBreaker
from dealtruth.platform.contracts import (
    CrawlSnapshotContract,
    adapter_sku_to_contract,
    classify_contract_error,
    compute_event_id,
    ingest_request_to_contract,
)
from dealtruth.platform.queue import CrawlJobSpec, PostgresCrawlQueue
from dealtruth.platform.rate_limiter import (
    DEFAULT_DOMAIN_POLICIES,
    AsyncDomainRateLimiter,
    DomainPolicy,
)


def test_compute_event_id_deterministic_per_utc_minute_and_source() -> None:
    utc_ts = datetime(2026, 12, 11, 10, 15, 42, tzinfo=UTC)
    vn_ts = datetime(2026, 12, 11, 17, 15, 9, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))

    expected = hashlib.sha256(b"tiki|12345|sku-1|202612111015|worker_api").hexdigest()
    eid_utc = compute_event_id(Platform.TIKI, "12345", "sku-1", utc_ts, SourceType.WORKER_API)
    eid_vn = compute_event_id(Platform.TIKI, "12345", "sku-1", vn_ts, SourceType.WORKER_API)

    assert eid_utc == expected
    assert eid_vn == expected
    assert len(eid_utc) == 64

    next_min = compute_event_id(
        Platform.TIKI, "12345", "sku-1", utc_ts + timedelta(minutes=1), SourceType.WORKER_API
    )
    diff_source = compute_event_id(
        Platform.TIKI, "12345", "sku-1", utc_ts, SourceType.EXTENSION_CAPTURE
    )
    assert next_min != eid_utc
    assert diff_source != eid_utc


def test_crawl_snapshot_contract_validation_boundaries_and_pii_guard() -> None:
    ts = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    valid_payload = AdapterSkuPayload(
        platform=Platform.TIKI,
        platform_item_id="276118815",
        platform_sku_id="276118816",
        title="Tai nghe Sony WH-1000XM5",
        shop_id="1",
        shop_name="Tiki Trading",
        is_official_mall=True,
        url="https://tiki.vn/tai-nghe-sony-p276118815.html",
        observation=PriceObservation(
            valid_from=ts,
            original_price_vnd=6_990_000,
            selling_price_vnd=5_490_000,
            pack_quantity=1.0,
            unit_label="chiếc",
            source_type=SourceType.WORKER_API,
        ),
    )

    contract = adapter_sku_to_contract(valid_payload, extractor_version="tiki-v2", http_status=200)
    assert contract.schema_version == "1.0"
    assert contract.observed_at.tzinfo == UTC
    assert contract.source_confidence == 1.0
    assert contract.extractor_version == "tiki-v2"
    assert contract.raw_metadata["http_status"] == 200

    # Zero-price schema drift is classified distinctly from general contract errors
    zero_payload = valid_payload.model_copy(
        update={
            "observation": valid_payload.observation.model_copy(update={"selling_price_vnd": 0}),
        }
    )
    with pytest.raises(ValidationError) as exc_zero:
        adapter_sku_to_contract(zero_payload, extractor_version="tiki-v2")
    assert classify_contract_error(exc_zero.value) == "SCHEMA_DRIFT_ZERO_PRICE"

    # Below 1,000 VND floor or above 500M cap -> CONTRACT_VALIDATION_ERROR
    below_floor = valid_payload.model_copy(
        update={
            "observation": valid_payload.observation.model_copy(update={"selling_price_vnd": 999}),
        }
    )
    with pytest.raises(ValidationError) as exc_floor:
        adapter_sku_to_contract(below_floor, extractor_version="tiki-v2")
    assert classify_contract_error(exc_floor.value) == "CONTRACT_VALIDATION_ERROR"

    # URL platform mismatch or non-allowlisted domain rejected
    mismatched_url = valid_payload.model_copy(update={"url": "https://cellphones.com.vn/sony-xm5.html"})
    with pytest.raises(ValidationError) as exc_url:
        adapter_sku_to_contract(mismatched_url, extractor_version="tiki-v2")
    assert classify_contract_error(exc_url.value) == "CONTRACT_VALIDATION_ERROR"

    evil_url = valid_payload.model_copy(update={"url": "https://evil.example.com/p276118815.html"})
    with pytest.raises(ValidationError):
        adapter_sku_to_contract(evil_url, extractor_version="tiki-v2")

    # Pack quantity bounds (0.0, 500.0] and original_price_vnd cap [0, 1_000_000_000]
    with pytest.raises(ValidationError):
        CrawlSnapshotContract(
            **{
                **contract.model_dump(),
                "pack_quantity": 501.0,
            }
        )
    with pytest.raises(ValidationError):
        CrawlSnapshotContract(
            **{
                **contract.model_dump(),
                "original_price_vnd": 1_000_000_001,
            }
        )

    # Naive datetime rejected directly on CrawlSnapshotContract
    with pytest.raises(ValidationError):
        CrawlSnapshotContract(
            **{
                **contract.model_dump(),
                "observed_at": datetime(2026, 12, 11, 12, 0),
            }
        )

    # Sensitive PII/cookie keys forbidden in raw_metadata (including nested dicts)
    with pytest.raises(ValidationError):
        CrawlSnapshotContract(
            **{
                **contract.model_dump(),
                "raw_metadata": {"cookie": "session=secret"},
            }
        )
    with pytest.raises(ValidationError):
        CrawlSnapshotContract(
            **{
                **contract.model_dump(),
                "raw_metadata": {"headers": {"Authorization": "Bearer secret"}},
            }
        )


def test_ingest_request_to_contract_clock_skew_opt_in() -> None:
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    historical_req = SnapshotIngestRequest(
        platform=Platform.SHOPEE,
        platform_item_id="88201679.25912345678",
        platform_sku_id="sku-a",
        title="Loa JBL Go 4",
        url="https://shopee.vn/Loa-JBL-Go-4-i.88201679.25912345678",
        original_price_vnd=1_090_000,
        selling_price_vnd=890_000,
        observed_at=datetime(2025, 1, 15, 8, 0, tzinfo=UTC),
    )

    # Default strict_clock_skew=False preserves historical fixtures & backfill
    historical_contract = ingest_request_to_contract(
        historical_req,
        source_confidence=0.85,
        client_fingerprint_hash="a" * 64,
        now_utc=now,
    )
    assert historical_contract.observed_at == datetime(2025, 1, 15, 8, 0, tzinfo=UTC)
    assert historical_contract.source_type == SourceType.EXTENSION_CAPTURE

    # strict_clock_skew=True rejects >30d old or >+600s future timestamps, while accepting <= +600s
    with pytest.raises(ValueError):
        ingest_request_to_contract(
            historical_req,
            source_confidence=0.85,
            now_utc=now,
            strict_clock_skew=True,
        )

    accepted_450_req = historical_req.model_copy(update={"observed_at": now + timedelta(seconds=450)})
    accepted_450_contract = ingest_request_to_contract(
        accepted_450_req,
        source_confidence=0.85,
        now_utc=now,
        strict_clock_skew=True,
    )
    assert accepted_450_contract.observed_at == now + timedelta(seconds=450)

    future_req = historical_req.model_copy(update={"observed_at": now + timedelta(seconds=601)})
    with pytest.raises(ValueError):
        ingest_request_to_contract(
            future_req,
            source_confidence=0.85,
            now_utc=now,
            strict_clock_skew=True,
        )

    valid_live_req = historical_req.model_copy(update={"observed_at": now + timedelta(seconds=120)})
    live_contract = ingest_request_to_contract(
        valid_live_req,
        source_confidence=0.85,
        now_utc=now,
        strict_clock_skew=True,
    )
    assert live_contract.observed_at == now + timedelta(seconds=120)


async def test_rate_limiter_default_policies_and_concurrency_pacing() -> None:
    assert DEFAULT_DOMAIN_POLICIES["tiki.vn"] == DomainPolicy(
        max_concurrency=3, requests_per_min=45, min_delay_sec=0.8
    )
    assert DEFAULT_DOMAIN_POLICIES["cellphones.com.vn"] == DomainPolicy(
        max_concurrency=2, requests_per_min=20, min_delay_sec=2.0
    )
    assert DEFAULT_DOMAIN_POLICIES["fptshop.com.vn"] == DomainPolicy(
        max_concurrency=2, requests_per_min=20, min_delay_sec=2.0
    )
    assert DEFAULT_DOMAIN_POLICIES["thegioididong.com"] == DomainPolicy(
        max_concurrency=1, requests_per_min=12, min_delay_sec=3.5
    )
    assert DEFAULT_DOMAIN_POLICIES["open-api.affiliate.shopee.vn"] == DomainPolicy(
        max_concurrency=2, requests_per_min=30, min_delay_sec=1.0
    )
    assert DEFAULT_DOMAIN_POLICIES["api.accesstrade.vn"] == DomainPolicy(
        max_concurrency=2, requests_per_min=30, min_delay_sec=1.0
    )

    limiter = AsyncDomainRateLimiter(
        {
            "www.cellphones.com.vn": DomainPolicy(
                max_concurrency=2, requests_per_min=1200, min_delay_sec=0.04
            )
        }
    )
    active = 0
    max_active = 0
    acquire_times: list[float] = []
    loop = asyncio.get_running_loop()

    async def _worker(host: str) -> None:
        nonlocal active, max_active
        async with limiter.acquire(host):
            acquire_times.append(loop.time())
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.03)
            active -= 1

    await asyncio.gather(
        _worker("cellphones.com.vn"),
        _worker("www.cellphones.com.vn"),
        _worker("https://cellphones.com.vn/iphone-16.html"),
        _worker("CELLPHONES.COM.VN."),
    )
    assert max_active <= 2
    assert len(acquire_times) == 4
    acquire_times.sort()
    gaps = [acquire_times[i] - acquire_times[i - 1] for i in range(1, len(acquire_times))]
    assert all(gap >= 0.035 for gap in gaps)


async def test_waf_storm_isolates_domain_without_starving_healthy_domains(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'cb.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    cb = DomainCircuitBreaker()
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    async with sf() as s:
        for _ in range(3):
            state = await cb.record_outcome(
                s, "thegioididong.com", "tgdd", FetchStatus.WAF_BLOCKED, now_utc=t0
            )
        assert state == CircuitState.OPEN
        blocked, half_open = await cb.get_domain_gate(s, now_utc=t0 + timedelta(minutes=5))
        assert "thegioididong.com" in blocked and "thegioididong.com" not in half_open
        await q.enqueue_batch(
            s,
            [
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="tgdd:1",
                    listing_id=None,
                    platform="tgdd",
                    domain_host="www.thegioididong.com",
                    target_url="https://www.thegioididong.com/dtdd/a",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                ),
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="tgdd:2",
                    listing_id=None,
                    platform="tgdd",
                    domain_host="www.thegioididong.com",
                    target_url="https://www.thegioididong.com/dtdd/b",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                ),
                CrawlJobSpec(
                    job_type="sku_refresh",
                    dedupe_key="tiki:1",
                    listing_id=None,
                    platform="tiki",
                    domain_host="tiki.vn",
                    target_url="https://tiki.vn/p1.html",
                    crawl_tier="hot",
                    priority=10,
                    scheduled_at=t0,
                ),
            ],
        )
        claimed = await q.claim_batch(
            s,
            "w1",
            batch_size=10,
            lease_sec=60,
            exclude_domains=blocked,
            half_open_domains=half_open,
            now_utc=t0,
        )
        assert [j.domain_host for j in claimed] == ["tiki.vn"]

        # After 15m cooldown -> HALF_OPEN: claim exactly 1/2 TGDD jobs and lock concurrent probes
        t1 = t0 + timedelta(minutes=16)
        blocked1, half_open1 = await cb.get_domain_gate(s, now_utc=t1, probe_lease_sec=120)
        assert "thegioididong.com" in half_open1 and "thegioididong.com" not in blocked1
        probe_jobs = await q.claim_batch(
            s,
            "w1",
            batch_size=10,
            lease_sec=60,
            exclude_domains=blocked1,
            half_open_domains=half_open1,
            now_utc=t1,
        )
        assert len(probe_jobs) == 1 and probe_jobs[0].domain_host == "thegioididong.com"
        await cb.mark_probe_started(s, "thegioididong.com", now_utc=t1)
        blocked_during, _ = await cb.get_domain_gate(
            s, now_utc=t1 + timedelta(seconds=10), probe_lease_sec=120
        )
        assert "thegioididong.com" in blocked_during
        assert (
            await q.claim_batch(
                s,
                "w2",
                batch_size=10,
                lease_sec=60,
                exclude_domains=blocked_during,
                now_utc=t1 + timedelta(seconds=10),
            )
            == []
        )

        # Probe hits WAF -> re-opens with doubled cooldown (30m); after 31m probe OK -> CLOSED
        assert (
            await cb.record_outcome(
                s, "thegioididong.com", "tgdd", FetchStatus.WAF_BLOCKED, now_utc=t1
            )
            == CircuitState.OPEN
        )
        blocked_reopen, _ = await cb.get_domain_gate(s, now_utc=t1 + timedelta(minutes=25))
        assert "thegioididong.com" in blocked_reopen
        t2 = t1 + timedelta(minutes=31)
        assert (
            await cb.record_outcome(s, "thegioididong.com", "tgdd", FetchStatus.OK, now_utc=t2)
            == CircuitState.CLOSED
        )
    await engine.dispose()


async def test_circuit_breaker_ratio_trip_and_manual_reset(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'cb_ratio.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    cb = DomainCircuitBreaker()
    t0 = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)

    async with sf() as s:
        # < 5 samples must not trip on ratio alone (1 OK + 1 WAF = 50% on 2 samples)
        assert await cb.record_outcome(s, "fptshop.com.vn", "fptshop", FetchStatus.OK, now_utc=t0) == CircuitState.CLOSED
        assert (
            await cb.record_outcome(s, "fptshop.com.vn", "fptshop", FetchStatus.WAF_BLOCKED, now_utc=t0)
            == CircuitState.CLOSED
        )

        # Add 3 OK (total 5: 1 WAF / 5 = 20% < 30%) -> stays CLOSED
        for _ in range(3):
            assert (
                await cb.record_outcome(s, "fptshop.com.vn", "fptshop", FetchStatus.OK, now_utc=t0)
                == CircuitState.CLOSED
            )

        # 6th request is WAF (2 / 6 = 33.3% >= 30%, consecutive_waf=1 < 3) -> trips to OPEN
        assert (
            await cb.record_outcome(s, "fptshop.com.vn", "fptshop", FetchStatus.WAF_BLOCKED, now_utc=t0)
            == CircuitState.OPEN
        )

        # Manual reset moves OPEN -> HALF_OPEN; unknown domain returns False
        assert await cb.reset_to_half_open(s, "www.fptshop.com.vn") is True
        assert await cb.reset_to_half_open(s, "unknown.example.com") is False
        blocked, half_open = await cb.get_domain_gate(s, now_utc=t0 + timedelta(seconds=5))
        assert "fptshop.com.vn" in half_open and "fptshop.com.vn" not in blocked

        # Escalating cooldown across half-open WAF failures: 15m -> 30m -> 60m -> 240m -> 240m
        t_cur = t0 + timedelta(seconds=10)
        for expected_mins in (30, 60, 240, 240):
            assert (
                await cb.record_outcome(
                    s, "fptshop.com.vn", "fptshop", FetchStatus.WAF_BLOCKED, now_utc=t_cur
                )
                == CircuitState.OPEN
            )
            blocked_before, _ = await cb.get_domain_gate(
                s, now_utc=t_cur + timedelta(minutes=expected_mins - 1)
            )
            assert "fptshop.com.vn" in blocked_before
            t_cur = t_cur + timedelta(minutes=expected_mins + 1)
            _, half_open_after = await cb.get_domain_gate(s, now_utc=t_cur)
            assert "fptshop.com.vn" in half_open_after
    await engine.dispose()


async def test_rate_limiter_enforces_requests_per_min_token_bucket() -> None:
    limiter = AsyncDomainRateLimiter(
        {
            "tiki.vn": DomainPolicy(
                max_concurrency=2, requests_per_min=1200, min_delay_sec=0.0
            )
        }
    )
    loop = asyncio.get_running_loop()
    t_start = loop.time()

    async def _hit() -> None:
        async with limiter.acquire("tiki.vn"):
            return None

    await asyncio.gather(*(_hit() for _ in range(4)))
    elapsed = loop.time() - t_start
    # Initial capacity=2 (burst 2), next 2 tokens refill at 20 req/sec -> >= ~0.09s
    assert elapsed >= 0.085


async def test_concurrent_get_domain_gate_yields_half_open_probe_to_at_most_one_caller(
    tmp_path,
) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'cb_conc.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    cb = DomainCircuitBreaker()
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)

    async with sf() as s:
        for _ in range(3):
            await cb.record_outcome(s, "thegioididong.com", "tgdd", FetchStatus.WAF_BLOCKED, now_utc=t0)
        await s.commit()

    # Cooldown expired at t1 -> two concurrent callers race for the single half-open probe
    t1 = t0 + timedelta(minutes=16)
    barrier1 = asyncio.Barrier(2)

    async def _probe_gate(ts: datetime) -> tuple[set[str], set[str]]:
        async with sf() as s:
            await barrier1.wait()
            res = await cb.get_domain_gate(s, now_utc=ts, probe_lease_sec=120)
            await s.commit()
            return res

    res_a, res_b = await asyncio.gather(_probe_gate(t1), _probe_gate(t1))
    winners = [r for r in (res_a, res_b) if "thegioididong.com" in r[1]]
    losers = [r for r in (res_a, res_b) if "thegioididong.com" in r[0]]
    assert len(winners) == 1
    assert len(losers) == 1
    assert "thegioididong.com" not in winners[0][0]
    assert "thegioididong.com" not in losers[0][1]

    # Also after manual reset_to_half_open (last_probe_at IS NULL), only 1 concurrent caller wins
    async with sf() as s:
        assert await cb.reset_to_half_open(s, "thegioididong.com") is True
        await s.commit()

    barrier2 = asyncio.Barrier(2)

    async def _probe_after_reset(ts: datetime) -> tuple[set[str], set[str]]:
        async with sf() as s:
            await barrier2.wait()
            res = await cb.get_domain_gate(s, now_utc=ts, probe_lease_sec=120)
            await s.commit()
            return res

    t2 = t1 + timedelta(minutes=1)
    r_reset_a, r_reset_b = await asyncio.gather(_probe_after_reset(t2), _probe_after_reset(t2))
    reset_winners = [r for r in (r_reset_a, r_reset_b) if "thegioididong.com" in r[1]]
    reset_losers = [r for r in (r_reset_a, r_reset_b) if "thegioididong.com" in r[0]]
    assert len(reset_winners) == 1
    assert len(reset_losers) == 1
    await engine.dispose()


async def test_circuit_breaker_rolling_window_resets_under_continuous_traffic(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'cb_window.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    cb = DomainCircuitBreaker()
    t0 = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)

    async with sf() as s:
        # Steady continuous polling every 5 minutes (no 30m idle gap) for 110 OK requests
        cur = t0
        for _ in range(110):
            cur += timedelta(minutes=5)
            state = await cb.record_outcome(s, "tiki.vn", "tiki", FetchStatus.OK, now_utc=cur)
            assert state == CircuitState.CLOSED

        # Interleaved burst (WAF, WAF, OK) x 5 never hits 3 consecutive WAFs,
        # but with bounded window reset at 50 it reaches >= 30% WAF and trips OPEN.
        tripped = False
        for idx in range(15):
            cur += timedelta(minutes=5)
            status = FetchStatus.OK if (idx % 3 == 2) else FetchStatus.WAF_BLOCKED
            state = await cb.record_outcome(s, "tiki.vn", "tiki", status, now_utc=cur)
            if state == CircuitState.OPEN:
                tripped = True
                break
        assert tripped is True
    await engine.dispose()
