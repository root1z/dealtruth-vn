export type PlatformName =
  | "shopee"
  | "lazada"
  | "tiktok_shop"
  | "tiki"
  | "tgdd"
  | "cellphones"
  | "fptshop";

export interface VoucherInput {
  code: string;
  title: string;
  scope: "shop_public" | "platform_public" | "freeship_public" | "personal_live_video";
  discount_type: "fixed_vnd" | "percent";
  discount_value: number;
  max_discount_vnd?: number | null;
  min_spend_vnd: number;
}

export interface ConditionalOfferInput {
  title: string;
  kind: "trade_in" | "bank_card" | "ewallet" | "installment" | "member_tier" | "personal_voucher";
  estimated_discount_vnd: number;
}

export interface SnapshotPayload {
  platform: PlatformName;
  platform_item_id: string;
  platform_sku_id: string;
  sku_name: string;
  title: string;
  url: string;
  shop_id: string;
  shop_name: string;
  is_official_mall: boolean;
  pack_quantity: number;
  unit_label: string;
  original_price_vnd: number;
  selling_price_vnd: number;
  public_vouchers: VoucherInput[];
  conditional_offers: ConditionalOfferInput[];
  est_shipping_vnd: number;
  gifts: string[];
  stock_status: string;
  observed_at: string;
  peer_selling_prices: number[];
}

export interface DealAnalysisSummary {
  verdict: string;
  confidence: string;
  delta_vs_old_vnd: number | null;
  delta_vs_old_pct: number | null;
  is_at_90d_low: boolean;
  gift_or_bundle_changed: boolean;
  summary_vi: string;
  current_breakdown: {
    effective_public_price_vnd: number;
    selling_price_vnd: number;
    conditional_promo_price_vnd: number;
  };
  baseline: {
    old_normal_price_vnd: number;
    min_30d_price_vnd: number | null;
    min_90d_price_vnd: number | null;
  } | null;
  traps: Array<{ code: string; severity: string; message: string }>;
}

export interface IngestResponse {
  listing_id: number;
  sku_id: number;
  interval_id: number;
  analysis: DealAnalysisSummary;
  alert_sent: boolean;
}

export interface ExtensionConfig {
  apiBaseUrl: string;
  ingestToken: string;
  autoCapture: boolean;
  uiTheme?: "paper" | "night";
}

export interface ForceExtractResponse {
  ok: boolean;
  payload: SnapshotPayload | null;
  data?: IngestResponse;
  error?: string;
}

export interface DeadLetterPayload {
  platform: string;
  url: string;
  error_reason: string;
  title?: string;
  raw_snippet?: string;
}
