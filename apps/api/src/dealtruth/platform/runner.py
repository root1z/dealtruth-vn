"""Async crawl runner executing leased jobs with shared HTTP pooling and zero-IO DB sessions."""

import asyncio
import inspect
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.adapters.discovery import parse_product_url
from dealtruth.adapters.retail_vn import RETAIL_HEADERS, fetch_retail_product
from dealtruth.adapters.tiki import fetch_tiki_product
from dealtruth.db.repository import (
    _ensure_utc,
    load_cross_shop_quotes,
    load_peer_selling_prices,
    load_sku_observations,
    normalize_domain_host,
    record_dead_letter,
    record_observation_interval,
    upsert_listing_and_sku,
    upsert_sku_deal_snapshot,
)
from dealtruth.db.schema import CrawlRun, TrackedListing
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import Platform
from dealtruth.platform.bronze_archiver import BronzeSnapshotArchiver
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.contracts import (
    CrawlSnapshotContract,
    adapter_sku_to_contract,
    classify_contract_error,
)
from dealtruth.platform.drift_detector import record_parse_metrics
from dealtruth.platform.queue import ClaimedJob, JobQueueBackend
from dealtruth.platform.rate_limiter import AsyncDomainRateLimiter

_WAF_HANDOFF_FAILURES = 2
_RETAIL_WORKER_PLATFORMS = frozenset({Platform.TGDD, Platform.CELLPHONES, Platform.FPTSHOP})
_HTTP_FETCH_JOB_TYPES: tuple[str, ...] = ("sku_refresh", "catalog_sitemap", "catalog_search")
_UNSET: Any = object()


class ParseMetricHook(Protocol):
    async def __call__(
        self,
        session: AsyncSession,
        *,
        platform: str,
        extractor_version: str,
        status: FetchStatus,
        latency_ms: int,
        zero_price: bool = False,
        missing_title: bool = False,
        missing_orig_price: bool = False,
        missing_thumb: bool = False,
        missing_specs: bool = False,
        now_utc: datetime | None = None,
    ) -> None: ...


@dataclass(frozen=True)
class _ListingMeta:
    platform_item_id: str
    canonical_product_id: int | None
    consecutive_failures: int


@dataclass
class _JobFetchOutcome:
    job: ClaimedJob
    result: AdapterFetchResult
    latency_ms: int


def _build_default_http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers=RETAIL_HEADERS,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        timeout=httpx.Timeout(connect=5.0, read=15.0, write=10.0, pool=5.0),
        follow_redirects=True,
    )


class AsyncCrawlRunner:
    """Execute leased crawl jobs concurrently using shared HTTP pooling and short DB transactions."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        queue: JobQueueBackend,
        rate_limiter: AsyncDomainRateLimiter,
        circuit_breaker: DomainCircuitBreaker,
        *,
        http_client: httpx.AsyncClient | None = None,
        global_max_concurrency: int = 8,
        lease_sec: int = 120,
        extractor_version: str = "v1",
        job_types: Sequence[str] | None = _HTTP_FETCH_JOB_TYPES,
        on_snapshot: Callable[[CrawlSnapshotContract], None] | None = None,
        on_parse_metric: ParseMetricHook | None = _UNSET,
        bronze_archiver: BronzeSnapshotArchiver | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.queue = queue
        self.rate_limiter = rate_limiter
        self.circuit_breaker = circuit_breaker
        self._owns_client = http_client is None
        self.http_client = http_client or _build_default_http_client()
        self.global_max_concurrency = max(1, int(global_max_concurrency))
        self.lease_sec = max(1, int(lease_sec))
        self.extractor_version = extractor_version
        self.job_types = tuple(job_types) if job_types is not None else None
        self.on_snapshot = on_snapshot
        self.on_parse_metric = record_parse_metrics if on_parse_metric is _UNSET else on_parse_metric
        self.bronze_archiver = bronze_archiver

    async def __aenter__(self) -> "AsyncCrawlRunner":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client and not self.http_client.is_closed:
            await self.http_client.aclose()

    def _ensure_http_client(self) -> httpx.AsyncClient:
        if self.http_client.is_closed and self._owns_client:
            self.http_client = _build_default_http_client()
        return self.http_client

    def _resolve_item_id(self, job: ClaimedJob, meta: _ListingMeta | None) -> str:
        from_payload = str((job.payload_json or {}).get("platform_item_id") or "").strip()
        if from_payload:
            return from_payload
        if meta is not None and meta.platform_item_id:
            return meta.platform_item_id
        return parse_product_url(job.target_url).platform_item_id

    async def _dispatch_fetch(self, job: ClaimedJob, item_id: str) -> AdapterFetchResult:
        client = self._ensure_http_client()
        plat = Platform(job.platform)
        if plat == Platform.TIKI:
            return await fetch_tiki_product(item_id, url=job.target_url, client=client)
        if plat in _RETAIL_WORKER_PLATFORMS:
            return await fetch_retail_product(plat, item_id, job.target_url, client=client)
        return AdapterFetchResult(
            status=FetchStatus.PARSE_ERROR,
            error_message=f"Platform '{job.platform}' is not supported by HTTP worker runner",
        )

    async def _update_listing_status(
        self,
        session: AsyncSession,
        listing_id: int | None,
        *,
        polled_at: datetime,
        error_code: str | None,
        consecutive_failures: int,
        poll_mode: str | None = None,
    ) -> None:
        if listing_id is None:
            return
        vals: dict[str, object] = {
            "last_polled_at": polled_at,
            "last_error_code": error_code,
            "consecutive_failures": consecutive_failures,
        }
        if poll_mode is not None:
            vals["poll_mode"] = poll_mode
        await session.execute(
            update(TrackedListing)
            .where(TrackedListing.id == listing_id)
            .values(**vals)
            .execution_options(synchronize_session="fetch")
        )

    async def _emit_metric(
        self,
        session: AsyncSession,
        *,
        platform: str,
        status: FetchStatus,
        latency_ms: int,
        now_utc: datetime,
        zero_price: bool = False,
        missing_title: bool = False,
        missing_orig_price: bool = False,
        missing_thumb: bool = False,
        missing_specs: bool = False,
    ) -> None:
        if self.on_parse_metric is None:
            return
        await self.on_parse_metric(
            session,
            platform=platform,
            extractor_version=self.extractor_version,
            status=status,
            latency_ms=latency_ms,
            zero_price=zero_price,
            missing_title=missing_title,
            missing_orig_price=missing_orig_price,
            missing_thumb=missing_thumb,
            missing_specs=missing_specs,
            now_utc=now_utc,
        )

    async def _persist_valid_sku(
        self,
        session: AsyncSession,
        sku_payload: AdapterSkuPayload,
        contract: CrawlSnapshotContract,
        canonical_id: int | None,
    ) -> None:
        obs = sku_payload.observation.model_copy(
            update={
                "valid_from": contract.observed_at,
                "source_confidence": contract.source_confidence,
            }
        )
        l_id, sku_id = await upsert_listing_and_sku(
            session,
            platform=sku_payload.platform.value,
            platform_item_id=sku_payload.platform_item_id,
            url=sku_payload.url,
            thumbnail_url=sku_payload.thumbnail_url,
            description=sku_payload.description,
            specs_json=sku_payload.specs,
            title=sku_payload.title,
            shop_id=sku_payload.shop_id,
            shop_name=sku_payload.shop_name,
            is_official_mall=sku_payload.is_official_mall,
            poll_mode="worker_24x7",
            canonical_product_id=canonical_id,
            platform_sku_id=sku_payload.platform_sku_id,
            sku_name=sku_payload.sku_name,
            attributes_json=sku_payload.attributes_json,
            pack_quantity=obs.pack_quantity,
            unit_label=obs.unit_label,
        )
        await record_observation_interval(session, sku_id, obs)
        history = await load_sku_observations(session, sku_id)
        prior_only = [h for h in history if h.valid_from < contract.observed_at]
        peers = await load_peer_selling_prices(session, l_id, sku_id)
        cross = await load_cross_shop_quotes(session, canonical_id, l_id)
        analysis = evaluate_sku_deal(
            obs,
            prior_only,
            now_ts=contract.observed_at,
            listing_peer_selling_prices=peers,
            cross_shop_quotes=cross,
        )
        await upsert_sku_deal_snapshot(session, sku_id, analysis, contract.observed_at)

    async def run_batch_once(
        self,
        worker_id: str,
        batch_size: int = 24,
        *,
        now_utc: datetime | None = None,
    ) -> dict[str, int]:
        """Claim a batch, fetch concurrently with no open DB session, and persist outcomes."""
        started_at = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        t_mono_start = time.monotonic()

        # Phase (a): Short DB transaction to gate, claim, mark half-open probes, and read listing metadata
        listing_meta_by_id: dict[int, _ListingMeta] = {}
        async with self.session_factory() as session:
            blocked, half_open = await self.circuit_breaker.get_domain_gate(
                session, now_utc=started_at, probe_lease_sec=self.lease_sec
            )
            claimed_jobs = await self.queue.claim_batch(
                session,
                worker_id=worker_id,
                batch_size=batch_size,
                lease_sec=self.lease_sec,
                exclude_domains=blocked,
                half_open_domains=half_open,
                job_types=self.job_types,
                now_utc=started_at,
            )
            for job in claimed_jobs:
                if normalize_domain_host(job.domain_host) in half_open:
                    await self.circuit_breaker.mark_probe_started(
                        session, job.domain_host, now_utc=started_at
                    )

            listing_ids = list({j.listing_id for j in claimed_jobs if j.listing_id is not None})
            if listing_ids:
                meta_rows = (
                    await session.execute(
                        select(
                            TrackedListing.id,
                            TrackedListing.platform_item_id,
                            TrackedListing.canonical_product_id,
                            TrackedListing.consecutive_failures,
                        ).where(TrackedListing.id.in_(listing_ids))
                    )
                ).all()
                listing_meta_by_id = {
                    r.id: _ListingMeta(
                        platform_item_id=r.platform_item_id,
                        canonical_product_id=r.canonical_product_id,
                        consecutive_failures=int(r.consecutive_failures or 0),
                    )
                    for r in meta_rows
                }
            await session.commit()

        if not claimed_jobs:
            return {"claimed": 0, "ok": 0, "waf": 0, "errors": 0, "snapshots": 0}

        # Phase (b): Concurrent HTTP fetches with NO DB session held open
        global_sem = asyncio.Semaphore(self.global_max_concurrency)

        async def _fetch_job(job: ClaimedJob) -> _JobFetchOutcome:
            t0 = time.monotonic()
            meta = listing_meta_by_id.get(job.listing_id) if job.listing_id is not None else None
            try:
                item_id = self._resolve_item_id(job, meta)
                async with self.rate_limiter.acquire(job.domain_host), global_sem:
                    result = await self._dispatch_fetch(job, item_id)
            except Exception as exc:  # noqa: BLE001
                result = AdapterFetchResult(
                    status=FetchStatus.PARSE_ERROR,
                    error_message=str(exc) or type(exc).__name__,
                )
            latency_ms = max(0, round((time.monotonic() - t0) * 1000))
            return _JobFetchOutcome(job=job, result=result, latency_ms=latency_ms)

        outcomes = await asyncio.gather(*(_fetch_job(j) for j in claimed_jobs))

        # Phase (c): Short DB transaction to persist circuit state, intervals, DLQ, Gold, and CrawlRun
        outcome_now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        jobs_ok = 0
        jobs_waf = 0
        jobs_error = 0
        snapshots_archived = 0
        emitted_contracts: list[CrawlSnapshotContract] = []

        async with self.session_factory() as session:
            for item in outcomes:
                job = item.job
                result = item.result
                meta = listing_meta_by_id.get(job.listing_id) if job.listing_id is not None else None

                await self.circuit_breaker.record_outcome(
                    session, job.domain_host, job.platform, result.status, now_utc=outcome_now
                )

                if result.status == FetchStatus.WAF_BLOCKED:
                    jobs_waf += 1
                    next_failures = (meta.consecutive_failures if meta else 0) + 1
                    await self._update_listing_status(
                        session,
                        job.listing_id,
                        polled_at=outcome_now,
                        error_code="WAF_BLOCKED",
                        consecutive_failures=next_failures,
                        poll_mode=(
                            "needs_extension_capture"
                            if next_failures >= _WAF_HANDOFF_FAILURES
                            else None
                        ),
                    )
                    await record_dead_letter(
                        session,
                        source="async_crawl_runner",
                        platform=job.platform,
                        error_reason=result.error_message or "WAF blocked",
                        raw_payload=result.raw_snippet or job.target_url,
                        error_code="WAF_BLOCKED",
                        job_id=job.id,
                    )
                    await self.queue.nack(
                        session,
                        job.id,
                        error_code="WAF_BLOCKED",
                        retry_after_sec=900,
                        now_utc=outcome_now,
                    )
                    await self._emit_metric(
                        session,
                        platform=job.platform,
                        status=FetchStatus.WAF_BLOCKED,
                        latency_ms=item.latency_ms,
                        now_utc=outcome_now,
                    )
                    continue

                if result.status != FetchStatus.OK or not result.skus:
                    jobs_error += 1
                    err_code = result.status.value.upper()
                    await self._update_listing_status(
                        session,
                        job.listing_id,
                        polled_at=outcome_now,
                        error_code=err_code,
                        consecutive_failures=(meta.consecutive_failures if meta else 0) + 1,
                    )
                    await record_dead_letter(
                        session,
                        source="async_crawl_runner",
                        platform=job.platform,
                        error_reason=result.error_message or f"Adapter failed: {result.status.value}",
                        raw_payload=result.raw_snippet or json.dumps({"url": job.target_url}),
                        error_code=err_code,
                        job_id=job.id,
                    )
                    await self.queue.nack(
                        session, job.id, error_code=err_code, now_utc=outcome_now
                    )
                    await self._emit_metric(
                        session,
                        platform=job.platform,
                        status=result.status,
                        latency_ms=item.latency_ms,
                        now_utc=outcome_now,
                    )
                    continue

                canonical_id = meta.canonical_product_id if meta is not None else None
                valid_pairs: list[tuple[AdapterSkuPayload, CrawlSnapshotContract]] = []
                last_contract_err_code = "CONTRACT_VALIDATION_ERROR"
                any_zero_price = False
                any_missing_title = False
                any_missing_orig = False
                any_missing_thumb = False
                any_missing_specs = False

                for sku_payload in result.skus:
                    any_missing_title = any_missing_title or not bool((sku_payload.title or "").strip())
                    any_missing_orig = any_missing_orig or (sku_payload.observation.original_price_vnd <= 0)
                    any_missing_thumb = any_missing_thumb or not bool(
                        (sku_payload.thumbnail_url or "").strip()
                    )
                    any_missing_specs = any_missing_specs or not bool(sku_payload.specs)
                    try:
                        contract = adapter_sku_to_contract(
                            sku_payload, extractor_version=self.extractor_version, http_status=200
                        )
                        valid_pairs.append((sku_payload, contract))
                    except (ValidationError, ValueError) as exc:
                        err_code = classify_contract_error(exc)
                        last_contract_err_code = err_code
                        if err_code == "SCHEMA_DRIFT_ZERO_PRICE" or (
                            sku_payload.observation.selling_price_vnd <= 0
                        ):
                            any_zero_price = True
                        await record_dead_letter(
                            session,
                            source="async_crawl_runner",
                            platform=sku_payload.platform.value,
                            error_reason=str(exc),
                            raw_payload=json.dumps(sku_payload.model_dump(mode="json")),
                            error_code=err_code,
                            schema_version="1.0",
                            job_id=job.id,
                        )

                if not valid_pairs:
                    jobs_error += 1
                    await self._update_listing_status(
                        session,
                        job.listing_id,
                        polled_at=outcome_now,
                        error_code=last_contract_err_code,
                        consecutive_failures=(meta.consecutive_failures if meta else 0) + 1,
                    )
                    await self.queue.nack(
                        session,
                        job.id,
                        error_code=last_contract_err_code,
                        now_utc=outcome_now,
                    )
                    await self._emit_metric(
                        session,
                        platform=job.platform,
                        status=FetchStatus.PARSE_ERROR,
                        latency_ms=item.latency_ms,
                        now_utc=outcome_now,
                        zero_price=any_zero_price,
                        missing_title=any_missing_title,
                        missing_orig_price=any_missing_orig,
                        missing_thumb=any_missing_thumb,
                        missing_specs=any_missing_specs,
                    )
                    continue

                for sku_payload, contract in valid_pairs:
                    await self._persist_valid_sku(session, sku_payload, contract, canonical_id)
                    emitted_contracts.append(contract)
                    snapshots_archived += 1

                await self._update_listing_status(
                    session,
                    job.listing_id,
                    polled_at=outcome_now,
                    error_code=None,
                    consecutive_failures=0,
                )
                await self.queue.ack(session, job.id)
                jobs_ok += 1
                await self._emit_metric(
                    session,
                    platform=job.platform,
                    status=FetchStatus.OK,
                    latency_ms=item.latency_ms,
                    now_utc=outcome_now,
                    zero_price=any_zero_price,
                    missing_title=any_missing_title,
                    missing_orig_price=any_missing_orig,
                    missing_thumb=any_missing_thumb,
                    missing_specs=any_missing_specs,
                )

            finished_at = datetime.now(UTC) if now_utc is None else _ensure_utc(now_utc)
            duration_ms = max(0, round((time.monotonic() - t_mono_start) * 1000))
            session.add(
                CrawlRun(
                    worker_id=worker_id[:64],
                    started_at=started_at,
                    finished_at=finished_at,
                    jobs_claimed=len(claimed_jobs),
                    jobs_ok=jobs_ok,
                    jobs_waf=jobs_waf,
                    jobs_error=jobs_error,
                    snapshots_archived=snapshots_archived,
                    duration_ms=duration_ms,
                )
            )
            await session.commit()

        for contract in emitted_contracts:
            if self.bronze_archiver is not None:
                self.bronze_archiver.append(contract)
            if self.on_snapshot is not None:
                res = self.on_snapshot(contract)
                if inspect.isawaitable(res):
                    await res
        if self.bronze_archiver is not None:
            self.bronze_archiver.flush()

        return {
            "claimed": len(claimed_jobs),
            "ok": jobs_ok,
            "waf": jobs_waf,
            "errors": jobs_error,
            "snapshots": snapshots_archived,
        }
