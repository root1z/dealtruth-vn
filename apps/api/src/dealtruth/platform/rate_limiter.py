"""Per-domain concurrency semaphore, token-bucket, and min-delay rate limiter."""

import asyncio
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass

from pydantic import BaseModel, Field

from dealtruth.db.repository import normalize_domain_host


class DomainPolicy(BaseModel):
    """Polite rate-limit policy for a single normalized e-commerce domain."""

    max_concurrency: int = Field(ge=1)
    requests_per_min: int = Field(ge=1)
    min_delay_sec: float = Field(ge=0.0)


DEFAULT_DOMAIN_POLICIES: dict[str, DomainPolicy] = {
    "tiki.vn": DomainPolicy(max_concurrency=3, requests_per_min=45, min_delay_sec=0.8),
    "cellphones.com.vn": DomainPolicy(max_concurrency=2, requests_per_min=20, min_delay_sec=2.0),
    "fptshop.com.vn": DomainPolicy(max_concurrency=2, requests_per_min=20, min_delay_sec=2.0),
    "thegioididong.com": DomainPolicy(max_concurrency=1, requests_per_min=12, min_delay_sec=3.5),
    "open-api.affiliate.shopee.vn": DomainPolicy(
        max_concurrency=2, requests_per_min=30, min_delay_sec=1.0
    ),
    "api.accesstrade.vn": DomainPolicy(max_concurrency=2, requests_per_min=30, min_delay_sec=1.0),
}

_FALLBACK_POLICY = DomainPolicy(max_concurrency=1, requests_per_min=12, min_delay_sec=2.5)


@dataclass
class _DomainState:
    semaphore: asyncio.Semaphore
    lock: asyncio.Lock
    tokens: float
    last_refill: float
    next_allowed_at: float


class AsyncDomainRateLimiter:
    """Async context-manager rate limiter combining per-domain semaphore, token bucket, and min delay."""

    def __init__(self, policies: Mapping[str, DomainPolicy] | None = None) -> None:
        merged: dict[str, DomainPolicy] = dict(DEFAULT_DOMAIN_POLICIES)
        if policies is not None:
            for raw_host, pol in policies.items():
                norm = normalize_domain_host(raw_host)
                if norm:
                    merged[norm] = pol
        self._policies = merged
        self._states: dict[str, _DomainState] = {}

    def get_policy(self, domain_host: str) -> DomainPolicy:
        host = normalize_domain_host(domain_host)
        return self._policies.get(host, _FALLBACK_POLICY)

    def _get_state(self, host: str) -> tuple[DomainPolicy, _DomainState]:
        policy = self._policies.get(host, _FALLBACK_POLICY)
        state = self._states.get(host)
        if state is None:
            now = time.monotonic()
            state = _DomainState(
                semaphore=asyncio.Semaphore(policy.max_concurrency),
                lock=asyncio.Lock(),
                tokens=float(max(1, policy.max_concurrency)),
                last_refill=now,
                next_allowed_at=now,
            )
            self._states[host] = state
        return policy, state

    @asynccontextmanager
    async def acquire(self, domain_host: str) -> AsyncIterator[None]:
        """Acquire a concurrency slot and respect per-domain min-delay and RPM budget."""
        host = normalize_domain_host(domain_host) or "_default"
        policy, state = self._get_state(host)
        rate_per_sec = policy.requests_per_min / 60.0
        capacity = float(max(1, policy.max_concurrency))

        async with state.semaphore:
            async with state.lock:
                now = time.monotonic()
                if now > state.last_refill:
                    state.tokens = min(
                        capacity,
                        state.tokens + (now - state.last_refill) * rate_per_sec,
                    )
                    ref_t = now
                else:
                    ref_t = state.last_refill

                earliest = max(ref_t, state.next_allowed_at)
                tokens_at_earliest = min(
                    capacity,
                    state.tokens + (earliest - ref_t) * rate_per_sec,
                )
                if tokens_at_earliest >= 1.0:
                    dispatch_at = earliest
                    state.tokens = tokens_at_earliest - 1.0
                else:
                    extra_wait = (1.0 - tokens_at_earliest) / rate_per_sec
                    dispatch_at = earliest + extra_wait
                    state.tokens = 0.0

                state.last_refill = dispatch_at
                state.next_allowed_at = dispatch_at + policy.min_delay_sec
                wait_sec = max(0.0, dispatch_at - now)

            if wait_sec > 0.0:
                await asyncio.sleep(wait_sec)
            yield
