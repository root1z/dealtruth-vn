export type VerdictType =
  | "GENUINE_DEEP_DEAL"
  | "GENUINE_MODEST_DEAL"
  | "NO_REAL_DISCOUNT"
  | "FAKE_DISCOUNT_PUMP_AND_DROP"
  | "OVERPRICED_VS_HISTORY"
  | "INSUFFICIENT_HISTORY";

export interface WatchlistItem {
  sku_id: number;
  listing_id: number;
  canonical_slug: string | null;
  category: string;
  platform: string;
  title: string;
  sku_name: string;
  shop_name: string;
  is_official_mall: boolean;
  url: string;
  thumbnail_url?: string;
  affiliate_url?: string;
  poll_mode: string;
  last_updated_at: string | null;
  target_price_vnd: number | null;
  effective_public_price_vnd: number | null;
  selling_price_vnd: number | null;
  original_price_vnd: number | null;
  conditional_promo_price_vnd: number | null;
  old_normal_price_vnd: number | null;
  min_30d_price_vnd: number | null;
  min_90d_price_vnd: number | null;
  delta_vs_old_vnd: number | null;
  delta_vs_old_pct: number | null;
  verdict: VerdictType;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  traps: string[];
  summary_vi: string;
  clean_observed_days?: number;
  peer_count?: number;
  peer_min_price_vnd?: number | null;
  peer_min_shop?: string | null;
}

export interface SeriesPoint {
  timestamp: string;
  valid_to: string;
  original_price_vnd: number;
  selling_price_vnd: number;
  effective_public_price_vnd: number;
  conditional_promo_price_vnd: number;
  unit_effective_price_vnd: number;
  shop_voucher_vnd: number;
  platform_public_voucher_vnd: number;
  gift_summary: string;
  source_type: string;
  source_confidence: number;
  is_campaign_day: boolean;
}

export interface DealAnalysis {
  verdict: VerdictType;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  delta_vs_old_vnd: number | null;
  delta_vs_old_pct: number | null;
  delta_vs_min90_vnd: number | null;
  delta_vs_min90_pct: number | null;
  shop_drop_vnd: number | null;
  voucher_gain_vnd: number | null;
  is_at_90d_low: boolean;
  gift_or_bundle_changed: boolean;
  pre_sale_peak_vnd: number | null;
  summary_vi: string;
  details_vi: string[];
  current_breakdown: {
    original_price_vnd: number;
    selling_price_vnd: number;
    effective_public_price_vnd: number;
    conditional_promo_price_vnd: number;
    unit_effective_price_vnd: number;
    shop_voucher_vnd: number;
    platform_public_voucher_vnd: number;
    est_shipping_vnd: number;
    freeship_voucher_vnd: number;
    personal_extra_discount_vnd: number;
    has_trade_in_promo: boolean;
    applied_shop_voucher: string | null;
    applied_platform_voucher: string | null;
    applied_conditional_offer: string | null;
  };
  baseline: {
    old_normal_price_vnd: number;
    old_normal_unit_price_vnd: number;
    mode_price_vnd: number;
    median_price_vnd: number;
    mode_dominant: boolean;
    mode_share: number;
    min_30d_price_vnd: number | null;
    min_90d_price_vnd: number | null;
    clean_observed_days: number;
    total_observed_days: number;
    backfill_share: number;
    window_mode: string;
  } | null;
  traps: Array<{ code: string; severity: string; message: string }>;
  cross_shop: {
    peer_count: number;
    median_peer_price_vnd: number | null;
    min_peer_price_vnd: number | null;
    min_peer_shop: string | null;
    spread_vs_median_pct: number | null;
    is_cross_shop_overpriced: boolean;
  };
}

export interface ProductSpecItem {
  label: string;
  value: string;
}

export interface CrossShopQuote {
  platform: string;
  shop_name: string;
  is_official_mall: boolean;
  effective_public_price_vnd: number;
  selling_price_vnd: number;
  observed_at: string;
  url: string;
  affiliate_url?: string;
}

export interface SkuDeepDive {
  sku_info: {
    sku_id: number;
    listing_id: number;
    canonical_slug: string | null;
    platform: string;
    title: string;
    sku_name: string;
    shop_name: string;
    is_official_mall: boolean;
    url: string;
    thumbnail_url?: string;
    description?: string;
    specs?: ProductSpecItem[];
    affiliate_url?: string;
    poll_mode: string;
    pack_quantity: number;
    unit_label: string;
    target_price_vnd: number | null;
  };
  analysis: DealAnalysis | null;
  series: SeriesPoint[];
  cross_shop_quotes: CrossShopQuote[];
}

export interface BenchmarkReport {
  total_cases: number;
  accuracy: number;
  macro_f1: number;
  t2_pump_and_drop_recall: number;
  mape_full_history_pct: number;
  mape_cold_start_pct: number;
  acceptance_gates: {
    macro_f1_ge_0_90: boolean;
    t2_recall_ge_0_95: boolean;
    mape_full_le_3_pct: boolean;
    mape_cold_le_5_pct: boolean;
  };
  per_class: Record<string, { support: number; precision: number; recall: number; f1: number }>;
  confusion_matrix: Record<string, Record<string, number>>;
  trap_metrics: Record<string, { tp: number; fp: number; fn: number; precision: number; recall: number }>;
  seed_watchlist: {
    groups: number;
    total_listings: number;
    by_category: Record<string, number>;
    by_platform: Record<string, number>;
  };
}

export interface MatchedVoucherHint {
  code: string;
  scope: string;
  shop_name: string;
  discount_vnd: number;
  min_spend_vnd: number;
  missing_vnd: number;
  label: string;
  aff_link: string;
  end_time: string;
}

export interface DiscoveredProduct {
  platform: string;
  platform_item_id: string;
  title: string;
  url: string;
  affiliate_url?: string;
  shop_name: string;
  is_official_mall: boolean;
  selling_price_vnd: number;
  original_price_vnd: number;
  discount_rate_pct: number;
  rating_average: number;
  quantity_sold: number;
  thumbnail_url: string;
  category: string;
  already_tracked: boolean;
  promo_badges: string[];
  voucher_discount_vnd: number;
  effective_price_vnd: number;
  has_freeship: boolean;
  pack_quantity: number;
  unit_label: string;
  unit_price_vnd: number | null;
  matched_vouchers: MatchedVoucherHint[];
}

export interface PlatformCompareSummary {
  platform: string;
  label: string;
  status: string;
  count: number;
  min_price_vnd: number | null;
  median_price_vnd: number | null;
  freeship_count: number;
  mall_count: number;
  vault_voucher_count: number;
  search_url: string;
  note_vi: string;
}

export interface LiveCompareResponse {
  query: string;
  inferred_category: string;
  crawled_at: string;
  total_items: number;
  cheapest_item: DiscoveredProduct | null;
  platform_summaries: PlatformCompareSummary[];
  items: DiscoveredProduct[];
  bridge_vouchers?: MatchedVoucherHint[];
}

export interface CompareTrackItemPayload {
  platform: string;
  platform_item_id: string;
  title: string;
  url: string;
  thumbnail_url?: string;
  affiliate_url?: string;
  shop_name: string;
  is_official_mall: boolean;
  selling_price_vnd: number;
  original_price_vnd: number;
  voucher_discount_vnd: number;
  promo_badges: string[];
  pack_quantity: number;
  unit_label: string;
  category: string;
  canonical_slug?: string;
}

export interface CompareTrackResponse {
  status: string;
  saved_count: number;
  canonical_slug: string | null;
  sku_ids: number[];
}

export interface WatchlistFromUrlResult {
  item: WatchlistItem;
  fetch_status: string;
  fetch_message: string;
}

export interface PollStats {
  polled: number;
  ok: number;
  waf_handoff: number;
  errors: number;
  alerts_sent: number;
}

export interface SkuPollResult {
  status: string;
  sku_id: number;
  selling_price_vnd: number | null;
  effective_public_price_vnd: number | null;
  original_price_vnd: number | null;
  observed_at: string | null;
  message: string;
}

export interface SeedLiveResult {
  status: string;
  demo_removed: number;
  listings_fetched: number;
  skus_saved: number;
  errors: string[];
}

export interface VoucherOfferItem {
  id: number;
  external_id: string;
  source: string;
  platform: string;
  scope: string;
  shop_name: string;
  coupon_code: string;
  title: string;
  description: string;
  discount_type: string;
  discount_value: number;
  max_discount_vnd: number | null;
  min_spend_vnd: number;
  category_hint: string;
  link: string;
  aff_link: string;
  start_time: string;
  end_time: string;
  synced_at: string;
}

export interface VoucherVaultResponse {
  total_active: number;
  by_platform: Record<string, number>;
  last_synced_at: string | null;
  accesstrade_configured: boolean;
  items: VoucherOfferItem[];
}

export interface VoucherSyncResponse {
  status: string;
  fetched: number;
  inserted: number;
  updated: number;
  by_platform: Record<string, number>;
  errors: string[];
}

export interface VoucherImportTextResponse {
  status: string;
  parsed_count: number;
  inserted: number;
  updated: number;
  items: VoucherOfferItem[];
}

export interface ApprovedCampaignItem {
  campaign_id: string;
  merchant: string;
  platform: string;
  name: string;
  domain: string;
  approval: string;
  synced_at: string;
}

export interface PlatformReadinessItem {
  platform: string;
  label: string;
  approved: boolean;
  campaign_id: string;
  campaign_name: string;
  status_vi: string;
  register_url: string;
}

export interface AffiliateClickItem {
  id: number;
  click_code: string;
  platform: string;
  source_channel: string;
  experiment_group: string;
  is_golden_hour: boolean;
  title: string;
  target_url: string;
  affiliate_url: string;
  short_link: string;
  tracked_go_path: string;
  tracking_mode: string;
  voucher_code: string;
  utm_campaign: string;
  click_count: number;
  created_at: string;
  last_clicked_at: string | null;
}

export interface ExperimentClickStatsItem {
  experiment_group: string;
  links_count: number;
  click_count: number;
  golden_hour_clicks: number;
  regular_clicks: number;
}

export interface Opp05OfferItem {
  campaign_id: string;
  merchant: string;
  kind: string;
  title_vi: string;
  benefit_vi: string;
  compliance_note_vi: string;
  est_user_saving_vnd: number;
  affiliate_url: string;
  click_code: string;
  tracked_go_path: string;
  click_count: number;
}

export interface Opp04SeedResponse {
  status: string;
  attempted: number;
  saved: number;
  opp05_links_ready: number;
  errors: string[];
}

export interface AffiliateSummaryResponse {
  accesstrade_configured: boolean;
  pub_id_configured: boolean;
  pub_id_masked: string;
  telegram_bot_configured: boolean;
  telegram_channel_configured: boolean;
  telegram_auto_broadcast: boolean;
  public_base_url?: string;
  fixed_domain_configured?: boolean;
  shopee_direct_configured?: boolean;
  opp05_offers?: Opp05OfferItem[];
  approved_campaigns: ApprovedCampaignItem[];
  platform_readiness: PlatformReadinessItem[];
  total_links: number;
  total_clicks: number;
  clicks_by_platform: Record<string, number>;
  clicks_by_channel: Record<string, number>;
  clicks_by_experiment: ExperimentClickStatsItem[];
  recent_links: AffiliateClickItem[];
}

export interface AffiliateCampaignSyncResponse {
  status: string;
  total_approved: number;
  inserted: number;
  updated: number;
  pub_id_masked: string;
  campaigns: ApprovedCampaignItem[];
}

export interface InlineKeyboardButton {
  text: string;
  url: string;
}

export interface AffiliateConvertRequest {
  url: string;
  title?: string;
  shop_name?: string;
  price_vnd?: number;
  thumbnail_url?: string;
  source_channel?: string;
  utm_campaign?: string;
  experiment_group?: string;
  create_short_link?: boolean;
}

export interface AffiliateConvertResponse {
  platform: string;
  resolved_url: string;
  thumbnail_url?: string;
  title: string;
  shop_name: string;
  selling_price_vnd: number | null;
  original_price_vnd: number | null;
  voucher_discount_vnd: number;
  effective_price_vnd: number | null;
  affiliate_url: string;
  short_link: string;
  click_code: string;
  tracked_go_path: string;
  tracking_mode: string;
  experiment_group: string;
  campaign_approved: boolean;
  warning_vi: string;
  matched_vouchers: MatchedVoucherHint[];
  post_template_telegram: string;
  post_template_facebook: string;
  post_html_telegram?: string;
  card_image_data_url?: string;
  inline_buttons?: InlineKeyboardButton[][];
}

export interface BroadcastPreviewResponse {
  message_text: string;
  html_caption?: string;
  card_image_data_url?: string;
  inline_buttons?: InlineKeyboardButton[][];
  experiment_group?: string;
  voucher_count: number;
  deal_count: number;
}

export interface BroadcastSendResponse {
  status: string;
  sent: boolean;
  detail: string;
}

export interface AffiliateOrderItem {
  order_id: string;
  merchant: string;
  status: string;
  billing_vnd: number;
  pub_commission_vnd: number;
  utm_source: string;
  utm_campaign: string;
  utm_content?: string;
  sales_time: string;
}

export interface ExperimentEpcItem {
  experiment_group: string;
  links_count: number;
  clicks: number;
  total_orders: number;
  approved_orders: number;
  pending_orders: number;
  rejected_orders: number;
  approved_commission_vnd: number;
  pending_commission_vnd: number;
  approved_epc_vnd: number;
  projected_epc_vnd: number;
  effective_cvr_pct: number;
  approval_rate_pct: number;
}

export interface EpcSummary {
  total_clicks: number;
  approved_epc_vnd: number;
  projected_epc_vnd: number;
  effective_cvr_pct: number;
  approval_rate_pct: number;
  gate_verdict: string;
  gate_rationale_vi: string;
}

export interface AffiliateOrdersResponse {
  days: number;
  total_orders: number;
  approved_orders: number;
  pending_orders: number;
  rejected_orders: number;
  total_gmv_vnd: number;
  approved_commission_vnd: number;
  pending_commission_vnd: number;
  by_source: Record<string, number>;
  epc_summary: EpcSummary;
  by_experiment: ExperimentEpcItem[];
  recent_orders: AffiliateOrderItem[];
}

export interface EconomicsScenarioRow {
  niche_id: string;
  niche_label_vi: string;
  scenario: string;
  aov_vnd: number;
  commission_rate: number;
  commission_cap_vnd: number | null;
  cpa_payout_vnd: number | null;
  gross_comm_per_order_vnd: number;
  cap_hit: boolean;
  effective_cvr_pct: number;
  net_epc_vnd: number;
  clicks_daily_5m: number | null;
  clicks_daily_10m: number | null;
  clicks_daily_30m: number | null;
  net_profit_at_300_clicks_day_vnd: number;
}

export interface AffiliateViabilityReport {
  live_audit: {
    listings_by_platform: Record<string, number>;
    total_listings: number;
    active_vouchers_by_platform: Record<string, number>;
    total_vouchers: number;
    approved_platforms: string[];
    approved_campaigns_total: number;
    missing_major_platforms: string[];
    has_major_marketplace_approved: boolean;
    cellphones_cps_approved?: boolean;
    shopee_direct_approved?: boolean;
    tiktok_web_only_approved?: boolean;
    tiktok_native_cart_ready?: boolean;
    shopee_tiktok_tracked_share_pct: number;
    total_links: number;
    total_clicks: number;
    clicks_by_experiment: ExperimentClickStatsItem[];
  };
  economics: {
    assumptions: {
      pit_tax_rate_pct: number;
      fixed_monthly_cost_vnd: number;
      monthly_targets_vnd: number[];
    };
    niches: Array<{
      niche_id: string;
      niche_label_vi: string;
      scenarios: Record<string, EconomicsScenarioRow>;
    }>;
    cap_impact: {
      order_value_vnd: number;
      nominal_rate_pct: number;
      shopee_base_cap_vnd: number;
      capped_commission_vnd: number;
      uncapped_commission_vnd: number;
      lost_commission_vnd: number;
      commission_loss_pct: number;
      effective_capped_rate_pct: number;
    };
    sensitivity_grid: Array<{
      cvr_multiplier: number;
      raw_cvr_pct: number;
      attribution_retention_pct: number;
      effective_cvr_pct: number;
      net_epc_vnd: number;
      clicks_daily_10m: number | null;
    }>;
    vn_market_context: Record<string, unknown>;
  };
  competitors: Array<{
    id: string;
    name: string;
    model_type: string;
    primary_traffic: string;
    monetization: string;
    strengths: string[];
    weaknesses_and_risks: string[];
    dealtruth_differentiation: string;
  }>;
  hypotheses: Array<{
    id: string;
    title: string;
    hypothesis: string;
    metric: string;
    falsification: string;
  }>;
  experiment_groups: Array<{
    id: string;
    label_vi: string;
    description: string;
  }>;
  gate_thresholds: Record<string, number>;
}

export interface UrlResolveResponse {
  input_url: string;
  resolved_url: string;
  clean_url: string;
  platform: string;
  platform_label: string;
  shop_id: string;
  item_id: string;
  platform_item_id: string;
  resolution_status:
    | "matched_watchlist"
    | "fetched_live"
    | "resolved_slug_only"
    | "resolved_id_only"
    | string;
  matched_sku_id: number | null;
  title: string;
  shop_name: string;
  thumbnail_url: string;
  selling_price_vnd: number | null;
  original_price_vnd: number | null;
  voucher_discount_vnd: number;
  effective_price_vnd: number | null;
  affiliate_url: string;
  suggested_query: string;
  note_vi: string;
  matched_vouchers: MatchedVoucherHint[];
}

