"""Dual-Anchor baseline estimator using time-weighted mode/median and 30d/90d minimums."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from dealtruth.engine.models import BaselineStats, PriceObservation, SourceType
from dealtruth.engine.voucher import calculate_price_layers, compute_gift_signature
from dealtruth.vn_sale_calendar import is_campaign_day

MAX_INTERVAL_HOURS = 48.0
MIN_INTERVAL_HOURS = 0.25
MODE_CLUSTER_TOLERANCE = 0.01
MODE_DOMINANCE_THRESHOLD = 0.45
BACKFILL_CONFIDENCE_WEIGHT = 0.65


@dataclass
class _WeightedInterval:
    start: datetime
    end: datetime
    weight_hours: float
    duration_days: float
    effective_price: int
    unit_effective_price: int
    selling_price: int
    net_voucher: int
    original_price: int
    pack_quantity: float
    gift_signature: str
    is_backfill: bool


def _weighted_quantile(values: list[float], weights: list[float], q: float) -> float:
    if not values:
        return 0.0
    pairs = sorted(zip(values, weights, strict=True), key=lambda x: x[0])
    total_w = sum(w for _, w in pairs)
    if total_w <= 0:
        return float(pairs[len(pairs) // 2][0])
    target = q * total_w
    acc = 0.0
    for val, w in pairs:
        acc += w
        if acc >= target:
            return float(val)
    return float(pairs[-1][0])


def _time_weighted_mode(
    intervals: list[_WeightedInterval], target_pack_quantity: float, rel_tol: float = MODE_CLUSTER_TOLERANCE
) -> tuple[int, int, int, float, bool]:
    """Cluster nearby effective prices within +/-1% and return mode effective/selling/voucher, share, and dominance."""
    if not intervals:
        return 0, 0, 0, 0.0, False
    total_w = sum(iv.weight_hours for iv in intervals)
    if total_w <= 0:
        first = intervals[0]
        eff0 = round(first.unit_effective_price * target_pack_quantity)
        sell0 = round((first.selling_price / first.pack_quantity) * target_pack_quantity)
        vouch0 = round((first.net_voucher / first.pack_quantity) * target_pack_quantity)
        return eff0, sell0, vouch0, 0.0, False

    items = sorted(
        (
            (
                round(iv.unit_effective_price * target_pack_quantity),
                round((iv.selling_price / iv.pack_quantity) * target_pack_quantity),
                round((iv.net_voucher / iv.pack_quantity) * target_pack_quantity),
                iv.weight_hours,
            )
            for iv in intervals
        ),
        key=lambda x: x[0],
    )
    clusters: list[list[tuple[int, int, int, float]]] = []
    for item in items:
        val = item[0]
        if not clusters:
            clusters.append([item])
            continue
        anchor = clusters[-1][0][0]
        if anchor == 0 and val == 0 or anchor > 0 and abs(val - anchor) / anchor <= rel_tol:
            clusters[-1].append(item)
        else:
            clusters.append([item])

    best_cluster = max(clusters, key=lambda c: sum(x[3] for x in c))
    best_w = sum(x[3] for x in best_cluster)
    share = best_w / total_w
    c_weights = [x[3] for x in best_cluster]
    mode_eff = round(_weighted_quantile([float(x[0]) for x in best_cluster], c_weights, 0.5))
    mode_sell = round(_weighted_quantile([float(x[1]) for x in best_cluster], c_weights, 0.5))
    mode_vouch = round(_weighted_quantile([float(x[2]) for x in best_cluster], c_weights, 0.5))
    return mode_eff, mode_sell, mode_vouch, round(share, 4), share >= MODE_DOMINANCE_THRESHOLD


def _dominant_category(items: list[tuple[str, float]]) -> str:
    totals: dict[str, float] = {}
    for key, w in items:
        totals[key] = totals.get(key, 0.0) + w
    if not totals:
        return "none"
    return max(totals.items(), key=lambda kv: kv[1])[0]


def _build_intervals(
    history: list[PriceObservation], now_ts: datetime
) -> list[_WeightedInterval]:
    """Convert raw observations strictly prior to now_ts into weighted intervals.

    Point snapshots (valid_to is None) are capped at 48h to avoid inflating sparse gaps.
    Explicitly confirmed DB/backfill intervals (valid_to is not None) preserve their
    verified span, clipped to [now_ts - 90d, now_ts - 1s].
    """
    cutoff_90d = now_ts - timedelta(days=90)
    cutoff_end = now_ts - timedelta(seconds=1)
    valid_obs = sorted(
        (
            o
            for o in history
            if o.valid_from < cutoff_end
            and o.selling_price_vnd > 0
            and (o.stock_status or "").lower() != "out_of_stock"
        ),
        key=lambda o: o.valid_from,
    )
    intervals: list[_WeightedInterval] = []
    for idx, obs in enumerate(valid_obs):
        has_explicit_end = obs.valid_to is not None
        raw_end = obs.valid_to
        if raw_end is None:
            raw_end = valid_obs[idx + 1].valid_from if idx + 1 < len(valid_obs) else now_ts
        start = max(obs.valid_from, cutoff_90d)
        end = min(raw_end, cutoff_end)
        if end <= start:
            dur_hours = MIN_INTERVAL_HOURS
        else:
            raw_hours = (end - start).total_seconds() / 3600.0
            dur_hours = (
                max(raw_hours, MIN_INTERVAL_HOURS)
                if has_explicit_end
                else min(max(raw_hours, MIN_INTERVAL_HOURS), MAX_INTERVAL_HOURS)
            )

        is_backfill = obs.source_type == SourceType.BACKFILL_IMPORT
        conf = obs.source_confidence
        if conf is None:
            conf = BACKFILL_CONFIDENCE_WEIGHT if is_backfill else 1.0

        bd = calculate_price_layers(obs)
        gift_sig = obs.gift_signature or compute_gift_signature(obs.gifts)
        net_voucher = max(
            0,
            bd.selling_price_vnd
            + bd.est_shipping_vnd
            - bd.freeship_voucher_vnd
            - bd.effective_public_price_vnd,
        )

        intervals.append(
            _WeightedInterval(
                start=start,
                end=end,
                weight_hours=dur_hours * conf,
                duration_days=dur_hours / 24.0,
                effective_price=bd.effective_public_price_vnd,
                unit_effective_price=bd.unit_effective_price_vnd,
                selling_price=bd.selling_price_vnd,
                net_voucher=net_voucher,
                original_price=bd.original_price_vnd,
                pack_quantity=obs.pack_quantity,
                gift_signature=gift_sig,
                is_backfill=is_backfill,
            )
        )
    return intervals


def _clip_intervals_before(
    intervals: list[_WeightedInterval], cutoff: datetime, exclude_campaigns: bool = True
) -> list[_WeightedInterval]:
    """Slice multi-day intervals cleanly at cutoff and skip single-day campaign intervals."""
    clipped: list[_WeightedInterval] = []
    for iv in intervals:
        if iv.start >= cutoff:
            continue
        end = min(iv.end, cutoff)
        span_hours = (end - iv.start).total_seconds() / 3600.0
        # Only drop short campaign-day observations; keep long steady multi-day intervals
        if exclude_campaigns and span_hours <= 36.0 and is_campaign_day(iv.start):
            continue
        total_span = max((iv.end - iv.start).total_seconds(), 1.0)
        ratio = min(1.0, max((end - iv.start).total_seconds(), 0.0) / total_span) if iv.end > iv.start else 1.0
        clipped.append(
            _WeightedInterval(
                start=iv.start,
                end=end,
                weight_hours=max(iv.weight_hours * ratio, MIN_INTERVAL_HOURS * 0.5),
                duration_days=max(iv.duration_days * ratio, MIN_INTERVAL_HOURS / 24.0),
                effective_price=iv.effective_price,
                unit_effective_price=iv.unit_effective_price,
                selling_price=iv.selling_price,
                net_voucher=iv.net_voucher,
                original_price=iv.original_price,
                pack_quantity=iv.pack_quantity,
                gift_signature=iv.gift_signature,
                is_backfill=iv.is_backfill,
            )
        )
    return clipped


def _select_clean_window(
    intervals: list[_WeightedInterval], now_ts: datetime
) -> tuple[list[_WeightedInterval], str]:
    """Select clean non-sale intervals with cold-start fallback for <21d tracking."""
    t_14d = now_ts - timedelta(days=14)
    t_7d = now_ts - timedelta(days=7)

    strict_clean = _clip_intervals_before(intervals, t_14d, exclude_campaigns=True)
    strict_days = sum(iv.duration_days for iv in strict_clean)
    if strict_days >= 7.0:
        return strict_clean, "full_clean_t90_t14"

    # Cold-start mode 1: include up to T-7d (keeps pre-sale pump T-7..T-1 out)
    cold_t7 = _clip_intervals_before(intervals, t_7d, exclude_campaigns=True)
    cold_t7_days = sum(iv.duration_days for iv in cold_t7)
    if cold_t7_days >= 4.0:
        return cold_t7, "cold_start_t90_t7"

    # Cold-start pre-pump mode: for <14d history where [min_start .. T-7d] has >=2d
    # and [T-7d .. now] jumped >=1.10x above it, isolate the pre-T7 clean baseline
    if cold_t7_days >= 2.0:
        pre_med_unit = _weighted_quantile(
            [float(iv.unit_effective_price) for iv in cold_t7],
            [iv.weight_hours for iv in cold_t7],
            0.50,
        )
        recent_t7 = [iv for iv in intervals if iv.end > t_7d or iv.start >= t_7d]
        if recent_t7 and pre_med_unit > 0 and max(iv.unit_effective_price for iv in recent_t7) >= 1.10 * pre_med_unit:
            return cold_t7, "cold_start_pre_pump"

    # Cold-start mode 2: very short window (e.g. 7-13 days total), exclude campaign days
    # and trim top 15% upper tail by duration to avoid pre-sale price spikes skewing baseline
    non_campaign = _clip_intervals_before(intervals, now_ts, exclude_campaigns=True)
    pool = non_campaign if non_campaign else intervals
    if sum(iv.duration_days for iv in pool) >= 4.0:
        p85 = _weighted_quantile(
            [float(iv.unit_effective_price) for iv in pool],
            [iv.weight_hours for iv in pool],
            0.85,
        )
        trimmed = [iv for iv in pool if iv.unit_effective_price <= p85]
        if trimmed:
            return trimmed, "cold_start_trimmed_p85"

    return pool, "minimal_fallback"


def split_current_and_history(
    observations: list[PriceObservation], eval_ts: datetime | None = None
) -> tuple[PriceObservation, list[PriceObservation], datetime]:
    """Split compressed DB observations into (current_obs, prior_history, eval_ts)."""
    ordered = sorted(observations, key=lambda o: o.valid_from)
    latest = ordered[-1]
    effective_ts = eval_ts or latest.valid_to or latest.valid_from
    if effective_ts < latest.valid_from:
        effective_ts = latest.valid_from

    current_obs = latest.model_copy(update={"valid_from": effective_ts, "valid_to": None})
    prior_history = list(ordered[:-1])
    span = effective_ts - latest.valid_from
    if span > timedelta(hours=1) and (len(ordered) == 1 or span >= timedelta(days=3)):
        prior_history.append(
            latest.model_copy(update={"valid_to": effective_ts - timedelta(seconds=1)})
        )
    return current_obs, prior_history, effective_ts


def compute_dual_anchor_baseline(
    history: list[PriceObservation],
    now_ts: datetime,
    target_pack_quantity: float = 1.0,
) -> tuple[BaselineStats | None, list[_WeightedInterval]]:
    """Compute Dual-Anchor baseline (normal mode/median + 30d/90d minimums)."""
    intervals = _build_intervals(history, now_ts)
    if not intervals:
        return None, []

    total_days = sum(iv.duration_days for iv in intervals)
    clean_pool, window_mode = _select_clean_window(intervals, now_ts)
    clean_days = sum(iv.duration_days for iv in clean_pool)

    # Check if pack_quantity varies across history; normalize through unit price when needed
    weights = [iv.weight_hours for iv in clean_pool]
    scaled_prices = [round(iv.unit_effective_price * target_pack_quantity) for iv in clean_pool]
    selling_vals = [float(round((iv.selling_price / iv.pack_quantity) * target_pack_quantity)) for iv in clean_pool]
    voucher_vals = [float(round((iv.net_voucher / iv.pack_quantity) * target_pack_quantity)) for iv in clean_pool]

    mode_val, mode_sell, mode_vouch, mode_share, mode_dominant = _time_weighted_mode(
        clean_pool, target_pack_quantity
    )
    median_val = round(_weighted_quantile([float(p) for p in scaled_prices], weights, 0.50))
    old_normal = mode_val if mode_dominant else median_val

    old_unit_normal = round(old_normal / max(target_pack_quantity, 1e-6))

    old_selling = mode_sell if mode_dominant else round(_weighted_quantile(selling_vals, weights, 0.50))
    old_net_voucher = mode_vouch if mode_dominant else round(_weighted_quantile(voucher_vals, weights, 0.50))

    t_30d = now_ts - timedelta(days=30)
    in_30d = [iv for iv in intervals if iv.end >= t_30d or iv.start >= t_30d]
    min_30d = min((round(iv.unit_effective_price * target_pack_quantity) for iv in in_30d), default=None)
    min_90d = min((round(iv.unit_effective_price * target_pack_quantity) for iv in intervals), default=None)
    min_90d_unit = min((iv.unit_effective_price for iv in intervals), default=None)

    dom_pack_str = _dominant_category([(f"{iv.pack_quantity:.4f}", iv.weight_hours) for iv in clean_pool])
    dom_gift_sig = _dominant_category([(iv.gift_signature, iv.weight_hours) for iv in clean_pool])

    total_w = sum(iv.weight_hours for iv in intervals)
    backfill_w = sum(iv.weight_hours for iv in intervals if iv.is_backfill)
    backfill_share = round(backfill_w / total_w, 4) if total_w > 0 else 0.0

    stats = BaselineStats(
        old_normal_price_vnd=old_normal,
        old_normal_unit_price_vnd=old_unit_normal,
        old_normal_selling_price_vnd=old_selling,
        old_normal_net_voucher_vnd=old_net_voucher,
        mode_price_vnd=mode_val,
        median_price_vnd=median_val,
        mode_dominant=mode_dominant,
        mode_share=mode_share,
        min_30d_price_vnd=min_30d,
        min_90d_price_vnd=min_90d,
        min_90d_unit_price_vnd=min_90d_unit,
        dominant_pack_quantity=float(dom_pack_str),
        dominant_gift_signature=dom_gift_sig,
        clean_observed_days=round(clean_days, 2),
        total_observed_days=round(total_days, 2),
        backfill_share=backfill_share,
        window_mode=window_mode,
    )
    return stats, intervals
