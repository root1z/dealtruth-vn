"""Parser health telemetry recorder, drift & SLO evaluator, and Telegram Ops dispatcher."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.base import FetchStatus
from dealtruth.config import Settings
from dealtruth.db.repository import _ensure_utc
from dealtruth.db.schema import DomainCircuitState, ParserHealthMetric, TrackedListing
from dealtruth.notifier.telegram import send_telegram_message
from dealtruth.vn_sale_calendar import is_double_day

_PARSE_MIN_SAMPLES = 10
_PARSE_ERROR_RATE_CRITICAL = 0.15
_ZERO_PRICE_RATE_CRITICAL = 0.10
_HOT_BREACH_RATIO = 0.10
_DISK_HIGH_WATERMARK_RATIO = 0.80

_OPS_ALERT_COOLDOWN_CACHE: dict[tuple[str, str, str], datetime] = {}


class ParserDriftAlert(BaseModel):
    """Structured operational alert emitted by parser, circuit, freshness, or disk checks."""

    alert_kind: str
    platform: str
    severity: Literal["warning", "critical"]
    metric_value: float
    threshold: float
    sample_size: int
    message: str


def clear_ops_alert_cooldown_cache() -> None:
    """Clear the in-memory ops alert cooldown cache (primarily for isolated tests)."""
    _OPS_ALERT_COOLDOWN_CACHE.clear()


async def record_parse_metrics(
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
) -> None:
    """Accumulate per-platform hourly parser telemetry into parser_health_metrics."""
    now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    window_start = now.replace(minute=0, second=0, microsecond=0)
    plat = str(platform)[:32]
    ext_ver = str(extractor_version)[:32]
    lat_val = max(0, int(latency_ms))

    ok_inc = 1 if status == FetchStatus.OK else 0
    waf_inc = 1 if status == FetchStatus.WAF_BLOCKED else 0
    http_err_inc = 1 if status == FetchStatus.HTTP_ERROR else 0
    parse_err_inc = 1 if status == FetchStatus.PARSE_ERROR else 0
    zero_inc = 1 if zero_price else 0
    title_inc = 1 if missing_title else 0
    orig_inc = 1 if missing_orig_price else 0
    thumb_inc = 1 if missing_thumb else 0
    specs_inc = 1 if missing_specs else 0

    values = {
        "window_start": window_start,
        "platform": plat,
        "extractor_version": ext_ver,
        "requests_total": 1,
        "ok_count": ok_inc,
        "waf_count": waf_inc,
        "http_error_count": http_err_inc,
        "parse_error_count": parse_err_inc,
        "zero_price_count": zero_inc,
        "missing_title_count": title_inc,
        "missing_orig_price_count": orig_inc,
        "missing_thumb_count": thumb_inc,
        "missing_specs_count": specs_inc,
        "latency_sum_ms": lat_val,
        "latency_max_ms": lat_val,
        "updated_at": now,
    }

    dialect = session.bind.dialect.name if session.bind else ""
    if dialect in ("postgresql", "sqlite"):
        insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
        stmt = insert_fn(ParserHealthMetric).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["window_start", "platform", "extractor_version"],
            set_={
                "requests_total": ParserHealthMetric.requests_total + 1,
                "ok_count": ParserHealthMetric.ok_count + ok_inc,
                "waf_count": ParserHealthMetric.waf_count + waf_inc,
                "http_error_count": ParserHealthMetric.http_error_count + http_err_inc,
                "parse_error_count": ParserHealthMetric.parse_error_count + parse_err_inc,
                "zero_price_count": ParserHealthMetric.zero_price_count + zero_inc,
                "missing_title_count": ParserHealthMetric.missing_title_count + title_inc,
                "missing_orig_price_count": ParserHealthMetric.missing_orig_price_count + orig_inc,
                "missing_thumb_count": ParserHealthMetric.missing_thumb_count + thumb_inc,
                "missing_specs_count": ParserHealthMetric.missing_specs_count + specs_inc,
                "latency_sum_ms": ParserHealthMetric.latency_sum_ms + lat_val,
                "latency_max_ms": case(
                    (
                        stmt.excluded.latency_max_ms > ParserHealthMetric.latency_max_ms,
                        stmt.excluded.latency_max_ms,
                    ),
                    else_=ParserHealthMetric.latency_max_ms,
                ),
                "updated_at": now,
            },
        )
        await session.execute(stmt)
        await session.flush()
        return

    existing_id = await session.scalar(
        select(ParserHealthMetric.id).where(
            ParserHealthMetric.window_start == window_start,
            ParserHealthMetric.platform == plat,
            ParserHealthMetric.extractor_version == ext_ver,
        )
    )
    if existing_id is None:
        session.add(ParserHealthMetric(**values))
    else:
        row = await session.get(ParserHealthMetric, existing_id)
        if row is not None:
            row.requests_total += 1
            row.ok_count += ok_inc
            row.waf_count += waf_inc
            row.http_error_count += http_err_inc
            row.parse_error_count += parse_err_inc
            row.zero_price_count += zero_inc
            row.missing_title_count += title_inc
            row.missing_orig_price_count += orig_inc
            row.missing_thumb_count += thumb_inc
            row.missing_specs_count += specs_inc
            row.latency_sum_ms += lat_val
            row.latency_max_ms = max(row.latency_max_ms, lat_val)
            row.updated_at = now
    await session.flush()


async def evaluate_parser_drift(
    session: AsyncSession,
    now_utc: datetime | None = None,
    *,
    lake_root: Path | str | None = None,
) -> list[ParserDriftAlert]:
    """Evaluate open circuits, 24h parser error/zero-price drift, hot SLA freshness, and disk usage."""
    now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    cutoff_24h = now - timedelta(hours=24)
    alerts: list[ParserDriftAlert] = []

    # 1) Open domain circuit alerts
    open_circuits = (
        await session.execute(
            select(
                DomainCircuitState.domain_host,
                DomainCircuitState.platform,
                DomainCircuitState.consecutive_waf,
                DomainCircuitState.window_requests,
                DomainCircuitState.trip_count,
            )
            .where(DomainCircuitState.state == "open")
            .order_by(DomainCircuitState.domain_host.asc())
        )
    ).all()
    for row in open_circuits:
        alerts.append(
            ParserDriftAlert(
                alert_kind="CIRCUIT_OPEN",
                platform=row.platform,
                severity="warning",
                metric_value=float(row.consecutive_waf),
                threshold=3.0,
                sample_size=int(row.window_requests),
                message=f"Circuit open for {row.domain_host} (trip_count={int(row.trip_count)})",
            )
        )

    # 2) 24h parser drift (parse error rate >= 15% or zero-price rate >= 10% with >= 10 samples)
    metric_rows = (
        await session.execute(
            select(
                ParserHealthMetric.platform,
                func.coalesce(func.sum(ParserHealthMetric.requests_total), 0).label("requests_total"),
                func.coalesce(func.sum(ParserHealthMetric.parse_error_count), 0).label("parse_error_count"),
                func.coalesce(func.sum(ParserHealthMetric.zero_price_count), 0).label("zero_price_count"),
            )
            .where(ParserHealthMetric.window_start >= cutoff_24h)
            .group_by(ParserHealthMetric.platform)
            .order_by(ParserHealthMetric.platform.asc())
        )
    ).all()
    for row in metric_rows:
        total = int(row.requests_total or 0)
        if total < _PARSE_MIN_SAMPLES:
            continue
        parse_err_rate = round(int(row.parse_error_count or 0) / total, 4)
        zero_price_rate = round(int(row.zero_price_count or 0) / total, 4)
        zp_triggered = zero_price_rate >= _ZERO_PRICE_RATE_CRITICAL
        pe_triggered = parse_err_rate >= _PARSE_ERROR_RATE_CRITICAL
        if zp_triggered or pe_triggered:
            if zp_triggered and (
                not pe_triggered
                or (zero_price_rate / _ZERO_PRICE_RATE_CRITICAL)
                >= (parse_err_rate / _PARSE_ERROR_RATE_CRITICAL)
            ):
                metric_val = zero_price_rate
                threshold = _ZERO_PRICE_RATE_CRITICAL
            else:
                metric_val = parse_err_rate
                threshold = _PARSE_ERROR_RATE_CRITICAL
            alerts.append(
                ParserDriftAlert(
                    alert_kind="PARSER_DRIFT_CRITICAL",
                    platform=row.platform,
                    severity="critical",
                    metric_value=metric_val,
                    threshold=threshold,
                    sample_size=total,
                    message=(
                        f"Parser drift on {row.platform}: "
                        f"parse_error_rate={parse_err_rate:.2%}, zero_price_rate={zero_price_rate:.2%}"
                    ),
                )
            )

    # 3) Hot freshness SLA (>10% hot worker_24x7 listings stale >2x SLA)
    hot_sla_minutes = 30 if is_double_day(now) else 90
    breach_cutoff = now - timedelta(minutes=hot_sla_minutes * 2)
    hot_rows = (
        await session.execute(
            select(
                TrackedListing.platform,
                TrackedListing.last_polled_at,
                TrackedListing.created_at,
            ).where(
                TrackedListing.poll_mode == "worker_24x7",
                TrackedListing.crawl_tier == "hot",
            )
        )
    ).all()
    hot_counts: dict[str, list[int]] = {}
    for row in hot_rows:
        plat = str(row.platform)
        ref_ts = _ensure_utc(row.last_polled_at if row.last_polled_at is not None else row.created_at)
        counts = hot_counts.setdefault(plat, [0, 0])
        counts[0] += 1
        if ref_ts < breach_cutoff:
            counts[1] += 1

    for plat, (total_hot, stale_hot) in sorted(hot_counts.items()):
        if total_hot <= 0:
            continue
        breach_ratio = round(stale_hot / total_hot, 4)
        if breach_ratio > _HOT_BREACH_RATIO:
            alerts.append(
                ParserDriftAlert(
                    alert_kind="HOT_FRESHNESS_BREACH",
                    platform=plat,
                    severity="warning",
                    metric_value=breach_ratio,
                    threshold=_HOT_BREACH_RATIO,
                    sample_size=total_hot,
                    message=(
                        f"{stale_hot}/{total_hot} hot listings on {plat} exceeded 2x SLA "
                        f"(>{hot_sla_minutes * 2}m)"
                    ),
                )
            )

    # 4) Disk high watermark (>80% used on lake_root filesystem)
    if lake_root is not None:
        target = Path(lake_root)
        if target.exists():
            usage = shutil.disk_usage(target)
            if usage.total > 0:
                used_ratio = round(usage.used / usage.total, 4)
                if used_ratio > _DISK_HIGH_WATERMARK_RATIO:
                    alerts.append(
                        ParserDriftAlert(
                            alert_kind="DISK_HIGH_WATERMARK",
                            platform="system",
                            severity="critical",
                            metric_value=used_ratio,
                            threshold=_DISK_HIGH_WATERMARK_RATIO,
                            sample_size=1,
                            message=f"Lake disk usage at {used_ratio:.1%} (>80.0%) on {target}",
                        )
                    )

    return alerts


async def dispatch_ops_alerts(
    alerts: Sequence[ParserDriftAlert],
    settings: Settings,
    *,
    cooldown_minutes: int = 60,
    now_utc: datetime | None = None,
) -> int:
    """Send non-cooldown Ops alerts to telegram_ops_chat_id with per-(alert_kind, platform) cooldown."""
    bot_token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_ops_chat_id.strip()
    if not alerts or not bot_token or not chat_id:
        return 0

    now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    cooldown_delta = timedelta(minutes=max(0, int(cooldown_minutes)))
    sent_count = 0
    sent_keys: list[tuple[str, str, str]] = []

    for alert in alerts:
        cache_key = (chat_id, alert.alert_kind, alert.platform)
        last_sent = _OPS_ALERT_COOLDOWN_CACHE.get(cache_key)
        if last_sent is not None and timedelta(0) <= (now - last_sent) < cooldown_delta:
            continue
        text = (
            f"[{alert.severity.upper()}] {alert.alert_kind} | {alert.platform}\n"
            f"{alert.message}\n"
            f"metric={alert.metric_value:.4f} threshold={alert.threshold:.4f} samples={alert.sample_size}"
        )
        if await send_telegram_message(bot_token, chat_id, text):
            sent_count += 1
            sent_keys.append(cache_key)

    for key in sent_keys:
        _OPS_ALERT_COOLDOWN_CACHE[key] = now

    return sent_count
