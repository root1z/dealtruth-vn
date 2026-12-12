"""5-Trap fake discount detector and Vietnamese deal verdict builder."""

import re
from datetime import datetime, timedelta
from statistics import median

from dealtruth.engine.baseline import _select_clean_window, compute_dual_anchor_baseline
from dealtruth.engine.models import (
    BaselineStats,
    ConfidenceLevel,
    CrossShopQuote,
    CrossShopSummary,
    DealAnalysisResult,
    DealVerdict,
    Platform,
    PriceBreakdown,
    PriceObservation,
    TrapCode,
    TrapSignal,
)
from dealtruth.engine.voucher import (
    calculate_price_layers,
    compute_gift_signature,
    detect_conditional_keywords,
)

MIN_HISTORY_DAYS = 7.0
FULL_HISTORY_DAYS = 21.0
DEEP_DEAL_PCT = -10.0
MODEST_DEAL_PCT = -4.0
OVERPRICED_PCT = 3.0
MIN_DEEP_SAVING_VND = 15_000
MIN_MODEST_SAVING_VND = 10_000


def _fmt_vnd(amount: int) -> str:
    return f"{amount:,.0f}đ".replace(",", ".")


def _fmt_signed_vnd(amount: int) -> str:
    sign = "+" if amount > 0 else ("-" if amount < 0 else "")
    return f"{sign}{abs(amount):,.0f}đ".replace(",", ".")


_PLATFORM_DISPLAY_NAMES: dict[Platform, str] = {
    Platform.TIKI: "Tiki",
    Platform.SHOPEE: "Shopee",
    Platform.LAZADA: "Lazada",
    Platform.FPTSHOP: "FPT Shop",
    Platform.TGDD: "Thế Giới Di Động",
    Platform.CELLPHONES: "CellphoneS",
    Platform.TIKTOK_SHOP: "TikTok Shop",
}


def _format_peer_shop_label(shop_name: str, platform: Platform) -> str:
    plat_label = _PLATFORM_DISPLAY_NAMES.get(platform, platform.value)
    clean_shop = (shop_name or "").strip()
    if not clean_shop:
        return plat_label
    norm_shop = re.sub(r"[^a-z0-9]+", "", clean_shop.lower())
    norm_plat = re.sub(r"[^a-z0-9]+", "", plat_label.lower())
    norm_code = re.sub(r"[^a-z0-9]+", "", platform.value.lower())
    if norm_shop in (norm_plat, norm_code):
        return plat_label
    return f"{clean_shop} ({plat_label})"


def _evaluate_cross_shop(
    current_eff_price: int, quotes: list[CrossShopQuote]
) -> CrossShopSummary:
    if not quotes:
        return CrossShopSummary()
    prices = [q.effective_public_price_vnd for q in quotes]
    med = round(median(prices))
    min_quote = min(quotes, key=lambda q: q.effective_public_price_vnd)
    spread_pct = round(((current_eff_price - med) / med) * 100.0, 2) if med > 0 else 0.0
    return CrossShopSummary(
        peer_count=len(quotes),
        median_peer_price_vnd=med,
        min_peer_price_vnd=min_quote.effective_public_price_vnd,
        min_peer_shop=_format_peer_shop_label(min_quote.shop_name, min_quote.platform),
        spread_vs_median_pct=spread_pct,
        is_cross_shop_overpriced=spread_pct >= 8.0,
    )


def _determine_confidence(
    baseline: BaselineStats | None, cross_shop: CrossShopSummary
) -> ConfidenceLevel:
    if baseline is None or baseline.total_observed_days < MIN_HISTORY_DAYS:
        return ConfidenceLevel.MEDIUM if cross_shop.peer_count >= 2 else ConfidenceLevel.LOW
    if baseline.clean_observed_days >= FULL_HISTORY_DAYS and baseline.backfill_share <= 0.35:
        return ConfidenceLevel.HIGH
    return ConfidenceLevel.MEDIUM


def evaluate_sku_deal(
    current: PriceObservation,
    history: list[PriceObservation],
    now_ts: datetime | None = None,
    listing_peer_selling_prices: list[int] | None = None,
    cross_shop_quotes: list[CrossShopQuote] | None = None,
) -> DealAnalysisResult:
    """Analyze whether current SKU price is genuinely discounted and compute exact deltas."""
    eval_ts = now_ts or current.valid_from
    bd: PriceBreakdown = calculate_price_layers(current)
    cross_shop = _evaluate_cross_shop(bd.effective_public_price_vnd, cross_shop_quotes or [])
    baseline, intervals = compute_dual_anchor_baseline(
        history, eval_ts, target_pack_quantity=current.pack_quantity
    )

    traps: list[TrapSignal] = []
    details_vi: list[str] = []

    # Trap 4a: Bait SKU check inside same listing
    if listing_peer_selling_prices and len(listing_peer_selling_prices) >= 1:
        peer_med = median(listing_peer_selling_prices)
        if peer_med > 0 and bd.selling_price_vnd < 0.35 * peer_med:
            traps.append(
                TrapSignal(
                    code=TrapCode.T4_BAIT_SKU_DRIFT,
                    severity="warning",
                    message=(
                        f"Biến thể này có giá ({_fmt_vnd(bd.selling_price_vnd)}) thấp hơn 35% "
                        f"so với trung vị các phân loại khác ({_fmt_vnd(round(peer_med))}); "
                        "nguy cơ biến thể mồi/phụ kiện."
                    ),
                )
            )

    # Trap 5: Conditional promo masking
    cond_texts = " ".join(o.title for o in current.conditional_offers)
    if (
        bd.conditional_promo_price_vnd <= round(0.95 * bd.effective_public_price_vnd)
        or bd.has_trade_in_promo
        or detect_conditional_keywords(cond_texts)
    ) and bd.personal_extra_discount_vnd > 0:
        traps.append(
            TrapSignal(
                code=TrapCode.T5_CONDITIONAL_MASK,
                severity="info",
                message=(
                    f"Có ưu đãi điều kiện/cá nhân ({bd.applied_conditional_offer or 'Thẻ/Live/Member'}) "
                    f"giúp giá tối ưu xuống {_fmt_vnd(bd.conditional_promo_price_vnd)}; "
                    f"giá mua phổ thông chuẩn là {_fmt_vnd(bd.effective_public_price_vnd)}."
                ),
            )
        )

    confidence = _determine_confidence(baseline, cross_shop)

    # Handle insufficient history (< 7 observed days)
    if baseline is None or baseline.total_observed_days < MIN_HISTORY_DAYS:
        days_int = 1 if baseline is None else max(1, min(6, round(baseline.total_observed_days)))
        summary = (
            f"Chưa đủ lịch sử ({days_int}/7 ngày tối thiểu) "
            f"để kết luận giảm thật. Giá thực trả hiện tại: {_fmt_vnd(bd.effective_public_price_vnd)}."
        )
        if cross_shop.peer_count > 0 and cross_shop.median_peer_price_vnd is not None:
            details_vi.append(
                f"Đối chiếu {cross_shop.peer_count} shop/chuỗi cùng mã: trung vị "
                f"{_fmt_vnd(cross_shop.median_peer_price_vnd)}, thấp nhất "
                f"{_fmt_vnd(cross_shop.min_peer_price_vnd or 0)} tại {cross_shop.min_peer_shop}."
            )
        return DealAnalysisResult(
            verdict=DealVerdict.INSUFFICIENT_HISTORY,
            confidence=confidence,
            current_breakdown=bd,
            baseline=baseline,
            traps=traps,
            cross_shop=cross_shop,
            summary_vi=summary,
            details_vi=details_vi,
        )

    old_normal = baseline.old_normal_price_vnd
    delta_vnd = bd.effective_public_price_vnd - old_normal
    delta_pct = round((delta_vnd / old_normal) * 100.0, 2) if old_normal > 0 else 0.0

    min90 = baseline.min_90d_price_vnd
    delta_min90_vnd = (bd.effective_public_price_vnd - min90) if min90 is not None else None
    delta_min90_pct = (
        round(((bd.effective_public_price_vnd - min90) / min90) * 100.0, 2)
        if min90 and min90 > 0
        else None
    )
    is_at_90d_low = min90 is not None and bd.effective_public_price_vnd <= round(min90 * 1.01)

    # Decompose savings: shop selling drop vs voucher/shipping gain
    shop_drop_vnd = bd.selling_price_vnd - baseline.old_normal_selling_price_vnd
    current_net_voucher = max(
        0,
        bd.selling_price_vnd + bd.est_shipping_vnd - bd.freeship_voucher_vnd - bd.effective_public_price_vnd,
    )
    voucher_gain_vnd = baseline.old_normal_net_voucher_vnd - current_net_voucher

    # Trap 1: MSRP inflation relative to everyday selling price on clean baseline
    clean_pool, _ = _select_clean_window(intervals, eval_ts)
    total_clean_w = sum(iv.weight_hours for iv in clean_pool)
    sell_ref = baseline.old_normal_selling_price_vnd or old_normal
    inflated_w = sum(
        iv.weight_hours
        for iv in clean_pool
        if round((iv.original_price / iv.pack_quantity) * current.pack_quantity) > round(1.15 * sell_ref)
    )
    if (total_clean_w > 0 and inflated_w / total_clean_w >= 0.80) or (
        bd.original_price_vnd > round(1.15 * max(sell_ref, bd.selling_price_vnd)) and delta_pct > -4.0
    ):
        traps.append(
            TrapSignal(
                code=TrapCode.T1_MSRP_INFLATION,
                severity="warning",
                message=(
                    f"Giá gạch ngang ({_fmt_vnd(bd.original_price_vnd)}) cao hơn giá bán thường ngày "
                    f"({_fmt_vnd(sell_ref)}) trên 15%."
                ),
            )
        )

    # Trap 2: Pre-campaign Pump & Drop in [T-14d, T-12h]
    t_pump_start = eval_ts - timedelta(days=14)
    t_pump_end = eval_ts - timedelta(hours=12)
    pre_sale_ivs = [iv for iv in intervals if iv.end >= t_pump_start and iv.start <= t_pump_end]
    pre_sale_peak = max(
        (round(iv.unit_effective_price * current.pack_quantity) for iv in pre_sale_ivs),
        default=None,
    )
    has_pump_peak = pre_sale_peak is not None and pre_sale_peak >= round(1.10 * old_normal)
    if has_pump_peak and pre_sale_peak is not None:
        traps.append(
            TrapSignal(
                code=TrapCode.T2_PUMP_AND_DROP,
                severity="critical" if delta_pct > MODEST_DEAL_PCT else "warning",
                message=(
                    f"Phát hiện giá bị đẩy lên {_fmt_vnd(pre_sale_peak)} trong 14 ngày trước sale "
                    f"(cao hơn giá thường {_fmt_vnd(old_normal)} là +{round(((pre_sale_peak - old_normal) / old_normal) * 100, 1)}%)."
                ),
            )
        )

    # Trap 3: Voucher Offset (selling price raised + shop voucher offsets it)
    selling_rise = bd.selling_price_vnd - baseline.old_normal_selling_price_vnd
    if (
        baseline.old_normal_selling_price_vnd > 0
        and selling_rise >= round(0.04 * baseline.old_normal_selling_price_vnd)
        and bd.shop_voucher_vnd >= round(0.50 * selling_rise)
        and delta_pct > -3.0
    ):
        traps.append(
            TrapSignal(
                code=TrapCode.T3_VOUCHER_OFFSET,
                severity="warning",
                message=(
                    f"Shop nâng giá bán +{ _fmt_vnd(selling_rise) } rồi phát voucher shop "
                    f"-{_fmt_vnd(bd.shop_voucher_vnd)}; giá thực trả hầu như không đổi."
                ),
            )
        )

    # Trap 4b: Gift or Pack-Size Drift
    current_gift_sig = current.gift_signature or compute_gift_signature(current.gifts)
    pack_changed = abs(current.pack_quantity - baseline.dominant_pack_quantity) > 1e-3
    gift_changed = current_gift_sig != baseline.dominant_gift_signature
    bundle_changed = pack_changed or gift_changed
    if bundle_changed:
        reasons = []
        if pack_changed:
            reasons.append(
                f"số lượng/quy cách đổi từ {baseline.dominant_pack_quantity:g} sang {current.pack_quantity:g} ({current.unit_label})"
            )
        if gift_changed:
            reasons.append("quà tặng kèm thay đổi so với ngày thường")
        traps.append(
            TrapSignal(
                code=TrapCode.T4_BAIT_SKU_DRIFT,
                severity="warning",
                message=f"Cảnh báo quy cách: {', '.join(reasons)}. Đã quy đổi đơn giá chuẩn theo {current.unit_label}.",
            )
        )

    # Final Verdict Classification
    if delta_pct > OVERPRICED_PCT:
        verdict = DealVerdict.OVERPRICED_VS_HISTORY
        summary = (
            f"ĐẮT HƠN NGÀY THƯỜNG: Thực trả {_fmt_vnd(bd.effective_public_price_vnd)}, "
            f"cao hơn giá cũ {_fmt_vnd(old_normal)} là +{_fmt_vnd(delta_vnd)} (+{delta_pct:.1f}%)."
        )
    elif has_pump_peak and delta_pct > MODEST_DEAL_PCT:
        verdict = DealVerdict.FAKE_DISCOUNT_PUMP_AND_DROP
        summary = (
            f"GIẢM GIÁ ẢO (Bơm giá rồi xả): Thực trả {_fmt_vnd(bd.effective_public_price_vnd)}, "
            f"chênh {_fmt_signed_vnd(delta_vnd)} ({delta_pct:+.1f}%) so với giá cũ chuẩn {_fmt_vnd(old_normal)}."
        )
    elif (
        delta_pct <= DEEP_DEAL_PCT
        and abs(delta_vnd) >= MIN_DEEP_SAVING_VND
        and (min90 is None or bd.effective_public_price_vnd <= round(1.02 * min90))
    ):
        verdict = DealVerdict.GENUINE_DEEP_DEAL
        summary = (
            f"GIẢM THẬT SÂU ({delta_pct:.1f}%): Thực trả {_fmt_vnd(bd.effective_public_price_vnd)}, "
            f"rẻ hơn giá cũ chuẩn {_fmt_vnd(old_normal)} là {_fmt_vnd(abs(delta_vnd))}."
        )
    elif delta_pct <= MODEST_DEAL_PCT and abs(delta_vnd) >= MIN_MODEST_SAVING_VND:
        verdict = DealVerdict.GENUINE_MODEST_DEAL
        summary = (
            f"GIẢM THẬT NHẸ ({delta_pct:.1f}%): Thực trả {_fmt_vnd(bd.effective_public_price_vnd)}, "
            f"rẻ hơn giá cũ chuẩn {_fmt_vnd(old_normal)} là {_fmt_vnd(abs(delta_vnd))}."
        )
    else:
        verdict = DealVerdict.NO_REAL_DISCOUNT
        summary = (
            f"BÌNH ỔN / KHÔNG GIẢM ĐÁNG KỂ: Thực trả {_fmt_vnd(bd.effective_public_price_vnd)} "
            f"({delta_pct:+.1f}% so với giá cũ {_fmt_vnd(old_normal)})."
        )

    details_vi.append(
        f"Phân rã mức chênh lệch ({_fmt_signed_vnd(delta_vnd)}): từ giá bán shop {_fmt_signed_vnd(shop_drop_vnd)}, "
        f"từ voucher/freeship {_fmt_signed_vnd(voucher_gain_vnd)}."
    )
    if min90 is not None and delta_min90_vnd is not None:
        low_note = "Đang chạm đáy 90 ngày" if is_at_90d_low else f"cao hơn đáy 90 ngày {_fmt_vnd(delta_min90_vnd)}"
        details_vi.append(
            f"Đáy 30 ngày: {_fmt_vnd(baseline.min_30d_price_vnd or min90)} | Đáy 90 ngày: {_fmt_vnd(min90)} ({low_note})."
        )
    if cross_shop.peer_count > 0 and cross_shop.median_peer_price_vnd is not None:
        details_vi.append(
            f"So chéo {cross_shop.peer_count} shop/chuỗi: trung vị {_fmt_vnd(cross_shop.median_peer_price_vnd)}, "
            f"thấp nhất {_fmt_vnd(cross_shop.min_peer_price_vnd or 0)} tại {cross_shop.min_peer_shop}."
        )

    return DealAnalysisResult(
        verdict=verdict,
        confidence=confidence,
        current_breakdown=bd,
        baseline=baseline,
        delta_vs_old_vnd=delta_vnd,
        delta_vs_old_pct=delta_pct,
        delta_vs_min90_vnd=delta_min90_vnd,
        delta_vs_min90_pct=delta_min90_pct,
        shop_drop_vnd=shop_drop_vnd,
        voucher_gain_vnd=voucher_gain_vnd,
        is_at_90d_low=is_at_90d_low,
        gift_or_bundle_changed=bundle_changed,
        pre_sale_peak_vnd=pre_sale_peak,
        traps=traps,
        cross_shop=cross_shop,
        summary_vi=summary,
        details_vi=details_vi,
    )
