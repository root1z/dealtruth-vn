"""PostgreSQL-backed lease queue for tiered crawl scheduling."""

import json
import random
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.db.repository import _ensure_utc, normalize_domain_host, record_dead_letter
from dealtruth.db.schema import CrawlJob


class CrawlJobSpec(BaseModel):
    """Input specification for enqueueing a crawl job."""

    job_type: str = Field(min_length=1, max_length=32)
    dedupe_key: str = Field(min_length=1, max_length=160)
    listing_id: int | None = None
    platform: str = Field(min_length=1, max_length=32)
    domain_host: str = Field(default="", max_length=128)
    target_url: str = Field(min_length=1, max_length=1024)
    crawl_tier: str = Field(default="warm", max_length=16)
    priority: int = Field(default=50, ge=0, le=32767)
    scheduled_at: datetime
    max_attempts: int = Field(default=3, ge=1, le=20)
    payload_json: dict[str, Any] = Field(default_factory=dict)


class ClaimedJob(BaseModel):
    """Leased job returned to a crawl worker."""

    id: int
    job_type: str
    listing_id: int | None = None
    platform: str
    domain_host: str
    target_url: str
    crawl_tier: str
    attempt_count: int
    max_attempts: int
    payload_json: dict[str, Any] = Field(default_factory=dict)


class JobQueueBackend(Protocol):
    """Abstract queue contract supporting PostgreSQL and future distributed brokers."""

    async def enqueue_batch(self, session: AsyncSession, jobs: Sequence[CrawlJobSpec]) -> int: ...

    async def claim_batch(
        self,
        session: AsyncSession,
        worker_id: str,
        batch_size: int,
        lease_sec: int,
        exclude_domains: set[str] | None = None,
        half_open_domains: set[str] | None = None,
        *,
        job_types: Sequence[str] | None = None,
        now_utc: datetime | None = None,
    ) -> list[ClaimedJob]: ...

    async def ack(self, session: AsyncSession, job_id: int) -> None: ...

    async def nack(
        self,
        session: AsyncSession,
        job_id: int,
        error_code: str,
        retry_after_sec: int | None = None,
        *,
        now_utc: datetime | None = None,
    ) -> str: ...

    async def reap_expired_leases(
        self,
        session: AsyncSession,
        now_utc: datetime | None = None,
    ) -> dict[str, int]: ...


def _backoff_seconds(attempt_count: int) -> float:
    base = min(60 * (2**attempt_count), 1800)
    return float(base) + random.uniform(0.0, 15.0)


class PostgresCrawlQueue:
    """Lease-based job queue backed by PostgreSQL SKIP LOCKED (with SQLite test parity)."""

    async def enqueue_batch(self, session: AsyncSession, jobs: Sequence[CrawlJobSpec]) -> int:
        if not jobs:
            return 0

        now = datetime.now(UTC)
        deduped_rows: dict[str, dict[str, Any]] = {}
        for spec in jobs:
            key = spec.dedupe_key.strip()[:160]
            if not key or key in deduped_rows:
                continue
            host = normalize_domain_host(spec.domain_host or spec.target_url)
            deduped_rows[key] = {
                "job_type": spec.job_type[:32],
                "dedupe_key": key,
                "listing_id": spec.listing_id,
                "platform": str(spec.platform)[:32],
                "domain_host": host,
                "target_url": spec.target_url[:1024],
                "crawl_tier": spec.crawl_tier[:16],
                "priority": int(spec.priority),
                "status": "queued",
                "scheduled_at": _ensure_utc(spec.scheduled_at),
                "attempt_count": 0,
                "max_attempts": int(spec.max_attempts),
                "payload_json": spec.payload_json or {},
                "created_at": now,
                "updated_at": now,
            }

        if not deduped_rows:
            return 0

        is_pg = bool(session.bind and session.bind.dialect.name == "postgresql")
        if is_pg:
            inserted_total = 0
            rows = list(deduped_rows.values())
            for offset in range(0, len(rows), 500):
                chunk = rows[offset : offset + 500]
                stmt = (
                    pg_insert(CrawlJob)
                    .values(chunk)
                    .on_conflict_do_nothing(
                        index_elements=[CrawlJob.dedupe_key],
                        index_where=text("status IN ('queued', 'leased')"),
                    )
                    .returning(CrawlJob.id)
                )
                inserted_ids = (await session.execute(stmt)).scalars().all()
                inserted_total += len(inserted_ids)
            await session.flush()
            return inserted_total

        keys = list(deduped_rows.keys())
        active_keys: set[str] = set()
        for offset in range(0, len(keys), 500):
            chunk_keys = keys[offset : offset + 500]
            existing = (
                await session.scalars(
                    select(CrawlJob.dedupe_key).where(
                        CrawlJob.dedupe_key.in_(chunk_keys),
                        CrawlJob.status.in_(("queued", "leased")),
                    )
                )
            ).all()
            active_keys.update(existing)

        to_insert = [CrawlJob(**row) for k, row in deduped_rows.items() if k not in active_keys]
        if not to_insert:
            return 0
        session.add_all(to_insert)
        await session.flush()
        return len(to_insert)

    async def claim_batch(
        self,
        session: AsyncSession,
        worker_id: str,
        batch_size: int,
        lease_sec: int,
        exclude_domains: set[str] | None = None,
        half_open_domains: set[str] | None = None,
        *,
        job_types: Sequence[str] | None = None,
        now_utc: datetime | None = None,
    ) -> list[ClaimedJob]:
        if batch_size <= 0:
            return []

        allowed_types = (
            [str(jt).strip() for jt in job_types if str(jt).strip()]
            if job_types is not None
            else None
        )
        if allowed_types is not None and not allowed_types:
            return []

        now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        leased_until = now + timedelta(seconds=max(1, int(lease_sec)))
        excl = {normalize_domain_host(d) for d in (exclude_domains or set()) if normalize_domain_host(d)}
        half_open = {
            normalize_domain_host(d) for d in (half_open_domains or set()) if normalize_domain_host(d)
        } - excl

        is_pg = bool(session.bind and session.bind.dialect.name == "postgresql")
        cols = (
            CrawlJob.id,
            CrawlJob.job_type,
            CrawlJob.listing_id,
            CrawlJob.platform,
            CrawlJob.domain_host,
            CrawlJob.target_url,
            CrawlJob.crawl_tier,
            CrawlJob.attempt_count,
            CrawlJob.max_attempts,
            CrawlJob.payload_json,
            CrawlJob.priority,
            CrawlJob.scheduled_at,
        )

        half_open_rows = []
        # Half-open domains get priority for 1 probe job each before normal backlog claims remaining capacity
        for dom in sorted(half_open):
            if len(half_open_rows) >= batch_size:
                break
            ho_stmt = select(*cols).where(
                CrawlJob.status == "queued",
                CrawlJob.scheduled_at <= now,
                CrawlJob.domain_host == dom,
            )
            if allowed_types is not None:
                ho_stmt = ho_stmt.where(CrawlJob.job_type.in_(allowed_types))
            ho_stmt = ho_stmt.order_by(
                CrawlJob.priority.asc(), CrawlJob.scheduled_at.asc(), CrawlJob.id.asc()
            ).limit(1)
            if is_pg:
                ho_stmt = ho_stmt.with_for_update(skip_locked=True)
            row = (await session.execute(ho_stmt)).first()
            if row is not None and _ensure_utc(row.scheduled_at) <= now:
                half_open_rows.append(row)

        normal_rows = []
        remaining = batch_size - len(half_open_rows)
        if remaining > 0:
            skip_for_normal = excl | half_open
            normal_stmt = select(*cols).where(
                CrawlJob.status == "queued",
                CrawlJob.scheduled_at <= now,
            )
            if allowed_types is not None:
                normal_stmt = normal_stmt.where(CrawlJob.job_type.in_(allowed_types))
            if skip_for_normal:
                normal_stmt = normal_stmt.where(CrawlJob.domain_host.notin_(sorted(skip_for_normal)))
            normal_stmt = normal_stmt.order_by(
                CrawlJob.priority.asc(), CrawlJob.scheduled_at.asc(), CrawlJob.id.asc()
            ).limit(remaining)
            if is_pg:
                normal_stmt = normal_stmt.with_for_update(skip_locked=True)
            normal_rows = [
                r
                for r in (await session.execute(normal_stmt)).all()
                if _ensure_utc(r.scheduled_at) <= now
            ]

        due_rows = [*half_open_rows, *normal_rows]
        if not due_rows:
            return []

        due_rows.sort(key=lambda r: (r.priority, _ensure_utc(r.scheduled_at), r.id))
        selected = due_rows
        selected_ids = [r.id for r in selected]

        claimed_id_rows = (
            await session.execute(
                update(CrawlJob)
                .where(CrawlJob.id.in_(selected_ids), CrawlJob.status == "queued")
                .values(
                    status="leased",
                    leased_until=leased_until,
                    leased_by=worker_id[:64],
                    updated_at=now,
                )
                .returning(CrawlJob.id)
            )
        ).scalars().all()
        claimed_id_set = set(claimed_id_rows)
        await session.flush()

        return [
            ClaimedJob(
                id=r.id,
                job_type=r.job_type,
                listing_id=r.listing_id,
                platform=r.platform,
                domain_host=r.domain_host,
                target_url=r.target_url,
                crawl_tier=r.crawl_tier,
                attempt_count=int(r.attempt_count),
                max_attempts=int(r.max_attempts),
                payload_json=dict(r.payload_json or {}),
            )
            for r in selected
            if r.id in claimed_id_set
        ]

    async def ack(self, session: AsyncSession, job_id: int) -> None:
        now = datetime.now(UTC)
        await session.execute(
            update(CrawlJob)
            .where(CrawlJob.id == job_id, CrawlJob.status == "leased")
            .values(
                status="done",
                leased_until=None,
                leased_by=None,
                updated_at=now,
            )
        )
        await session.flush()

    async def _fail_or_requeue_job(
        self,
        session: AsyncSession,
        *,
        job_id: int,
        attempt_count: int,
        max_attempts: int,
        platform: str,
        target_url: str,
        dedupe_key: str,
        error_code: str,
        source: str,
        error_reason: str,
        now: datetime,
        retry_after_sec: int | None = None,
    ) -> str:
        next_attempt = int(attempt_count) + 1
        clean_err = (error_code or "UNKNOWN")[:64]
        if next_attempt >= int(max_attempts):
            updated_id = await session.scalar(
                update(CrawlJob)
                .where(CrawlJob.id == job_id, CrawlJob.status == "leased")
                .values(
                    status="dead_letter",
                    attempt_count=next_attempt,
                    leased_until=None,
                    leased_by=None,
                    last_error_code=clean_err,
                    updated_at=now,
                )
                .returning(CrawlJob.id)
            )
            if updated_id is None:
                return "stale"
            await record_dead_letter(
                session,
                source=source,
                platform=platform,
                error_reason=error_reason,
                raw_payload=json.dumps(
                    {
                        "job_id": job_id,
                        "dedupe_key": dedupe_key,
                        "target_url": target_url,
                    }
                ),
                error_code=clean_err,
                job_id=job_id,
            )
            return "dead_letter"

        delay = (
            float(max(1, int(retry_after_sec)))
            if retry_after_sec is not None
            else _backoff_seconds(next_attempt)
        )
        updated_id = await session.scalar(
            update(CrawlJob)
            .where(CrawlJob.id == job_id, CrawlJob.status == "leased")
            .values(
                status="queued",
                attempt_count=next_attempt,
                scheduled_at=now + timedelta(seconds=delay),
                leased_until=None,
                leased_by=None,
                last_error_code=clean_err,
                updated_at=now,
            )
            .returning(CrawlJob.id)
        )
        if updated_id is None:
            return "stale"
        return "queued"

    async def nack(
        self,
        session: AsyncSession,
        job_id: int,
        error_code: str,
        retry_after_sec: int | None = None,
        *,
        now_utc: datetime | None = None,
    ) -> str:
        now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        is_pg = bool(session.bind and session.bind.dialect.name == "postgresql")
        stmt = select(
            CrawlJob.id,
            CrawlJob.status,
            CrawlJob.attempt_count,
            CrawlJob.max_attempts,
            CrawlJob.platform,
            CrawlJob.target_url,
            CrawlJob.dedupe_key,
        ).where(CrawlJob.id == job_id)
        if is_pg:
            stmt = stmt.with_for_update()
        row = (await session.execute(stmt)).first()
        if row is None:
            return "missing"
        if row.status != "leased":
            return "stale"

        next_attempt = int(row.attempt_count) + 1
        clean_err = (error_code or "UNKNOWN")[:64]
        outcome = await self._fail_or_requeue_job(
            session,
            job_id=job_id,
            attempt_count=row.attempt_count,
            max_attempts=row.max_attempts,
            platform=row.platform,
            target_url=row.target_url,
            dedupe_key=row.dedupe_key,
            error_code=clean_err,
            source="crawl_queue",
            error_reason=(
                f"Job {job_id} exhausted max_attempts ({next_attempt}/{row.max_attempts}): {clean_err}"
            ),
            now=now,
            retry_after_sec=retry_after_sec,
        )
        if outcome != "stale":
            await session.flush()
        return outcome

    async def reap_expired_leases(
        self,
        session: AsyncSession,
        now_utc: datetime | None = None,
    ) -> dict[str, int]:
        now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        is_pg = bool(session.bind and session.bind.dialect.name == "postgresql")
        stmt = select(
            CrawlJob.id,
            CrawlJob.attempt_count,
            CrawlJob.max_attempts,
            CrawlJob.platform,
            CrawlJob.target_url,
            CrawlJob.dedupe_key,
            CrawlJob.leased_until,
            CrawlJob.last_error_code,
        ).where(
            CrawlJob.status == "leased",
            CrawlJob.leased_until.is_not(None),
            CrawlJob.leased_until < now,
        )
        if is_pg:
            stmt = stmt.with_for_update(skip_locked=True)

        rows = (await session.execute(stmt)).all()
        requeued = 0
        dead_lettered = 0
        for row in rows:
            if row.leased_until is None or _ensure_utc(row.leased_until) >= now:
                continue
            err_code = (row.last_error_code or "LEASE_EXPIRED")[:64]
            outcome = await self._fail_or_requeue_job(
                session,
                job_id=row.id,
                attempt_count=row.attempt_count,
                max_attempts=row.max_attempts,
                platform=row.platform,
                target_url=row.target_url,
                dedupe_key=row.dedupe_key,
                error_code=err_code,
                source="crawl_queue_reaper",
                error_reason=f"Lease expired for job {row.id} at max_attempts={row.max_attempts}",
                now=now,
            )
            if outcome == "dead_letter":
                dead_lettered += 1
            elif outcome == "queued":
                requeued += 1

        await session.flush()
        return {"requeued": requeued, "dead_lettered": dead_lettered}
