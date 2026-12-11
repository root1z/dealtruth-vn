"""Persistent 3-state per-domain circuit breaker (CLOSED -> OPEN -> HALF_OPEN)."""

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.base import FetchStatus
from dealtruth.db.repository import _ensure_utc, normalize_domain_host
from dealtruth.db.schema import DomainCircuitState

_COOLDOWN_MINUTES: tuple[int, ...] = (15, 30, 60, 240)
_CONSECUTIVE_WAF_THRESHOLD = 3
_WINDOW_MIN_SAMPLES = 5
_WINDOW_WAF_RATIO = 0.30
_WINDOW_RESET_SAMPLES = 50


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


def _cooldown_for_trip(trip_count: int) -> timedelta:
    idx = min(max(0, trip_count - 1), len(_COOLDOWN_MINUTES) - 1)
    return timedelta(minutes=_COOLDOWN_MINUTES[idx])


class DomainCircuitBreaker:
    """Database-backed 3-state circuit breaker isolating WAF-stormed domains."""

    async def get_domain_gate(
        self,
        session: AsyncSession,
        *,
        now_utc: datetime | None = None,
        probe_lease_sec: int = 120,
    ) -> tuple[set[str], set[str]]:
        """Return (blocked_domains, half_open_probe_domains), atomically claiming single probes."""
        now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        lease_delta = timedelta(seconds=max(1, int(probe_lease_sec)))
        expired_probe_cutoff = now - lease_delta

        # Claim expired OPEN -> HALF_OPEN atomically before reading so concurrent workers never double-probe
        won_open = set(
            (
                await session.execute(
                    update(DomainCircuitState)
                    .where(
                        DomainCircuitState.state == CircuitState.OPEN.value,
                        or_(
                            DomainCircuitState.cooldown_until.is_(None),
                            DomainCircuitState.cooldown_until <= now,
                        ),
                    )
                    .values(
                        state=CircuitState.HALF_OPEN.value,
                        last_probe_at=now,
                        updated_at=now,
                    )
                    .returning(DomainCircuitState.domain_host)
                )
            )
            .scalars()
            .all()
        )

        # Claim unleased or lease-expired HALF_OPEN domains atomically (e.g., after reset_to_half_open)
        half_stmt = update(DomainCircuitState).where(
            DomainCircuitState.state == CircuitState.HALF_OPEN.value,
            or_(
                DomainCircuitState.last_probe_at.is_(None),
                DomainCircuitState.last_probe_at <= expired_probe_cutoff,
            ),
        )
        if won_open:
            half_stmt = half_stmt.where(DomainCircuitState.domain_host.notin_(sorted(won_open)))
        won_half = set(
            (
                await session.execute(
                    half_stmt.values(
                        last_probe_at=now,
                        updated_at=now,
                    ).returning(DomainCircuitState.domain_host)
                )
            )
            .scalars()
            .all()
        )

        won_hosts = won_open | won_half
        for raw_host in won_hosts:
            cached = session.identity_map.get((DomainCircuitState, (raw_host,), None))
            if cached is not None:
                session.expire(cached)
        if won_hosts:
            await session.flush()

        rows = (
            await session.execute(
                select(DomainCircuitState.domain_host).where(
                    DomainCircuitState.state != CircuitState.CLOSED.value
                )
            )
        ).scalars().all()

        blocked: set[str] = set()
        half_open: set[str] = set()
        for raw_host in rows:
            host = normalize_domain_host(raw_host)
            if not host:
                continue
            if raw_host in won_hosts:
                half_open.add(host)
            else:
                blocked.add(host)

        return blocked, half_open

    async def mark_probe_started(
        self,
        session: AsyncSession,
        domain_host: str,
        *,
        now_utc: datetime | None = None,
    ) -> None:
        """Stamp last_probe_at so concurrent workers see the half-open domain as blocked during probing."""
        host = normalize_domain_host(domain_host)
        if not host:
            return
        now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        await session.execute(
            update(DomainCircuitState)
            .where(DomainCircuitState.domain_host == host)
            .values(
                state=CircuitState.HALF_OPEN.value,
                last_probe_at=now,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        await session.flush()

    async def _ensure_domain_row(
        self,
        session: AsyncSession,
        host: str,
        platform: str,
        now: datetime,
    ) -> None:
        payload = {
            "domain_host": host,
            "platform": str(platform)[:32],
            "state": CircuitState.CLOSED.value,
            "consecutive_waf": 0,
            "window_requests": 0,
            "window_waf": 0,
            "trip_count": 0,
            "opened_at": None,
            "cooldown_until": None,
            "last_probe_at": None,
            "updated_at": now,
        }
        dialect = session.bind.dialect.name if session.bind else ""
        if dialect == "postgresql":
            await session.execute(
                pg_insert(DomainCircuitState)
                .values(**payload)
                .on_conflict_do_nothing(index_elements=[DomainCircuitState.domain_host])
            )
        elif dialect == "sqlite":
            await session.execute(
                sqlite_insert(DomainCircuitState)
                .values(**payload)
                .on_conflict_do_nothing(index_elements=[DomainCircuitState.domain_host])
            )
        else:
            exists = await session.scalar(
                select(DomainCircuitState.domain_host).where(DomainCircuitState.domain_host == host)
            )
            if exists is None:
                session.add(DomainCircuitState(**payload))
                await session.flush()

    async def record_outcome(
        self,
        session: AsyncSession,
        domain_host: str,
        platform: str,
        status: FetchStatus,
        *,
        now_utc: datetime | None = None,
    ) -> CircuitState:
        """Record a fetch outcome and transition CLOSED / OPEN / HALF_OPEN deterministically."""
        host = normalize_domain_host(domain_host)
        if not host:
            return CircuitState.CLOSED
        now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)

        await self._ensure_domain_row(session, host, platform, now)

        stmt = select(
            DomainCircuitState.domain_host,
            DomainCircuitState.state,
            DomainCircuitState.consecutive_waf,
            DomainCircuitState.window_requests,
            DomainCircuitState.window_waf,
            DomainCircuitState.trip_count,
            DomainCircuitState.opened_at,
            DomainCircuitState.cooldown_until,
            DomainCircuitState.last_probe_at,
            DomainCircuitState.updated_at,
        ).where(DomainCircuitState.domain_host == host)
        if session.bind and session.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        row = (await session.execute(stmt)).one()

        cur_state = CircuitState(row.state)
        cooldown_until = _ensure_utc(row.cooldown_until) if row.cooldown_until is not None else None
        if cur_state == CircuitState.OPEN and (cooldown_until is None or cooldown_until <= now):
            cur_state = CircuitState.HALF_OPEN

        next_state = cur_state
        next_consec = int(row.consecutive_waf)
        next_win_req = int(row.window_requests)
        next_win_waf = int(row.window_waf)
        next_trip = int(row.trip_count)
        next_opened = _ensure_utc(row.opened_at) if row.opened_at is not None else None
        next_cooldown = cooldown_until
        next_probe_at = _ensure_utc(row.last_probe_at) if row.last_probe_at is not None else None

        if cur_state == CircuitState.HALF_OPEN:
            if status == FetchStatus.OK:
                next_state = CircuitState.CLOSED
                next_consec = 0
                next_win_req = 1
                next_win_waf = 0
                next_trip = 0
                next_opened = None
                next_cooldown = None
                next_probe_at = None
            elif status == FetchStatus.WAF_BLOCKED:
                next_state = CircuitState.OPEN
                next_consec += 1
                next_win_req += 1
                next_win_waf += 1
                next_trip += 1
                next_opened = now
                next_cooldown = now + _cooldown_for_trip(next_trip)
                next_probe_at = None
            else:
                next_probe_at = None
        elif cur_state == CircuitState.OPEN:
            if status == FetchStatus.WAF_BLOCKED:
                next_consec += 1
                next_win_req += 1
                next_win_waf += 1
            else:
                next_win_req += 1
        else:
            next_win_req += 1
            if status == FetchStatus.WAF_BLOCKED:
                next_consec += 1
                next_win_waf += 1
                ratio_tripped = (
                    next_win_req >= _WINDOW_MIN_SAMPLES
                    and (next_win_waf / next_win_req) >= _WINDOW_WAF_RATIO
                )
                if next_consec >= _CONSECUTIVE_WAF_THRESHOLD or ratio_tripped:
                    next_state = CircuitState.OPEN
                    next_trip = max(1, next_trip + 1)
                    next_opened = now
                    next_cooldown = now + _cooldown_for_trip(next_trip)
                    next_probe_at = None
            else:
                next_consec = 0
                if next_win_req >= _WINDOW_RESET_SAMPLES:
                    next_win_req = 0
                    next_win_waf = 0

        await session.execute(
            update(DomainCircuitState)
            .where(DomainCircuitState.domain_host == host)
            .values(
                platform=str(platform)[:32],
                state=next_state.value,
                consecutive_waf=next_consec,
                window_requests=next_win_req,
                window_waf=next_win_waf,
                trip_count=next_trip,
                opened_at=next_opened,
                cooldown_until=next_cooldown,
                last_probe_at=next_probe_at,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        await session.flush()
        return next_state

    async def reset_to_half_open(self, session: AsyncSession, domain_host: str) -> bool:
        """Manually move a tracked domain circuit to half_open so the next batch probes it."""
        host = normalize_domain_host(domain_host)
        if not host:
            return False
        existing = await session.scalar(
            select(DomainCircuitState.domain_host).where(DomainCircuitState.domain_host == host)
        )
        if existing is None:
            return False
        now = datetime.now(UTC)
        await session.execute(
            update(DomainCircuitState)
            .where(DomainCircuitState.domain_host == host)
            .values(
                state=CircuitState.HALF_OPEN.value,
                consecutive_waf=0,
                cooldown_until=None,
                last_probe_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        await session.flush()
        return True
