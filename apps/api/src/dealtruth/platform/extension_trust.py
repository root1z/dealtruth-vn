"""Extension snapshot trust scoring, anti-tamper guard, and cross-client corroboration."""

from datetime import UTC, datetime, timedelta
from statistics import median

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.discovery import parse_product_url
from dealtruth.api.schemas import SnapshotIngestRequest
from dealtruth.db.repository import _ensure_utc
from dealtruth.db.schema import PriceInterval, TrackedListing, TrackedSku
from dealtruth.engine.models import SourceType

_MAX_CLOCK_SKEW_SEC = 600.0
_CORROBORATION_WINDOW_SEC = 86_400.0
_CORROBORATION_TOLERANCE = 0.02
_DROP_ANOMALY_RATIO = 0.40  # > 60% drop vs 30d median
_SPIKE_ANOMALY_RATIO = 4.00  # > 300% increase vs 30d median
_MAX_TRACKED_SKUS = 5_000
_MAX_ENTRIES_PER_SKU = 16

# Bounded in-memory index of recent client fingerprints per DB+SKU to detect cross-client corroboration
# without storing raw IPs or modifying Silver interval schema.
_RECENT_CLIENT_OBSERVATIONS: dict[tuple[str, str, str, str], list[tuple[datetime, int, str]]] = {}


class TrustEvaluation(BaseModel):
    """Result of anti-tamper and corroboration evaluation for an Extension snapshot."""

    accepted: bool
    source_confidence: float = Field(ge=0.0, le=1.0)
    suppress_instant_alert: bool
    quarantine_reason: str | None = None


def _db_identity(session: AsyncSession) -> str:
    bind = session.bind
    if bind is None:
        return "default"
    url = getattr(bind, "url", None)
    return str(url) if url is not None else str(id(bind))


def _record_client_observation(
    sku_key: tuple[str, str, str, str],
    obs_ts: datetime,
    selling_price_vnd: int,
    client_fingerprint_hash: str,
    ref_now: datetime,
) -> None:
    if not client_fingerprint_hash:
        return
    cutoff = ref_now - timedelta(hours=25)
    entries = [
        e for e in _RECENT_CLIENT_OBSERVATIONS.get(sku_key, []) if e[0] >= cutoff
    ]
    entries.append((obs_ts, int(selling_price_vnd), client_fingerprint_hash))
    if len(entries) > _MAX_ENTRIES_PER_SKU:
        entries = entries[-_MAX_ENTRIES_PER_SKU:]

    if sku_key not in _RECENT_CLIENT_OBSERVATIONS and len(_RECENT_CLIENT_OBSERVATIONS) >= _MAX_TRACKED_SKUS:
        oldest_key = next(iter(_RECENT_CLIENT_OBSERVATIONS))
        del _RECENT_CLIENT_OBSERVATIONS[oldest_key]
    _RECENT_CLIENT_OBSERVATIONS[sku_key] = entries


async def evaluate_extension_snapshot(
    session: AsyncSession,
    req: SnapshotIngestRequest,
    *,
    client_fingerprint_hash: str,
    now_utc: datetime | None = None,
    strict_clock_skew: bool = False,
) -> TrustEvaluation:
    """Validate URL-platform alignment, clock skew, 30d price anomaly, and 24h corroboration."""
    try:
        parsed = parse_product_url(req.url)
    except ValueError:
        return TrustEvaluation(
            accepted=False,
            source_confidence=0.0,
            suppress_instant_alert=True,
            quarantine_reason="DOMAIN_PLATFORM_MISMATCH",
        )

    if parsed.platform != req.platform:
        return TrustEvaluation(
            accepted=False,
            source_confidence=0.0,
            suppress_instant_alert=True,
            quarantine_reason="DOMAIN_PLATFORM_MISMATCH",
        )

    ref_now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    obs_ts = _ensure_utc(req.observed_at) if req.observed_at is not None else ref_now
    skew_sec = abs((obs_ts - ref_now).total_seconds())
    has_clock_skew = skew_sec > _MAX_CLOCK_SKEW_SEC

    if has_clock_skew and strict_clock_skew:
        return TrustEvaluation(
            accepted=False,
            source_confidence=0.0,
            suppress_instant_alert=True,
            quarantine_reason="TIMESTAMP_SKEW",
        )

    sku_id = await session.scalar(
        select(TrackedSku.id)
        .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
        .where(
            TrackedListing.platform == req.platform.value,
            TrackedListing.platform_item_id == req.platform_item_id,
            TrackedSku.platform_sku_id == req.platform_sku_id,
        )
        .limit(1)
    )

    intervals = []
    if sku_id is not None:
        cutoff_30d = obs_ts - timedelta(days=30)
        intervals = (
            await session.execute(
                select(
                    PriceInterval.selling_price_vnd,
                    PriceInterval.last_confirmed_at,
                    PriceInterval.source_type,
                    PriceInterval.source_confidence,
                    PriceInterval.stock_status,
                ).where(
                    PriceInterval.sku_id == sku_id,
                    PriceInterval.valid_to >= cutoff_30d,
                    PriceInterval.valid_from <= obs_ts,
                )
            )
        ).all()

    sku_mem_key = (
        _db_identity(session),
        req.platform.value,
        req.platform_item_id,
        req.platform_sku_id,
    )
    mem_entries = _RECENT_CLIENT_OBSERVATIONS.get(sku_mem_key, [])

    has_worker_corr = any(
        iv.source_type in (SourceType.WORKER_API.value, SourceType.WORKER_HTML.value)
        and iv.selling_price_vnd > 0
        and abs((obs_ts - _ensure_utc(iv.last_confirmed_at)).total_seconds()) <= _CORROBORATION_WINDOW_SEC
        and abs(req.selling_price_vnd - iv.selling_price_vnd)
        <= _CORROBORATION_TOLERANCE * iv.selling_price_vnd
        for iv in intervals
    )
    has_other_client_mem = bool(client_fingerprint_hash) and any(
        entry_fp
        and entry_fp != client_fingerprint_hash
        and entry_price > 0
        and abs((obs_ts - entry_ts).total_seconds()) <= _CORROBORATION_WINDOW_SEC
        and abs(req.selling_price_vnd - entry_price) <= _CORROBORATION_TOLERANCE * entry_price
        for entry_ts, entry_price, entry_fp in mem_entries
    )
    has_untracked_ext_corr = (not mem_entries) and any(
        iv.source_type == SourceType.EXTENSION_CAPTURE.value
        and float(iv.source_confidence) >= 0.85
        and iv.selling_price_vnd > 0
        and abs((obs_ts - _ensure_utc(iv.last_confirmed_at)).total_seconds()) <= _CORROBORATION_WINDOW_SEC
        and abs(req.selling_price_vnd - iv.selling_price_vnd)
        <= _CORROBORATION_TOLERANCE * iv.selling_price_vnd
        for iv in intervals
    )
    has_corroboration = has_worker_corr or has_other_client_mem or has_untracked_ext_corr

    clean_prices = [
        int(iv.selling_price_vnd)
        for iv in intervals
        if iv.selling_price_vnd > 0
        and iv.stock_status != "out_of_stock"
        and float(iv.source_confidence) >= 0.40
    ]
    if clean_prices and not has_corroboration:
        med_30d = float(median(clean_prices))
        if med_30d > 0 and (
            req.selling_price_vnd < med_30d * _DROP_ANOMALY_RATIO
            or req.selling_price_vnd > med_30d * _SPIKE_ANOMALY_RATIO
        ):
            _record_client_observation(
                sku_mem_key, obs_ts, req.selling_price_vnd, client_fingerprint_hash, ref_now
            )
            return TrustEvaluation(
                accepted=True,
                source_confidence=0.30,
                suppress_instant_alert=True,
                quarantine_reason="PRICE_ANOMALY_QUARANTINE",
            )

    if has_clock_skew:
        return TrustEvaluation(
            accepted=True,
            source_confidence=0.50,
            suppress_instant_alert=True,
            quarantine_reason=None,
        )

    _record_client_observation(
        sku_mem_key, obs_ts, req.selling_price_vnd, client_fingerprint_hash, ref_now
    )
    if has_corroboration:
        return TrustEvaluation(
            accepted=True,
            source_confidence=0.95,
            suppress_instant_alert=False,
            quarantine_reason=None,
        )

    return TrustEvaluation(
        accepted=True,
        source_confidence=0.85,
        suppress_instant_alert=False,
        quarantine_reason=None,
    )
