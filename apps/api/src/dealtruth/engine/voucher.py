"""3-layer price calculation, voucher stacking, and gift signature normalization."""

import hashlib
import re

from dealtruth.engine.models import (
    PriceBreakdown,
    PriceObservation,
    VoucherItem,
    VoucherScope,
)

CONDITIONAL_KEYWORDS = (
    "thu cũ",
    "đổi mới",
    "vnpay",
    "kredivo",
    "mở thẻ",
    "thẻ tín dụng",
    "trả góp",
    "smember",
    "svip",
    "hssv",
    "sinh viên",
    "zalopay",
    "momo",
)


def compute_gift_signature(gifts: list[str]) -> str:
    """Create a deterministic normalized signature for bundled gifts."""
    cleaned = sorted(
        {re.sub(r"\s+", " ", re.sub(r"[^\w\s+]", " ", g.lower())).strip() for g in gifts if g.strip()}
    )
    if not cleaned:
        return "none"
    joined = "|".join(cleaned)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _voucher_discount(voucher: VoucherItem, subtotal: int) -> int:
    if subtotal < voucher.min_spend_vnd or subtotal <= 0:
        return 0
    if voucher.discount_type == "fixed_vnd":
        raw = round(voucher.discount_value)
    else:
        raw = round(subtotal * (voucher.discount_value / 100.0))
        if voucher.max_discount_vnd is not None:
            raw = min(raw, voucher.max_discount_vnd)
    return max(0, min(raw, subtotal))


def _best_voucher(
    vouchers: list[VoucherItem], scopes: set[VoucherScope], subtotal: int
) -> tuple[int, VoucherItem | None]:
    best_amount = 0
    best_item: VoucherItem | None = None
    for v in vouchers:
        if v.scope not in scopes:
            continue
        disc = _voucher_discount(v, subtotal)
        if disc > best_amount:
            best_amount = disc
            best_item = v
    return best_amount, best_item


def detect_conditional_keywords(text: str) -> bool:
    """Return True if promotion copy describes conditional payment or trade-in."""
    lowered = text.lower()
    return any(kw in lowered for kw in CONDITIONAL_KEYWORDS)


def calculate_price_layers(obs: PriceObservation) -> PriceBreakdown:
    """Compute Layer 1 (selling), Layer 2 (public net), and Layer 3 (conditional/personal)."""
    selling = obs.selling_price_vnd
    original = max(obs.original_price_vnd, selling)

    # Use precomputed breakdown if already stored and no raw vouchers supplied
    if (
        obs.effective_public_price_vnd is not None
        and not obs.public_vouchers
        and not obs.conditional_offers
    ):
        eff = obs.effective_public_price_vnd
        cond = (
            obs.conditional_promo_price_vnd
            if obs.conditional_promo_price_vnd is not None
            else eff
        )
        unit_eff = round(eff / obs.pack_quantity)
        return PriceBreakdown(
            original_price_vnd=original,
            selling_price_vnd=selling,
            effective_public_price_vnd=eff,
            conditional_promo_price_vnd=cond,
            unit_effective_price_vnd=unit_eff,
            shop_voucher_vnd=obs.shop_voucher_vnd or 0,
            platform_public_voucher_vnd=obs.platform_public_voucher_vnd or 0,
            est_shipping_vnd=obs.est_shipping_vnd,
            freeship_voucher_vnd=obs.freeship_voucher_vnd or 0,
            personal_extra_discount_vnd=max(0, eff - cond),
        )

    # Layer 2 stacking: Shop public voucher first, then Platform public voucher on post-shop price
    shop_disc, shop_v = _best_voucher(
        obs.public_vouchers, {VoucherScope.SHOP_PUBLIC}, selling
    )
    after_shop = max(0, selling - shop_disc)
    plat_disc, plat_v = _best_voucher(
        obs.public_vouchers, {VoucherScope.PLATFORM_PUBLIC}, after_shop
    )
    free_disc, _ = _best_voucher(
        obs.public_vouchers, {VoucherScope.FREESHIP_PUBLIC}, obs.est_shipping_vnd
    )
    if obs.est_shipping_vnd > 0 and free_disc > 0:
        free_disc = min(free_disc, obs.est_shipping_vnd)
    elif obs.est_shipping_vnd == 0:
        free_disc = 0

    shipping_net = max(0, obs.est_shipping_vnd - free_disc)
    effective_public = max(0, after_shop - plat_disc + shipping_net)

    # Layer 3: Personal Live/Video platform voucher (replaces public platform voucher if larger)
    # plus best non-trade-in conditional payment/member discount.
    personal_plat_disc, personal_v = _best_voucher(
        obs.public_vouchers,
        {VoucherScope.PERSONAL_LIVE_VIDEO, VoucherScope.PLATFORM_PUBLIC},
        after_shop,
    )
    extra_from_personal_plat = max(0, personal_plat_disc - plat_disc)

    has_trade_in = any(offer.kind == "trade_in" for offer in obs.conditional_offers)
    cash_offers = [o for o in obs.conditional_offers if o.kind != "trade_in"]
    best_cash_offer = max(cash_offers, key=lambda o: o.estimated_discount_vnd, default=None)
    cash_offer_disc = best_cash_offer.estimated_discount_vnd if best_cash_offer else 0

    extra_conditional = extra_from_personal_plat + cash_offer_disc
    conditional_price = max(0, effective_public - extra_conditional)

    applied_cond_label = None
    if best_cash_offer and cash_offer_disc > 0:
        applied_cond_label = best_cash_offer.title
    elif personal_v and extra_from_personal_plat > 0:
        applied_cond_label = personal_v.title

    unit_eff = round(effective_public / obs.pack_quantity)

    return PriceBreakdown(
        original_price_vnd=original,
        selling_price_vnd=selling,
        effective_public_price_vnd=effective_public,
        conditional_promo_price_vnd=conditional_price,
        unit_effective_price_vnd=unit_eff,
        shop_voucher_vnd=shop_disc,
        platform_public_voucher_vnd=plat_disc,
        est_shipping_vnd=obs.est_shipping_vnd,
        freeship_voucher_vnd=free_disc,
        personal_extra_discount_vnd=extra_conditional,
        has_trade_in_promo=has_trade_in,
        applied_shop_voucher=shop_v.title if shop_v else None,
        applied_platform_voucher=plat_v.title if plat_v else None,
        applied_conditional_offer=applied_cond_label,
    )
