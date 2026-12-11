"""Cold-start historical backfill importer (JSON/CSV & public price-log step-series)."""

import csv
import io
import re
from datetime import UTC, datetime, timedelta

from dealtruth.engine.models import PriceObservation, SourceType

BACKFILL_SOURCE_CONFIDENCE = 0.65


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _parse_timestamp(raw_ts: str | int | float) -> datetime | None:
    if isinstance(raw_ts, bool):
        return None
    if isinstance(raw_ts, (int, float)):
        val = float(raw_ts)
        if val > 1e12:
            val /= 1000.0
        try:
            return datetime.fromtimestamp(val, tz=UTC)
        except (ValueError, OverflowError, OSError):
            return None
    s = str(raw_ts).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{10,13}(?:\.\d+)?", s):
        val = float(s)
        if val > 1e12:
            val /= 1000.0
        try:
            return datetime.fromtimestamp(val, tz=UTC)
        except (ValueError, OverflowError, OSError):
            return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return _ensure_utc(dt)
    except ValueError:
        return None


def _parse_vnd_int(raw_val: object) -> int:
    if raw_val is None or isinstance(raw_val, (bool, dict, list)):
        return 0
    if isinstance(raw_val, (int, float)):
        return max(0, round(float(raw_val)))
    s = str(raw_val).strip()
    if not s:
        return 0
    if re.fullmatch(r"\d+(?:\.\d{1,2})?", s):
        return max(0, round(float(s)))
    if re.fullmatch(r"\d+,\d{1,2}", s):
        return max(0, round(float(s.replace(",", "."))))
    digits = re.sub(r"[^\d]", "", s)
    return int(digits) if digits else 0


def parse_backfill_records(
    records: list[dict],
    expand_step_series: bool = True,
    now_ts: datetime | None = None,
    stop_before_ts: datetime | None = None,
) -> list[PriceObservation]:
    """Normalize public historical records into MEDIUM-confidence PriceObservations."""
    ref_now = _ensure_utc(now_ts) if now_ts is not None else datetime.now(UTC)
    stop_ts = _ensure_utc(stop_before_ts) if stop_before_ts is not None else None
    raw_points: list[tuple[datetime, int, int, int]] = []

    for row in records:
        if not isinstance(row, dict):
            continue
        ts_val = row.get("timestamp") or row.get("valid_from") or row.get("time") or row.get("date")
        if ts_val is None:
            continue
        ts = _parse_timestamp(ts_val)
        if ts is None:
            continue
        sell = _parse_vnd_int(row.get("selling_price_vnd") or row.get("price"))
        if sell <= 0:
            continue
        orig = _parse_vnd_int(row.get("original_price_vnd") or row.get("list_price")) or sell
        eff = _parse_vnd_int(row.get("effective_public_price_vnd")) or sell
        raw_points.append((ts, max(orig, sell), sell, eff))

    raw_points.sort(key=lambda x: x[0])
    if not raw_points:
        return []

    horizon_end = min(ref_now, stop_ts) if stop_ts is not None else ref_now
    observations: list[PriceObservation] = []
    for idx, (ts, orig, sell, eff) in enumerate(raw_points):
        if stop_ts is not None and ts >= stop_ts:
            continue
        raw_next = raw_points[idx + 1][0] if idx + 1 < len(raw_points) else horizon_end
        next_ts = min(raw_next, stop_ts) if stop_ts is not None else raw_next
        if expand_step_series and (next_ts - ts) > timedelta(days=2):
            cur = ts
            limit = min(next_ts - timedelta(hours=1), horizon_end - timedelta(hours=1))
            while cur <= limit:
                observations.append(
                    PriceObservation(
                        valid_from=cur,
                        valid_to=min(cur + timedelta(days=1), next_ts),
                        original_price_vnd=orig,
                        selling_price_vnd=sell,
                        effective_public_price_vnd=eff,
                        source_type=SourceType.BACKFILL_IMPORT,
                        source_confidence=BACKFILL_SOURCE_CONFIDENCE,
                    )
                )
                cur += timedelta(days=1)
        else:
            observations.append(
                PriceObservation(
                    valid_from=ts,
                    valid_to=min(ts + timedelta(days=1), next_ts),
                    original_price_vnd=orig,
                    selling_price_vnd=sell,
                    effective_public_price_vnd=eff,
                    source_type=SourceType.BACKFILL_IMPORT,
                    source_confidence=BACKFILL_SOURCE_CONFIDENCE,
                )
            )
    return observations


def parse_backfill_csv(
    csv_text: str,
    expand_step_series: bool = True,
    stop_before_ts: datetime | None = None,
    now_ts: datetime | None = None,
) -> list[PriceObservation]:
    """Parse CSV text with columns timestamp/date, price/selling_price_vnd, original_price_vnd."""
    cleaned = csv_text.lstrip("\ufeff").strip()
    if not cleaned:
        return []
    reader = csv.DictReader(io.StringIO(cleaned))
    return parse_backfill_records(
        list(reader),
        expand_step_series=expand_step_series,
        now_ts=now_ts,
        stop_before_ts=stop_before_ts,
    )
