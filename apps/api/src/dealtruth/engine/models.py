"""Domain models for 3-layer pricing, dual-anchor baselines, and trap detection."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Platform(StrEnum):
    SHOPEE = "shopee"
    LAZADA = "lazada"
    TIKTOK_SHOP = "tiktok_shop"
    TIKI = "tiki"
    TGDD = "tgdd"
    CELLPHONES = "cellphones"
    FPTSHOP = "fptshop"


class SourceType(StrEnum):
    EXTENSION_CAPTURE = "extension_capture"
    WORKER_API = "worker_api"
    WORKER_HTML = "worker_html"
    BACKFILL_IMPORT = "backfill_import"


class VoucherScope(StrEnum):
    SHOP_PUBLIC = "shop_public"
    PLATFORM_PUBLIC = "platform_public"
    FREESHIP_PUBLIC = "freeship_public"
    PERSONAL_LIVE_VIDEO = "personal_live_video"
    CONDITIONAL_PAYMENT = "conditional_payment"


class VoucherItem(BaseModel):
    """Single voucher or coupon available at snapshot time."""

    code: str = ""
    title: str
    scope: VoucherScope
    discount_type: str = Field(default="fixed_vnd", pattern="^(fixed_vnd|percent)$")
    discount_value: float = Field(ge=0.0)
    max_discount_vnd: int | None = Field(default=None, ge=0)
    min_spend_vnd: int = Field(default=0, ge=0)


class ConditionalOffer(BaseModel):
    """Payment, trade-in, or member-tier promo separated from public baseline."""

    title: str
    kind: str = Field(
        default="bank_card",
        pattern="^(trade_in|bank_card|ewallet|installment|member_tier|personal_voucher)$",
    )
    estimated_discount_vnd: int = Field(default=0, ge=0)


class PriceBreakdown(BaseModel):
    """3-layer price decomposition for a single SKU observation."""

    original_price_vnd: int = Field(ge=0)
    selling_price_vnd: int = Field(ge=0)
    effective_public_price_vnd: int = Field(ge=0)
    conditional_promo_price_vnd: int = Field(ge=0)
    unit_effective_price_vnd: int = Field(ge=0)
    shop_voucher_vnd: int = Field(default=0, ge=0)
    platform_public_voucher_vnd: int = Field(default=0, ge=0)
    est_shipping_vnd: int = Field(default=0, ge=0)
    freeship_voucher_vnd: int = Field(default=0, ge=0)
    personal_extra_discount_vnd: int = Field(default=0, ge=0)
    has_trade_in_promo: bool = False
    applied_shop_voucher: str | None = None
    applied_platform_voucher: str | None = None
    applied_conditional_offer: str | None = None


class PriceObservation(BaseModel):
    """Single SKU observation or state interval."""

    valid_from: datetime
    valid_to: datetime | None = None
    original_price_vnd: int = Field(ge=0)
    selling_price_vnd: int = Field(ge=0)
    public_vouchers: list[VoucherItem] = Field(default_factory=list)
    conditional_offers: list[ConditionalOffer] = Field(default_factory=list)
    est_shipping_vnd: int = Field(default=0, ge=0)
    pack_quantity: float = Field(default=1.0, gt=0.0)
    unit_label: str = Field(default="sản phẩm")
    gifts: list[str] = Field(default_factory=list)
    gift_signature: str | None = None
    stock_status: str = Field(default="in_stock")
    source_type: SourceType = SourceType.EXTENSION_CAPTURE
    source_confidence: float | None = Field(default=None, ge=0.1, le=1.0)
    # Optional precomputed values when loading stored rows directly
    effective_public_price_vnd: int | None = Field(default=None, ge=0)
    conditional_promo_price_vnd: int | None = Field(default=None, ge=0)
    shop_voucher_vnd: int | None = Field(default=None, ge=0)
    platform_public_voucher_vnd: int | None = Field(default=None, ge=0)
    freeship_voucher_vnd: int | None = Field(default=None, ge=0)


class TrapCode(StrEnum):
    T1_MSRP_INFLATION = "T1_MSRP_INFLATION"
    T2_PUMP_AND_DROP = "T2_PUMP_AND_DROP"
    T3_VOUCHER_OFFSET = "T3_VOUCHER_OFFSET"
    T4_BAIT_SKU_DRIFT = "T4_BAIT_SKU_DRIFT"
    T5_CONDITIONAL_MASK = "T5_CONDITIONAL_MASK"


class TrapSignal(BaseModel):
    code: TrapCode
    severity: str = Field(pattern="^(info|warning|critical)$")
    message: str


class DealVerdict(StrEnum):
    GENUINE_DEEP_DEAL = "GENUINE_DEEP_DEAL"
    GENUINE_MODEST_DEAL = "GENUINE_MODEST_DEAL"
    NO_REAL_DISCOUNT = "NO_REAL_DISCOUNT"
    FAKE_DISCOUNT_PUMP_AND_DROP = "FAKE_DISCOUNT_PUMP_AND_DROP"
    OVERPRICED_VS_HISTORY = "OVERPRICED_VS_HISTORY"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"


class ConfidenceLevel(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class BaselineStats(BaseModel):
    """Dual-Anchor baseline statistics computed over clean historical window."""

    old_normal_price_vnd: int = Field(ge=0)
    old_normal_unit_price_vnd: int = Field(ge=0)
    old_normal_selling_price_vnd: int = Field(ge=0)
    old_normal_net_voucher_vnd: int = Field(ge=0)
    mode_price_vnd: int = Field(ge=0)
    median_price_vnd: int = Field(ge=0)
    mode_dominant: bool
    mode_share: float = Field(ge=0.0, le=1.0)
    min_30d_price_vnd: int | None = Field(default=None, ge=0)
    min_90d_price_vnd: int | None = Field(default=None, ge=0)
    min_90d_unit_price_vnd: int | None = Field(default=None, ge=0)
    dominant_pack_quantity: float = Field(default=1.0, gt=0.0)
    dominant_gift_signature: str = "none"
    clean_observed_days: float = Field(ge=0.0)
    total_observed_days: float = Field(ge=0.0)
    backfill_share: float = Field(ge=0.0, le=1.0)
    window_mode: str


class CrossShopQuote(BaseModel):
    """Price quote from another shop/retailer for the same canonical product."""

    platform: Platform
    shop_name: str
    is_official_mall: bool = False
    effective_public_price_vnd: int = Field(ge=0)
    selling_price_vnd: int = Field(ge=0)
    observed_at: datetime
    url: str = ""
    affiliate_url: str = ""


class CrossShopSummary(BaseModel):
    peer_count: int = 0
    median_peer_price_vnd: int | None = None
    min_peer_price_vnd: int | None = None
    min_peer_shop: str | None = None
    spread_vs_median_pct: float | None = None
    is_cross_shop_overpriced: bool = False


class DealAnalysisResult(BaseModel):
    """Complete output answering whether a deal is genuine and delta vs old price."""

    verdict: DealVerdict
    confidence: ConfidenceLevel
    current_breakdown: PriceBreakdown
    baseline: BaselineStats | None = None
    delta_vs_old_vnd: int | None = None
    delta_vs_old_pct: float | None = None
    delta_vs_min90_vnd: int | None = None
    delta_vs_min90_pct: float | None = None
    shop_drop_vnd: int | None = None
    voucher_gain_vnd: int | None = None
    is_at_90d_low: bool = False
    gift_or_bundle_changed: bool = False
    pre_sale_peak_vnd: int | None = None
    traps: list[TrapSignal] = Field(default_factory=list)
    cross_shop: CrossShopSummary = Field(default_factory=CrossShopSummary)
    summary_vi: str
    details_vi: list[str] = Field(default_factory=list)
