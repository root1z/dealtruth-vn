"""Pydantic request and response schemas for DealTruth VN API."""

from datetime import datetime

from pydantic import BaseModel, Field

from dealtruth.engine.models import (
    ConditionalOffer,
    ConfidenceLevel,
    CrossShopQuote,
    DealAnalysisResult,
    DealVerdict,
    Platform,
    TrapCode,
    VoucherItem,
)


class SnapshotIngestRequest(BaseModel):
    platform: Platform
    platform_item_id: str = Field(min_length=1, max_length=128)
    platform_sku_id: str = Field(default="default", min_length=1, max_length=128)
    sku_name: str = Field(default="Mặc định", max_length=255)
    title: str = Field(min_length=1, max_length=512)
    url: str = Field(min_length=1, max_length=1024)
    shop_id: str = Field(default="", max_length=128)
    shop_name: str = Field(default="", max_length=255)
    is_official_mall: bool = False
    canonical_slug: str | None = Field(default=None, max_length=128)
    category: str = Field(default="tech_appliance", pattern="^(tech_appliance|cosmetics_fmcg)$")
    attributes_json: dict = Field(default_factory=dict)
    pack_quantity: float = Field(default=1.0, gt=0.0)
    unit_label: str = Field(default="sản phẩm", max_length=64)
    original_price_vnd: int = Field(ge=0)
    selling_price_vnd: int = Field(gt=0)
    public_vouchers: list[VoucherItem] = Field(default_factory=list)
    conditional_offers: list[ConditionalOffer] = Field(default_factory=list)
    est_shipping_vnd: int = Field(default=0, ge=0)
    gifts: list[str] = Field(default_factory=list)
    stock_status: str = Field(default="in_stock", max_length=32)
    observed_at: datetime | None = None
    peer_selling_prices: list[int] = Field(default_factory=list)
    target_price_vnd: int | None = Field(default=None, gt=0)


class SnapshotIngestResponse(BaseModel):
    listing_id: int
    sku_id: int
    interval_id: int
    analysis: DealAnalysisResult
    alert_sent: bool = False


class BackfillImportRequest(BaseModel):
    sku_id: int
    records: list[dict] = Field(default_factory=list)
    csv_text: str | None = None
    expand_step_series: bool = True


class BackfillImportResponse(BaseModel):
    sku_id: int
    imported_count: int
    analysis: DealAnalysisResult | None = None


class WatchlistCreateRequest(BaseModel):
    platform: Platform
    platform_item_id: str = Field(min_length=1, max_length=128)
    platform_sku_id: str = Field(default="default", min_length=1, max_length=128)
    sku_name: str = Field(default="Mặc định", max_length=255)
    title: str = Field(min_length=1, max_length=512)
    url: str = Field(min_length=1, max_length=1024)
    shop_name: str = Field(default="", max_length=255)
    is_official_mall: bool = False
    canonical_slug: str | None = None
    brand: str = Field(default="Generic", max_length=100)
    model_code: str = Field(default="UNKNOWN", max_length=100)
    category: str = Field(default="tech_appliance", pattern="^(tech_appliance|cosmetics_fmcg)$")
    pack_quantity: float = Field(default=1.0, gt=0.0)
    unit_label: str = Field(default="sản phẩm", max_length=64)
    target_price_vnd: int | None = Field(default=None, gt=0)
    alert_min_discount_pct: float = Field(default=8.0, ge=1.0, le=90.0)


class WatchlistItemSummary(BaseModel):
    sku_id: int
    listing_id: int
    canonical_slug: str | None = None
    category: str
    platform: Platform
    title: str
    sku_name: str
    shop_name: str
    is_official_mall: bool
    url: str
    thumbnail_url: str = ""
    affiliate_url: str = ""
    poll_mode: str
    last_updated_at: datetime | None = None
    target_price_vnd: int | None = None
    effective_public_price_vnd: int | None = None
    selling_price_vnd: int | None = None
    original_price_vnd: int | None = None
    conditional_promo_price_vnd: int | None = None
    old_normal_price_vnd: int | None = None
    min_30d_price_vnd: int | None = None
    min_90d_price_vnd: int | None = None
    delta_vs_old_vnd: int | None = None
    delta_vs_old_pct: float | None = None
    verdict: DealVerdict = DealVerdict.INSUFFICIENT_HISTORY
    confidence: ConfidenceLevel = ConfidenceLevel.LOW
    traps: list[TrapCode] = Field(default_factory=list)
    summary_vi: str = ""
    clean_observed_days: int = 1
    peer_count: int = 0
    peer_min_price_vnd: int | None = None
    peer_min_shop: str | None = None


class SeriesPoint(BaseModel):
    timestamp: datetime
    valid_to: datetime
    original_price_vnd: int
    selling_price_vnd: int
    effective_public_price_vnd: int
    conditional_promo_price_vnd: int
    unit_effective_price_vnd: int
    shop_voucher_vnd: int
    platform_public_voucher_vnd: int
    gift_summary: str
    source_type: str
    source_confidence: float
    is_campaign_day: bool


class ProductSpecItem(BaseModel):
    label: str
    value: str


class SkuInfoDetail(BaseModel):
    sku_id: int
    listing_id: int
    canonical_slug: str | None = None
    platform: Platform
    title: str
    sku_name: str
    shop_name: str
    is_official_mall: bool
    url: str
    thumbnail_url: str = ""
    description: str = ""
    specs: list[ProductSpecItem] = Field(default_factory=list)
    affiliate_url: str = ""
    poll_mode: str
    pack_quantity: float
    unit_label: str
    target_price_vnd: int | None = None


class SkuDeepDiveResponse(BaseModel):
    sku_info: SkuInfoDetail
    analysis: DealAnalysisResult | None = None
    series: list[SeriesPoint]
    cross_shop_quotes: list[CrossShopQuote]


class ExtensionPendingItem(BaseModel):
    sku_id: int
    platform: Platform
    title: str
    url: str
    poll_mode: str
    last_confirmed_at: datetime | None = None


class MatchedVoucherHint(BaseModel):
    code: str = ""
    scope: str = "shop_public"
    shop_name: str = ""
    discount_vnd: int = 0
    min_spend_vnd: int = 0
    missing_vnd: int = 0
    label: str = ""
    aff_link: str = ""
    end_time: str = ""


class DiscoveredProductItem(BaseModel):
    platform: Platform
    platform_item_id: str
    title: str
    url: str
    affiliate_url: str = ""
    shop_name: str
    is_official_mall: bool
    selling_price_vnd: int
    original_price_vnd: int
    discount_rate_pct: int
    rating_average: float
    quantity_sold: int
    thumbnail_url: str = ""
    category: str = "tech_appliance"
    already_tracked: bool = False
    promo_badges: list[str] = Field(default_factory=list)
    voucher_discount_vnd: int = 0
    effective_price_vnd: int = 0
    has_freeship: bool = False
    pack_quantity: float = 1.0
    unit_label: str = "sản phẩm"
    unit_price_vnd: int | None = None
    matched_vouchers: list[MatchedVoucherHint] = Field(default_factory=list)


class PlatformCompareSummary(BaseModel):
    platform: Platform
    label: str
    status: str
    count: int = 0
    min_price_vnd: int | None = None
    median_price_vnd: int | None = None
    freeship_count: int = 0
    mall_count: int = 0
    vault_voucher_count: int = 0
    search_url: str = ""
    note_vi: str = ""


class LiveCompareResponse(BaseModel):
    query: str
    inferred_category: str
    crawled_at: datetime
    total_items: int
    cheapest_item: DiscoveredProductItem | None = None
    platform_summaries: list[PlatformCompareSummary]
    items: list[DiscoveredProductItem]
    bridge_vouchers: list[MatchedVoucherHint] = Field(default_factory=list)


class CompareTrackItemInput(BaseModel):
    platform: Platform
    platform_item_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    url: str = Field(min_length=8, max_length=1024)
    thumbnail_url: str = Field(default="", max_length=1024)
    shop_name: str = Field(default="", max_length=255)
    is_official_mall: bool = False
    selling_price_vnd: int = Field(gt=0)
    original_price_vnd: int = Field(ge=0)
    voucher_discount_vnd: int = Field(default=0, ge=0)
    promo_badges: list[str] = Field(default_factory=list)
    pack_quantity: float = Field(default=1.0, gt=0.0)
    unit_label: str = Field(default="sản phẩm", max_length=64)
    category: str = Field(default="tech_appliance", pattern="^(tech_appliance|cosmetics_fmcg)$")
    canonical_slug: str | None = Field(default=None, max_length=128)


class CompareTrackRequest(BaseModel):
    items: list[CompareTrackItemInput] = Field(min_length=1, max_length=20)
    group_slug: str | None = Field(default=None, max_length=128)
    group_name: str | None = Field(default=None, max_length=255)
    category: str = Field(default="tech_appliance", pattern="^(tech_appliance|cosmetics_fmcg)$")


class CompareTrackResponse(BaseModel):
    status: str
    saved_count: int
    canonical_slug: str | None = None
    sku_ids: list[int]


class WatchlistFromUrlRequest(BaseModel):
    url: str = Field(min_length=8, max_length=1024)
    category: str = Field(default="tech_appliance", pattern="^(tech_appliance|cosmetics_fmcg)$")
    title: str | None = Field(default=None, max_length=512)
    canonical_slug: str | None = Field(default=None, max_length=128)
    target_price_vnd: int | None = Field(default=None, gt=0)
    fetch_now: bool = True


class WatchlistFromUrlResponse(BaseModel):
    item: WatchlistItemSummary
    fetch_status: str
    fetch_message: str = ""


class SkuPollResponse(BaseModel):
    status: str
    sku_id: int
    selling_price_vnd: int | None = None
    effective_public_price_vnd: int | None = None
    original_price_vnd: int | None = None
    observed_at: datetime | None = None
    message: str = ""


class SeedLiveRequest(BaseModel):
    clear_demo: bool = True


class SeedLiveResponse(BaseModel):
    status: str
    demo_removed: int
    listings_fetched: int
    skus_saved: int
    errors: list[str] = Field(default_factory=list)


class VoucherOfferItem(BaseModel):
    id: int
    external_id: str
    source: str
    platform: Platform
    scope: str
    shop_name: str
    coupon_code: str
    title: str
    description: str
    discount_type: str
    discount_value: float
    max_discount_vnd: int | None = None
    min_spend_vnd: int = 0
    category_hint: str = "all"
    link: str = ""
    aff_link: str = ""
    start_time: str = ""
    end_time: str = ""
    synced_at: datetime


class VoucherVaultResponse(BaseModel):
    total_active: int
    by_platform: dict[str, int]
    last_synced_at: datetime | None = None
    accesstrade_configured: bool = False
    items: list[VoucherOfferItem]


class VoucherSyncRequest(BaseModel):
    merchants: list[str] = Field(default_factory=lambda: ["tikivn", "shopee"])
    max_pages_per_merchant: int = Field(default=5, ge=1, le=20)


class VoucherSyncResponse(BaseModel):
    status: str
    fetched: int
    inserted: int
    updated: int
    by_platform: dict[str, int]
    errors: list[str] = Field(default_factory=list)


class VoucherImportTextRequest(BaseModel):
    raw_text: str = Field(min_length=6, max_length=25_000)
    default_platform: Platform = Platform.SHOPEE
    default_scope: str = Field(default="platform_public", pattern="^(platform_public|shop_public)$")
    default_category: str = Field(default="all", pattern="^(all|tech_appliance|cosmetics_fmcg)$")


class VoucherImportTextResponse(BaseModel):
    status: str
    parsed_count: int
    inserted: int
    updated: int
    items: list[VoucherOfferItem]


class ApprovedCampaignItem(BaseModel):
    campaign_id: str
    merchant: str
    platform: str
    name: str
    domain: str = ""
    approval: str = "successful"
    synced_at: datetime


class PlatformReadinessItem(BaseModel):
    platform: str
    label: str
    approved: bool
    campaign_id: str = ""
    campaign_name: str = ""
    status_vi: str = ""
    register_url: str = ""


class AffiliateClickItem(BaseModel):
    id: int
    click_code: str
    platform: str
    source_channel: str
    experiment_group: str = "organic"
    is_golden_hour: bool = False
    title: str
    target_url: str
    affiliate_url: str
    short_link: str = ""
    tracked_go_path: str
    tracking_mode: str
    voucher_code: str = ""
    utm_campaign: str = ""
    click_count: int = 0
    created_at: datetime
    last_clicked_at: datetime | None = None


class ExperimentClickStatsItem(BaseModel):
    experiment_group: str
    links_count: int = 0
    click_count: int = 0
    golden_hour_clicks: int = 0
    regular_clicks: int = 0


class AffiliateSummaryResponse(BaseModel):
    accesstrade_configured: bool
    pub_id_configured: bool
    pub_id_masked: str = ""
    telegram_bot_configured: bool = False
    telegram_channel_configured: bool = False
    telegram_auto_broadcast: bool = False
    public_base_url: str = ""
    fixed_domain_configured: bool = False
    shopee_direct_configured: bool = False
    opp05_offers: list[dict] = Field(default_factory=list)
    approved_campaigns: list[ApprovedCampaignItem] = Field(default_factory=list)
    platform_readiness: list[PlatformReadinessItem] = Field(default_factory=list)
    total_links: int = 0
    total_clicks: int = 0
    clicks_by_platform: dict[str, int] = Field(default_factory=dict)
    clicks_by_channel: dict[str, int] = Field(default_factory=dict)
    clicks_by_experiment: list[ExperimentClickStatsItem] = Field(default_factory=list)
    recent_links: list[AffiliateClickItem] = Field(default_factory=list)


class Opp04SeedResponse(BaseModel):
    status: str
    attempted: int
    saved: int
    opp05_links_ready: int
    errors: list[str] = Field(default_factory=list)


class AffiliateCampaignSyncResponse(BaseModel):
    status: str
    total_approved: int
    inserted: int
    updated: int
    pub_id_masked: str = ""
    campaigns: list[ApprovedCampaignItem] = Field(default_factory=list)


class AffiliateConvertRequest(BaseModel):
    url: str = Field(min_length=8, max_length=1536)
    title: str = Field(default="", max_length=512)
    shop_name: str = Field(default="", max_length=255)
    price_vnd: int | None = Field(default=None, gt=0)
    thumbnail_url: str = Field(default="", max_length=1024)
    source_channel: str = Field(default="link_converter", max_length=32)
    utm_campaign: str = Field(default="", max_length=128)
    experiment_group: str = Field(default="organic", max_length=64)
    create_short_link: bool = True


class AffiliateConvertResponse(BaseModel):
    platform: str
    resolved_url: str
    thumbnail_url: str = ""
    title: str
    shop_name: str
    selling_price_vnd: int | None = None
    original_price_vnd: int | None = None
    voucher_discount_vnd: int = 0
    effective_price_vnd: int | None = None
    affiliate_url: str
    short_link: str = ""
    click_code: str
    tracked_go_path: str
    tracking_mode: str
    experiment_group: str = "organic"
    campaign_approved: bool = False
    warning_vi: str = ""
    matched_vouchers: list[MatchedVoucherHint] = Field(default_factory=list)
    post_template_telegram: str = ""
    post_template_facebook: str = ""
    post_html_telegram: str = ""
    card_image_data_url: str = ""
    inline_buttons: list[list[dict]] = Field(default_factory=list)


class BroadcastPreviewRequest(BaseModel):
    platform: str = "ALL"
    voucher_limit: int = Field(default=8, ge=1, le=20)
    deal_limit: int = Field(default=5, ge=0, le=10)
    heading: str = Field(default="", max_length=200)
    experiment_group: str = Field(default="exp_audit_card", max_length=64)


class BroadcastPreviewResponse(BaseModel):
    message_text: str
    html_caption: str = ""
    card_image_data_url: str = ""
    inline_buttons: list[list[dict]] = Field(default_factory=list)
    experiment_group: str = "exp_audit_card"
    voucher_count: int
    deal_count: int


class BroadcastSendRequest(BaseModel):
    message_text: str = Field(min_length=10, max_length=4096)
    parse_mode: str | None = Field(default=None, pattern="^(HTML|Markdown|MarkdownV2)$")
    card_image_data_url: str | None = None
    inline_buttons: list[list[dict]] | None = None
    experiment_group: str = Field(default="exp_audit_card", max_length=64)


class BroadcastSendResponse(BaseModel):
    status: str
    sent: bool
    detail: str = ""


class AffiliateOrderItem(BaseModel):
    order_id: str = ""
    merchant: str = ""
    status: str = "pending"
    billing_vnd: int = 0
    pub_commission_vnd: int = 0
    utm_source: str = ""
    utm_campaign: str = ""
    utm_content: str = ""
    sales_time: str = ""


class ExperimentEpcItem(BaseModel):
    experiment_group: str
    links_count: int = 0
    clicks: int = 0
    total_orders: int = 0
    approved_orders: int = 0
    pending_orders: int = 0
    rejected_orders: int = 0
    approved_commission_vnd: int = 0
    pending_commission_vnd: int = 0
    approved_epc_vnd: float = 0.0
    projected_epc_vnd: float = 0.0
    effective_cvr_pct: float = 0.0
    approval_rate_pct: float = 0.0


class EpcSummary(BaseModel):
    total_clicks: int = 0
    approved_epc_vnd: float = 0.0
    projected_epc_vnd: float = 0.0
    effective_cvr_pct: float = 0.0
    approval_rate_pct: float = 0.0
    gate_verdict: str = "COLLECTING_DATA"
    gate_rationale_vi: str = ""


class AffiliateOrdersResponse(BaseModel):
    days: int
    total_orders: int
    approved_orders: int
    pending_orders: int
    rejected_orders: int
    total_gmv_vnd: int
    approved_commission_vnd: int
    pending_commission_vnd: int
    by_source: dict[str, int] = Field(default_factory=dict)
    epc_summary: EpcSummary = Field(default_factory=EpcSummary)
    by_experiment: list[ExperimentEpcItem] = Field(default_factory=list)
    recent_orders: list[AffiliateOrderItem] = Field(default_factory=list)


class UrlResolveRequest(BaseModel):
    url: str = Field(min_length=4, max_length=1536)


class UrlResolveResponse(BaseModel):
    input_url: str
    resolved_url: str
    clean_url: str
    platform: Platform
    platform_label: str
    shop_id: str = ""
    item_id: str = ""
    platform_item_id: str = ""
    resolution_status: str
    matched_sku_id: int | None = None
    title: str = ""
    shop_name: str = ""
    thumbnail_url: str = ""
    selling_price_vnd: int | None = None
    original_price_vnd: int | None = None
    voucher_discount_vnd: int = 0
    effective_price_vnd: int | None = None
    affiliate_url: str = ""
    suggested_query: str = ""
    note_vi: str = ""
    matched_vouchers: list[MatchedVoucherHint] = Field(default_factory=list)
