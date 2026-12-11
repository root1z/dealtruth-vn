"""Platform operational API routes for health, HITL entity review, and circuit control."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.api.routes import get_db_session, require_ingest_token
from dealtruth.db.repository import _ensure_utc, normalize_domain_host
from dealtruth.db.schema import (
    CanonicalProduct,
    CrawlJob,
    DomainCircuitState,
    EntityMatchCandidate,
    ParserHealthMetric,
    TrackedListing,
)
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.entity_resolution import apply_match_decision

platform_router = APIRouter(
    prefix="/api/v1/platform",
    tags=["platform-ops"],
    dependencies=[Depends(require_ingest_token)],
)


class EntityMatchDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewed_by: str = Field(default="ops", min_length=1, max_length=64)


def _iso_or_none(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return _ensure_utc(dt).isoformat()


@platform_router.get("/health")
async def get_platform_health(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Return queue backlog counts, domain circuit states, 24h parser health, and drift alerts."""
    now_utc = datetime.now(UTC)
    cutoff_24h = now_utc - timedelta(hours=24)

    job_rows = (
        await session.execute(
            select(CrawlJob.status, func.count(CrawlJob.id)).group_by(CrawlJob.status)
        )
    ).all()
    queue_counts: dict[str, int] = {str(row[0]): int(row[1]) for row in job_rows}

    circuit_rows = (
        await session.execute(
            select(
                DomainCircuitState.domain_host,
                DomainCircuitState.platform,
                DomainCircuitState.state,
                DomainCircuitState.consecutive_waf,
                DomainCircuitState.window_requests,
                DomainCircuitState.window_waf,
                DomainCircuitState.trip_count,
                DomainCircuitState.opened_at,
                DomainCircuitState.cooldown_until,
                DomainCircuitState.last_probe_at,
                DomainCircuitState.updated_at,
            ).order_by(DomainCircuitState.domain_host.asc())
        )
    ).all()
    circuits = [
        {
            "domain_host": row.domain_host,
            "platform": row.platform,
            "state": row.state,
            "consecutive_waf": int(row.consecutive_waf),
            "window_requests": int(row.window_requests),
            "window_waf": int(row.window_waf),
            "trip_count": int(row.trip_count),
            "opened_at": _iso_or_none(row.opened_at),
            "cooldown_until": _iso_or_none(row.cooldown_until),
            "last_probe_at": _iso_or_none(row.last_probe_at),
            "updated_at": _iso_or_none(row.updated_at),
        }
        for row in circuit_rows
    ]

    metric_rows = (
        await session.execute(
            select(
                ParserHealthMetric.platform,
                func.coalesce(func.sum(ParserHealthMetric.requests_total), 0).label("requests_total"),
                func.coalesce(func.sum(ParserHealthMetric.ok_count), 0).label("ok_count"),
                func.coalesce(func.sum(ParserHealthMetric.waf_count), 0).label("waf_count"),
                func.coalesce(func.sum(ParserHealthMetric.http_error_count), 0).label("http_error_count"),
                func.coalesce(func.sum(ParserHealthMetric.parse_error_count), 0).label("parse_error_count"),
                func.coalesce(func.sum(ParserHealthMetric.zero_price_count), 0).label("zero_price_count"),
                func.coalesce(func.sum(ParserHealthMetric.latency_sum_ms), 0).label("latency_sum_ms"),
                func.coalesce(func.max(ParserHealthMetric.latency_max_ms), 0).label("latency_max_ms"),
            )
            .where(ParserHealthMetric.window_start >= cutoff_24h)
            .group_by(ParserHealthMetric.platform)
            .order_by(ParserHealthMetric.platform.asc())
        )
    ).all()

    parser_health_24h: list[dict[str, Any]] = []
    drift_alerts: list[dict[str, Any]] = []

    for c in circuits:
        if c["state"] == "open":
            drift_alerts.append(
                {
                    "alert_kind": "CIRCUIT_OPEN",
                    "platform": c["platform"],
                    "severity": "warning",
                    "metric_value": float(c["consecutive_waf"]),
                    "threshold": 3.0,
                    "sample_size": int(c["window_requests"]),
                    "message": f"Circuit open for {c['domain_host']} (trip_count={c['trip_count']})",
                }
            )

    for row in metric_rows:
        total = int(row.requests_total or 0)
        parse_err = int(row.parse_error_count or 0)
        zero_price = int(row.zero_price_count or 0)
        lat_sum = int(row.latency_sum_ms or 0)
        parse_error_rate = round(parse_err / total, 4) if total > 0 else 0.0
        zero_price_rate = round(zero_price / total, 4) if total > 0 else 0.0
        avg_latency_ms = round(lat_sum / total, 2) if total > 0 else 0.0

        parser_health_24h.append(
            {
                "platform": row.platform,
                "requests_total": total,
                "ok_count": int(row.ok_count or 0),
                "waf_count": int(row.waf_count or 0),
                "http_error_count": int(row.http_error_count or 0),
                "parse_error_count": parse_err,
                "zero_price_count": zero_price,
                "parse_error_rate": parse_error_rate,
                "zero_price_rate": zero_price_rate,
                "avg_latency_ms": avg_latency_ms,
                "latency_max_ms": int(row.latency_max_ms or 0),
            }
        )
        if total >= 10 and (parse_error_rate >= 0.15 or zero_price_rate >= 0.10):
            metric_val = max(parse_error_rate, zero_price_rate)
            threshold = 0.10 if zero_price_rate >= 0.10 else 0.15
            drift_alerts.append(
                {
                    "alert_kind": "PARSER_DRIFT_CRITICAL",
                    "platform": row.platform,
                    "severity": "critical",
                    "metric_value": metric_val,
                    "threshold": threshold,
                    "sample_size": total,
                    "message": (
                        f"Parser drift on {row.platform}: "
                        f"parse_error_rate={parse_error_rate:.2%}, zero_price_rate={zero_price_rate:.2%}"
                    ),
                }
            )

    overall_status = "degraded" if drift_alerts else "ok"
    return {
        "status": overall_status,
        "timestamp": now_utc.isoformat(),
        "queue": queue_counts,
        "circuits": circuits,
        "parser_health_24h": parser_health_24h,
        "drift_alerts": drift_alerts,
    }


@platform_router.get("/entity-matches")
async def list_entity_matches(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    match_status: Annotated[
        Literal["pending_review", "auto_approved", "approved", "rejected", "all"],
        Query(alias="status"),
    ] = "pending_review",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """List entity match candidates ordered by descending match_score for HITL review."""
    stmt = (
        select(
            EntityMatchCandidate.id,
            EntityMatchCandidate.listing_id,
            EntityMatchCandidate.candidate_canonical_id,
            EntityMatchCandidate.match_score,
            EntityMatchCandidate.veto_reason,
            EntityMatchCandidate.feature_breakdown_json,
            EntityMatchCandidate.status,
            EntityMatchCandidate.reviewed_by,
            EntityMatchCandidate.reviewed_at,
            EntityMatchCandidate.created_at,
            TrackedListing.platform,
            TrackedListing.title.label("listing_title"),
            TrackedListing.url.label("listing_url"),
            CanonicalProduct.slug.label("canonical_slug"),
            CanonicalProduct.name.label("canonical_name"),
            CanonicalProduct.brand.label("canonical_brand"),
            CanonicalProduct.model_code.label("canonical_model_code"),
            CanonicalProduct.variant_key.label("canonical_variant_key"),
        )
        .join(TrackedListing, TrackedListing.id == EntityMatchCandidate.listing_id)
        .join(CanonicalProduct, CanonicalProduct.id == EntityMatchCandidate.candidate_canonical_id)
    )
    if match_status != "all":
        stmt = stmt.where(EntityMatchCandidate.status == match_status)

    rows = (
        await session.execute(
            stmt.order_by(EntityMatchCandidate.match_score.desc(), EntityMatchCandidate.id.asc()).limit(limit)
        )
    ).all()

    return [
        {
            "id": int(row.id),
            "listing_id": int(row.listing_id),
            "candidate_canonical_id": int(row.candidate_canonical_id),
            "match_score": float(row.match_score),
            "veto_reason": row.veto_reason,
            "feature_breakdown": dict(row.feature_breakdown_json or {}),
            "status": row.status,
            "reviewed_by": row.reviewed_by,
            "reviewed_at": _iso_or_none(row.reviewed_at),
            "created_at": _iso_or_none(row.created_at),
            "platform": row.platform,
            "listing_title": row.listing_title,
            "listing_url": row.listing_url,
            "canonical_slug": row.canonical_slug,
            "canonical_name": row.canonical_name,
            "canonical_brand": row.canonical_brand,
            "canonical_model_code": row.canonical_model_code,
            "canonical_variant_key": row.canonical_variant_key,
        }
        for row in rows
    ]


@platform_router.post("/entity-matches/{candidate_id}/decision")
async def decide_entity_match(
    candidate_id: int,
    payload: EntityMatchDecisionRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Apply a sticky human approval or rejection for a candidate match."""
    try:
        result = await apply_match_decision(
            session,
            candidate_id=candidate_id,
            decision=payload.decision,
            reviewed_by=payload.reviewed_by,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    await session.commit()
    return result


@platform_router.post("/circuits/{domain_host}/reset")
async def reset_domain_circuit(
    domain_host: str,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Manually transition a domain circuit breaker from open to half_open."""
    breaker = DomainCircuitBreaker()
    ok = await breaker.reset_to_half_open(session, domain_host)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit state not found for domain '{domain_host}'",
        )
    await session.commit()
    return {
        "domain_host": normalize_domain_host(domain_host),
        "state": "half_open",
        "reset": True,
    }
