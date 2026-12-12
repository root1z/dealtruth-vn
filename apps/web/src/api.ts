import type {
  AffiliateCampaignSyncResponse,
  AffiliateConvertRequest,
  AffiliateConvertResponse,
  AffiliateOrdersResponse,
  AffiliateSummaryResponse,
  AffiliateViabilityReport,
  BenchmarkReport,
  BroadcastPreviewResponse,
  BroadcastSendResponse,
  CompareTrackItemPayload,
  CompareTrackResponse,
  DealAnalysis,
  DiscoveredProduct,
  InlineKeyboardButton,
  LiveCompareResponse,
  Opp04SeedResponse,
  PollStats,
  SeedLiveResult,
  SkuDeepDive,
  SkuPollResult,
  UrlResolveResponse,
  VoucherImportTextResponse,
  VoucherSyncResponse,
  VoucherVaultResponse,
  WatchlistFromUrlResult,
  WatchlistItem,
} from "./types";

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    const txt = await resp.text();
    let msg = txt;
    try {
      const parsed = JSON.parse(txt) as { detail?: string };
      if (parsed?.detail) msg = parsed.detail;
    } catch {
      if (/^\s*<(?:!doctype|html)\b/i.test(txt)) {
        msg = `Lỗi kết nối máy chủ/proxy (HTTP ${resp.status}). Vui lòng thử lại sau vài giây hoặc bấm Ctrl+F5 để tải lại trang.`;
      } else {
        msg = txt.trim().slice(0, 300);
      }
    }
    throw new Error(msg || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  verifyToken: (token: string) =>
    apiJson<{ status: string; authenticated: boolean }>("/api/v1/auth/verify", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  fetchWatchlist: (opts?: { signal?: AbortSignal; noStore?: boolean }) =>
    apiJson<WatchlistItem[]>("/api/v1/watchlist", {
      signal: opts?.signal,
      cache: opts?.noStore ? "no-store" : undefined,
    }),
  fetchSkuAnalysis: (skuId: number, signal?: AbortSignal) =>
    apiJson<SkuDeepDive>(`/api/v1/skus/${skuId}/analysis`, { signal }),
  fetchBenchmark: (token: string) =>
    apiJson<BenchmarkReport>("/api/v1/research/benchmark", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  fetchAffiliateViability: (token: string) =>
    apiJson<AffiliateViabilityReport>("/api/v1/research/affiliate-viability", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  fetchDigestPreview: (token: string) =>
    apiJson<{ digest_text: string; count: number }>("/api/v1/alerts/digest-preview", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  discoverSearch: (q: string, category: string = "tech_appliance", limit: number = 12) => {
    const params = new URLSearchParams({ q, category, limit: String(limit) });
    return apiJson<DiscoveredProduct[]>(`/api/v1/discover/search?${params.toString()}`);
  },

  resolveUrl: (url: string) =>
    apiJson<UrlResolveResponse>("/api/v1/discover/resolve-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),
  compareLive: (
    q: string,
    platforms: string[],
    limitPerPlatform: number = 8,
    category: string = "auto"
  ) => {
    const params = new URLSearchParams({
      q,
      platforms: platforms.join(","),
      limit_per_platform: String(limitPerPlatform),
      category,
    });
    return apiJson<LiveCompareResponse>(`/api/v1/compare/live?${params.toString()}`);
  },
  trackCompareItems: (
    token: string,
    body: {
      items: CompareTrackItemPayload[];
      group_slug?: string;
      group_name?: string;
      category: string;
    }
  ) =>
    apiJson<CompareTrackResponse>("/api/v1/compare/track", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  addFromUrl: (
    token: string,
    body: {
      url: string;
      category: string;
      title?: string;
      canonical_slug?: string;
      target_price_vnd?: number;
      fetch_now?: boolean;
    }
  ) =>
    apiJson<WatchlistFromUrlResult>("/api/v1/watchlist/from-url", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  pollSkuNow: (token: string, skuId: number) =>
    apiJson<SkuPollResult>(`/api/v1/skus/${skuId}/poll`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  pollAllNow: (token: string) =>
    apiJson<PollStats>("/api/v1/worker/poll-now", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  seedLiveCatalog: (token: string, clearDemo: boolean = true) =>
    apiJson<SeedLiveResult>("/api/v1/discover/seed-live", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ clear_demo: clearDemo }),
    }),
  deleteSku: (token: string, skuId: number) =>
    apiJson<{ status: string; sku_id: number }>(`/api/v1/skus/${skuId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  fetchVouchers: (params?: { platform?: string; q?: string; scope?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.platform && params.platform !== "ALL") qs.set("platform", params.platform);
    if (params?.q?.trim()) qs.set("q", params.q.trim());
    if (params?.scope && params.scope !== "ALL") qs.set("scope", params.scope);
    if (params?.limit) qs.set("limit", String(params.limit));
    return apiJson<VoucherVaultResponse>(`/api/v1/vouchers?${qs.toString()}`);
  },
  syncAccessTradeVouchers: (
    token: string,
    merchants: string[] = ["tikivn", "shopee"],
    maxPagesPerMerchant: number = 5
  ) =>
    apiJson<VoucherSyncResponse>("/api/v1/vouchers/sync-accesstrade", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ merchants, max_pages_per_merchant: maxPagesPerMerchant }),
    }),
  importVouchersText: (
    token: string,
    body: {
      raw_text: string;
      default_platform: string;
      default_scope: string;
      default_category: string;
    }
  ) =>
    apiJson<VoucherImportTextResponse>("/api/v1/vouchers/import-text", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  deleteVoucher: (token: string, voucherId: number) =>
    apiJson<{ status: string; voucher_id: number }>(`/api/v1/vouchers/${voucherId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  fetchAffiliateSummary: (token: string) =>
    apiJson<AffiliateSummaryResponse>("/api/v1/affiliate/summary", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  syncAffiliateCampaigns: (token: string) =>
    apiJson<AffiliateCampaignSyncResponse>("/api/v1/affiliate/sync-campaigns", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  seedOpp04TechCatalog: (token: string) =>
    apiJson<Opp04SeedResponse>("/api/v1/affiliate/seed-opp04-tech", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  convertAffiliateLink: (token: string, body: AffiliateConvertRequest) =>
    apiJson<AffiliateConvertResponse>("/api/v1/affiliate/convert", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  previewAffiliateBroadcast: (
    token: string,
    body: {
      platform?: string;
      voucher_limit?: number;
      deal_limit?: number;
      heading?: string;
      experiment_group?: string;
    }
  ) =>
    apiJson<BroadcastPreviewResponse>("/api/v1/affiliate/broadcast-preview", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  sendAffiliateBroadcast: (
    token: string,
    body: {
      message_text: string;
      parse_mode?: "HTML" | "Markdown" | "MarkdownV2";
      card_image_data_url?: string;
      inline_buttons?: InlineKeyboardButton[][];
      experiment_group?: string;
    }
  ) =>
    apiJson<BroadcastSendResponse>("/api/v1/affiliate/broadcast-send", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  fetchAffiliateOrders: (token: string, days: number = 14) =>
    apiJson<AffiliateOrdersResponse>(`/api/v1/affiliate/orders?days=${days}`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  seedDemoData: (token: string) =>
    apiJson<{ status: string; skus_created: number[] }>("/api/v1/research/seed-demo", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  addWatchlist: (token: string, body: Record<string, unknown>) =>
    apiJson<WatchlistItem>("/api/v1/watchlist", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    }),
  importBackfill: (token: string, skuId: number, csvOrRecords: { csv_text?: string; records?: unknown[] }) =>
    apiJson<{ sku_id: number; imported_count: number; analysis: DealAnalysis | null }>("/api/v1/backfill/import", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ sku_id: skuId, ...csvOrRecords, expand_step_series: true }),
    }),
};

export function fmtVnd(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${value.toLocaleString("vi-VN")} ₫`;
}

export function verdictMeta(verdict: string): { label: string; cls: string } {
  switch (verdict) {
    case "GENUINE_DEEP_DEAL":
      return { label: "Sale thật sâu", cls: "badge-deep" };
    case "GENUINE_MODEST_DEAL":
      return { label: "Sale thật nhẹ", cls: "badge-modest" };
    case "FAKE_DISCOUNT_PUMP_AND_DROP":
      return { label: "Giảm giá ảo (Bơm giá)", cls: "badge-fake" };
    case "OVERPRICED_VS_HISTORY":
      return { label: "Đắt hơn thường ngày", cls: "badge-over" };
    case "NO_REAL_DISCOUNT":
      return { label: "Bình ổn / Không giảm", cls: "badge-flat" };
    default:
      return { label: "Đang tích lũy", cls: "badge-cold" };
  }
}
