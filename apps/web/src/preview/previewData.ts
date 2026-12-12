import type { SeriesPoint, SkuDeepDive, VerdictType, WatchlistItem } from "../types";
import { formatPlatformName } from "../utils/browser";

export type ProductKindKey =
  | "laptop"
  | "phone"
  | "headphone"
  | "speaker"
  | "mouse"
  | "air"
  | "milk"
  | "cosmetic"
  | "box";

export type VerdictTone = "good" | "bad" | "info" | "neutral";

export interface FriendlyVerdict {
  badge: string;
  headline: string;
  subline: string;
  tone: VerdictTone;
  showListDiscountPct: boolean;
}

export interface PaymentOptionTip {
  label: string;
  detail: string;
  netPriceVnd: number;
}

export function inferProductKind(title: string, category: string): { key: ProductKindKey; groupLabel: string } {
  const t = title.toLowerCase();
  if (/macbook|laptop|ipad|tablet/.test(t)) return { key: "laptop", groupLabel: "Laptop & Tablet" };
  if (/iphone|samsung|galaxy|nokia|điện thoại|xiaomi\s*1[345]|redmi|oppo/.test(t)) {
    return { key: "phone", groupLabel: "Điện thoại" };
  }
  if (/tai nghe|airpods|wh-|buds/.test(t)) return { key: "headphone", groupLabel: "Tai nghe" };
  if (/loa|jbl|marshall|soundbar/.test(t)) return { key: "speaker", groupLabel: "Loa & Âm thanh" };
  if (/chuột|bàn phím|sạc|cáp|pin dự phòng|logitech|anker/.test(t)) {
    return { key: "mouse", groupLabel: "Phụ kiện" };
  }
  if (/lọc không khí|nồi chiên|robot|hút bụi|purifier|máy sấy/.test(t)) {
    return { key: "air", groupLabel: "Gia dụng" };
  }
  if (/sữa|th true milk|vinamilk|nutifood/.test(t)) {
    return { key: "milk", groupLabel: "Sữa & Tiêu dùng" };
  }
  if (category === "cosmetics_fmcg" || /kem chống nắng|sữa rửa mặt|nước tẩy trang|serum|dầu gội/.test(t)) {
    return { key: "cosmetic", groupLabel: "Chăm sóc cá nhân" };
  }
  if (category === "tech_appliance") return { key: "box", groupLabel: "Công nghệ" };
  return { key: "box", groupLabel: "Sản phẩm" };
}

export function normalizeViSearch(text: string): string {
  return (text || "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

export function formatVndCompact(vnd: number | null | undefined): string {
  if (vnd === null || vnd === undefined || Number.isNaN(vnd)) return "—";
  if (vnd >= 1_000_000) {
    const tr = vnd / 1_000_000;
    return `${Number.isInteger(tr) ? tr : tr.toFixed(1).replace(".", ",")}tr`;
  }
  if (vnd >= 1_000) {
    return `${Math.round(vnd / 1_000)}k`;
  }
  return `${vnd}đ`;
}

export function formatPriceVnd(vnd: number | null | undefined): string {
  if (vnd === null || vnd === undefined || Number.isNaN(vnd)) return "—";
  return `${Math.round(vnd).toLocaleString("vi-VN")}đ`;
}

export function formatRelativeVi(iso: string | null): string {
  if (!iso) return "Đang đồng bộ";
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return "Vừa cập nhật";
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (diffMin < 5) return "Vừa cập nhật";
  if (diffMin < 60) return `${diffMin} phút trước`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr} giờ trước`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay} ngày trước`;
}

export function computeListDiscountPct(item: Pick<WatchlistItem, "original_price_vnd" | "effective_public_price_vnd">): number | null {
  if (!item.original_price_vnd || !item.effective_public_price_vnd) return null;
  if (item.original_price_vnd <= item.effective_public_price_vnd) return null;
  return Math.round(((item.original_price_vnd - item.effective_public_price_vnd) / item.original_price_vnd) * 100);
}

export function cleanPeerShopLabel(raw: string | null | undefined): string {
  const trimmed = (raw ?? "").trim();
  if (!trimmed) return "";
  const m = trimmed.match(/^(.*?)\s*\(([a-z0-9_]+)\)$/i);
  if (!m) return trimmed;
  const shopPart = m[1].trim();
  const platCode = m[2].toLowerCase();
  const platLabel = formatPlatformName(platCode);
  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "");
  if (!shopPart || norm(shopPart) === norm(platLabel) || norm(shopPart) === norm(platCode)) {
    return platLabel;
  }
  return `${shopPart} (${platLabel})`;
}

export function plainVerdict(
  item: Pick<
    WatchlistItem,
    | "verdict"
    | "delta_vs_old_vnd"
    | "delta_vs_old_pct"
    | "effective_public_price_vnd"
    | "old_normal_price_vnd"
    | "min_90d_price_vnd"
    | "original_price_vnd"
  > &
    Partial<
      Pick<
        WatchlistItem,
        "clean_observed_days" | "peer_count" | "peer_min_price_vnd" | "peer_min_shop"
      >
    >,
  _cleanObservedDays?: number
): FriendlyVerdict {
  const eff = item.effective_public_price_vnd;
  const old = item.old_normal_price_vnd;
  const min90 = item.min_90d_price_vnd;
  const deltaVnd = item.delta_vs_old_vnd;
  const deltaPct = item.delta_vs_old_pct;
  const isHistoricLow = eff !== null && min90 !== null && eff <= min90;

  if (item.verdict === "FAKE_DISCOUNT_PUMP_AND_DROP") {
    return {
      badge: "Cẩn thận: Tăng giá trước sale",
      headline: "Có dấu hiệu nâng giá nền trước đợt giảm",
      subline:
        old !== null && eff !== null && eff >= old
          ? `Giá thực ${formatPriceVnd(eff)} vẫn ${eff > old ? "cao hơn" : "ngang"} ngày thường ${formatPriceVnd(old)}.`
          : "Biểu đồ ghi nhận giá bị đẩy lên sát ngày sale.",
      tone: "bad",
      showListDiscountPct: false,
    };
  }

  if (item.verdict === "OVERPRICED_VS_HISTORY") {
    const plusText = deltaVnd !== null && deltaVnd > 0 ? `+${formatVndCompact(deltaVnd)}` : "";
    return {
      badge: plusText ? `Đắt hơn TB ${plusText}` : "Đắt hơn ngày thường",
      headline: `Đang cao hơn mặt bằng 90 ngày${plusText ? ` (${plusText})` : ""}`,
      subline:
        old !== null
          ? `Giá bán phổ biến bình thường chỉ khoảng ${formatPriceVnd(old)}. Nên chờ thêm hoặc xem nơi bán khác.`
          : "Giá hiện tại cao hơn lịch sử quan sát trước đó.",
      tone: "bad",
      showListDiscountPct: false,
    };
  }

  if (item.verdict === "GENUINE_DEEP_DEAL") {
    const saveTxt = deltaVnd !== null && deltaVnd < 0 ? formatPriceVnd(Math.abs(deltaVnd)) : "";
    const pctTxt = deltaPct !== null && deltaPct < 0 ? `${Math.abs(deltaPct).toFixed(0)}%` : "";
    return {
      badge: isHistoricLow ? "Giá hời thật • Đáy 90 ngày" : `Giảm thật${pctTxt ? ` -${pctTxt}` : ""}`,
      headline: isHistoricLow
        ? "Đang chạm đáy thấp nhất trong 90 ngày"
        : "Giảm thật so với giá bán bình thường",
      subline: saveTxt
        ? `Rẻ hơn ngày thường ${saveTxt} (TB ${formatPriceVnd(old)}).`
        : "Giá thực trả thấp hơn đáng kể so với lịch sử 30–90 ngày.",
      tone: "good",
      showListDiscountPct: true,
    };
  }

  if (item.verdict === "GENUINE_MODEST_DEAL") {
    const saveTxt = deltaVnd !== null && deltaVnd < 0 ? formatPriceVnd(Math.abs(deltaVnd)) : "";
    return {
      badge: "Giá tốt nên mua",
      headline: "Thấp hơn nhẹ so với giá ngày thường",
      subline: saveTxt ? `Tiết kiệm thật ${saveTxt} so với TB ${formatPriceVnd(old)}.` : "Thấp hơn nhẹ mức giá ổn định gần đây.",
      tone: "good",
      showListDiscountPct: true,
    };
  }

  if (item.verdict === "NO_REAL_DISCOUNT") {
    return {
      badge: "Giá bình ổn",
      headline: "Bán đúng giá thường ngày",
      subline:
        old !== null
          ? `Giá quanh mức nền ${formatPriceVnd(old)} — hợp mua ngay nếu cần gấp, chưa phải đáy sâu.`
          : "Chưa có biến động giảm rõ rệt so với giá bình thường.",
      tone: "neutral",
      showListDiscountPct: false,
    };
  }

  const listPct = computeListDiscountPct(item);
  const cleanShop = cleanPeerShopLabel(item.peer_min_shop);
  const hasPeerComp =
    (item.peer_count ?? 0) > 0 &&
    item.peer_min_price_vnd !== null &&
    item.peer_min_price_vnd !== undefined &&
    eff !== null;

  let bestPayNet: number | null = null;
  if (eff !== null && eff >= 1_500_000) {
    const tips = computePaymentTips(eff).filter((t) => !t.label.includes("Trả góp"));
    if (tips.length > 0) {
      bestPayNet = Math.min(...tips.map((t) => t.netPriceVnd));
    }
  }

  if (hasPeerComp && eff !== null && eff <= (item.peer_min_price_vnd as number)) {
    return {
      badge: "Giá tốt nhất nhóm",
      headline: "Đang rẻ nhất trong nhóm cùng mẫu",
      subline:
        bestPayNet !== null && bestPayNet < eff
          ? `Thanh toán ví/thẻ còn ${formatPriceVnd(bestPayNet)} — rẻ nhất nhóm đối chiếu.`
          : "Đang có giá thấp nhất trong nhóm cửa hàng đối chiếu hôm nay.",
      tone: "good",
      showListDiscountPct: listPct !== null && listPct > 0,
    };
  }

  if (hasPeerComp && eff !== null && (item.peer_min_price_vnd as number) < eff) {
    return {
      badge: "Có nơi rẻ hơn",
      headline: "Cùng mẫu đang có nơi bán tốt hơn",
      subline: `Nơi khác (${cleanShop || "cùng mẫu"}) hiện rẻ hơn ${formatPriceVnd(eff - (item.peer_min_price_vnd as number))}.`,
      tone: "neutral",
      showListDiscountPct: listPct !== null && listPct > 0,
    };
  }

  if (listPct !== null && listPct >= 15) {
    return {
      badge: `Giảm sâu -${listPct}% hãng`,
      headline: `Thấp hơn giá niêm yết hãng ${listPct}%`,
      subline:
        bestPayNet !== null && eff !== null && bestPayNet < eff
          ? `Thanh toán ví/thẻ còn ${formatPriceVnd(bestPayNet)}; giá bán công khai hôm nay.`
          : "Giá bán công khai hôm nay thấp hơn rõ rệt so với giá hãng.",
      tone: "good",
      showListDiscountPct: true,
    };
  }

  let fallbackSubline = "Giá niêm yết công khai, đối chiếu trực tiếp tại trang bán.";
  if (bestPayNet !== null && eff !== null && bestPayNet < eff) {
    fallbackSubline = `Thanh toán ví/thẻ còn ${formatPriceVnd(bestPayNet)}; giá bán công khai hôm nay.`;
  } else if (listPct !== null && listPct > 0) {
    fallbackSubline = `Thấp hơn niêm yết hãng -${listPct}%; giá công khai hôm nay.`;
  }

  return {
    badge: "Giá hôm nay",
    headline: "Giá bán công khai hôm nay",
    subline: fallbackSubline,
    tone: "neutral",
    showListDiscountPct: listPct !== null && listPct > 0,
  };
}

export function computePaymentTips(priceVnd: number | null): PaymentOptionTip[] {
  if (!priceVnd || priceVnd <= 0) return [];
  const qrDiscount = priceVnd >= 1_500_000 ? 50_000 : priceVnd >= 400_000 ? 20_000 : 0;
  const ccCashback = Math.min(300_000, Math.round(priceVnd * 0.03));
  const installTotal = Math.round(priceVnd * 1.025);
  return [
    {
      label: "Thanh toán ví / VietQR",
      detail: qrDiscount > 0 ? `Giảm thêm ~${formatPriceVnd(qrDiscount)} qua mã thanh toán, không phí ẩn` : "Thanh toán thẳng, không phát sinh phí chuyển đổi",
      netPriceVnd: priceVnd - qrDiscount,
    },
    {
      label: "Thẻ tín dụng hoàn tiền 3%",
      detail: `Ước tính hoàn ~${formatPriceVnd(ccCashback)} (trần 300k nếu trả đúng hạn 45–55 ngày)`,
      netPriceVnd: priceVnd - ccCashback,
    },
    {
      label: "Trả góp 0% (kỳ hạn 6 tháng)",
      detail: `Mỗi tháng ~${formatPriceVnd(Math.round(installTotal / 6))}, đã tính phí chuyển đổi ~2,5%`,
      netPriceVnd: installTotal,
    },
  ];
}

function makeStepSeries(
  points: Array<{ daysAgo: number; eff: number; orig: number; campaign?: boolean }>
): SeriesPoint[] {
  const now = Date.now();
  return points.map((pt, idx) => {
    const startMs = now - pt.daysAgo * 86_400_000;
    const nextDaysAgo = idx < points.length - 1 ? points[idx + 1].daysAgo : 0;
    const endMs = now - Math.max(0, nextDaysAgo) * 86_400_000;
    return {
      timestamp: new Date(startMs).toISOString(),
      valid_to: new Date(Math.max(endMs, startMs + 3_600_000)).toISOString(),
      original_price_vnd: pt.orig,
      selling_price_vnd: pt.eff,
      effective_public_price_vnd: pt.eff,
      conditional_promo_price_vnd: pt.eff,
      unit_effective_price_vnd: pt.eff,
      shop_voucher_vnd: 0,
      platform_public_voucher_vnd: 0,
      gift_summary: "",
      source_type: "simulated_preview",
      source_confidence: 1,
      is_campaign_day: Boolean(pt.campaign),
    };
  });
}

export interface SimulatedSkuPatch {
  verdict: VerdictType;
  oldNormal: number;
  min90: number;
  series: SeriesPoint[];
  peers: SkuDeepDive["cross_shop_quotes"];
  traps: Array<{ code: string; severity: string; message: string }>;
  summaryVi: string;
}

export function buildSimulatedOverlayForItem(item: WatchlistItem): SimulatedSkuPatch | null {
  const eff = item.effective_public_price_vnd;
  if (!eff) return null;
  const orig = item.original_price_vnd ?? Math.round(eff * 1.2);
  const titleLow = item.title.toLowerCase();

  // Keep JBL Go 4 as cold-start reference so user always sees the friendly <7d state
  if (/jbl go 4/.test(titleLow)) {
    return null;
  }

  // Simulated Fake Pump & Drop case on Galaxy S24 Ultra to demonstrate trap detection visually
  if (/s24 ultra/.test(titleLow)) {
    const normal = eff - 1_300_000; // e.g. 23.99tr vs 25.29tr
    const min90 = normal - 1_000_000;
    const pumpPeak = eff + 1_800_000;
    return {
      verdict: "FAKE_DISCOUNT_PUMP_AND_DROP",
      oldNormal: normal,
      min90,
      summaryVi: `Cảnh báo: Trước đợt sale 5 ngày giá nhảy vọt lên ${formatPriceVnd(pumpPeak)}, rồi hạ xuống ${formatPriceVnd(eff)} — vẫn cao hơn giá ngày thường ${formatPriceVnd(normal)} là +1.300.000đ.`,
      series: makeStepSeries([
        { daysAgo: 88, eff: normal + 500_000, orig },
        { daysAgo: 62, eff: normal, orig },
        { daysAgo: 40, eff: min90, orig, campaign: true },
        { daysAgo: 32, eff: normal, orig },
        { daysAgo: 10, eff: normal, orig },
        { daysAgo: 5, eff: pumpPeak, orig: pumpPeak + 4_500_000 },
        { daysAgo: 1, eff, orig, campaign: true },
      ]),
      peers: [
        { platform: "tiki", shop_name: "Tiki Trading", is_official_mall: true, effective_public_price_vnd: normal - 100_000, selling_price_vnd: normal - 100_000, observed_at: new Date().toISOString(), url: "https://tiki.vn" },
        { platform: "fptshop", shop_name: "FPT Shop", is_official_mall: true, effective_public_price_vnd: eff - 800_000, selling_price_vnd: eff - 800_000, observed_at: new Date().toISOString(), url: "https://fptshop.com.vn" },
        { platform: item.platform, shop_name: formatPlatformName(item.platform), is_official_mall: true, effective_public_price_vnd: eff, selling_price_vnd: eff, observed_at: new Date().toISOString(), url: item.url },
      ],
      traps: [
        { code: "T2_PUMP_AND_DROP", severity: "HIGH", message: `Giá bị đẩy lên ${formatPriceVnd(pumpPeak)} (+${Math.round(((pumpPeak - normal) / normal) * 100)}%) trong 5 ngày cận sale trước khi treo nhãn giảm giá.` },
        { code: "T1_MSRP_INFLATION", severity: "MEDIUM", message: `So với các sàn chính hãng khác, mức ${formatPriceVnd(eff)} cao hơn nơi rẻ nhất tới ${formatPriceVnd(eff - (normal - 100_000))}.` },
      ],
    };
  }

  // Genuine deep deals for flagship tech showcase (MacBook M3, Sony XM5, Marshall, Logitech MX Master 3S, iPhone 16 Pro Max)
  if (/macbook air m3|wh-1000xm5|marshall emberton|mx master 3s|iphone 16 pro max/.test(titleLow)) {
    const normal = Math.round(eff * 1.11 / 10_000) * 10_000;
    const min90 = eff;
    return {
      verdict: "GENUINE_DEEP_DEAL",
      oldNormal: normal,
      min90,
      summaryVi: `Đang chạm đáy thấp nhất 90 ngày tại ${formatPriceVnd(eff)}, rẻ hơn mặt bằng ngày thường (${formatPriceVnd(normal)}) là ${formatPriceVnd(normal - eff)}.`,
      series: makeStepSeries([
        { daysAgo: 88, eff: normal + Math.round(eff * 0.05), orig },
        { daysAgo: 64, eff: normal, orig },
        { daysAgo: 42, eff: Math.round((normal + eff) / 2 / 10_000) * 10_000, orig, campaign: true },
        { daysAgo: 35, eff: normal, orig },
        { daysAgo: 16, eff: normal - 200_000, orig },
        { daysAgo: 2, eff, orig, campaign: true },
      ]),
      peers: [
        { platform: item.platform, shop_name: item.shop_name || formatPlatformName(item.platform), is_official_mall: true, effective_public_price_vnd: eff, selling_price_vnd: eff, observed_at: new Date().toISOString(), url: item.affiliate_url || item.url },
        { platform: "fptshop", shop_name: "FPT Shop", is_official_mall: true, effective_public_price_vnd: eff + Math.round(eff * 0.025 / 10_000) * 10_000, selling_price_vnd: eff + Math.round(eff * 0.025 / 10_000) * 10_000, observed_at: new Date().toISOString(), url: "https://fptshop.com.vn" },
        { platform: "tiki", shop_name: "Tiki Trading", is_official_mall: true, effective_public_price_vnd: eff + Math.round(eff * 0.04 / 10_000) * 10_000, selling_price_vnd: eff + Math.round(eff * 0.04 / 10_000) * 10_000, observed_at: new Date().toISOString(), url: "https://tiki.vn" },
      ],
      traps: [],
    };
  }

  // Deterministic spread across remaining catalog: ~35% modest deals, ~50% stable, ~15% slightly pricey
  const bucket = item.sku_id % 6;
  if (bucket === 0 || bucket === 3) {
    const normal = Math.round((eff * 1.07) / 1_000) * 1_000;
    const min90 = eff - Math.round((eff * 0.03) / 1_000) * 1_000;
    return {
      verdict: "GENUINE_MODEST_DEAL",
      oldNormal: normal,
      min90,
      summaryVi: `Thấp hơn giá ngày thường ${formatPriceVnd(normal - eff)}, hợp lý để mua ngay.`,
      series: makeStepSeries([
        { daysAgo: 85, eff: normal, orig },
        { daysAgo: 55, eff: min90, orig, campaign: true },
        { daysAgo: 45, eff: normal, orig },
        { daysAgo: 18, eff: normal, orig },
        { daysAgo: 2, eff, orig, campaign: true },
      ]),
      peers: [],
      traps: [],
    };
  }

  if (bucket === 1) {
    const normal = Math.round((eff * 0.94) / 1_000) * 1_000;
    const min90 = Math.round((eff * 0.89) / 1_000) * 1_000;
    return {
      verdict: "OVERPRICED_VS_HISTORY",
      oldNormal: normal,
      min90,
      summaryVi: `Giá hiện tại ${formatPriceVnd(eff)} đang cao hơn mặt bằng thường ngày ${formatPriceVnd(normal)}.`,
      series: makeStepSeries([
        { daysAgo: 80, eff: normal, orig },
        { daysAgo: 50, eff: min90, orig, campaign: true },
        { daysAgo: 35, eff: normal, orig },
        { daysAgo: 6, eff, orig },
      ]),
      peers: [],
      traps: [
        { code: "T1_MSRP_INFLATION", severity: "LOW", message: "Giá bán hiện cao hơn trung bình 90 ngày; nên theo dõi thêm vài ngày." },
      ],
    };
  }

  const normal = eff;
  const min90 = Math.round((eff * 0.93) / 1_000) * 1_000;
  return {
    verdict: "NO_REAL_DISCOUNT",
    oldNormal: normal,
    min90,
    summaryVi: `Giá hiện tại ${formatPriceVnd(eff)} đi ngang quanh mức nền ổn định 90 ngày qua.`,
    series: makeStepSeries([
      { daysAgo: 85, eff: normal, orig },
      { daysAgo: 52, eff: min90, orig, campaign: true },
      { daysAgo: 40, eff: normal, orig },
      { daysAgo: 12, eff: normal, orig },
      { daysAgo: 1, eff, orig },
    ]),
    peers: [],
    traps: [],
  };
}

export function applyDemoOverlayToItem(item: WatchlistItem): WatchlistItem {
  const patch = buildSimulatedOverlayForItem(item);
  if (!patch || item.effective_public_price_vnd === null) return item;
  const deltaVnd = item.effective_public_price_vnd - patch.oldNormal;
  const deltaPct = patch.oldNormal > 0 ? Math.round((deltaVnd / patch.oldNormal) * 1000) / 10 : null;
  return {
    ...item,
    verdict: patch.verdict,
    old_normal_price_vnd: patch.oldNormal,
    min_90d_price_vnd: patch.min90,
    delta_vs_old_vnd: deltaVnd,
    delta_vs_old_pct: deltaPct,
    traps: patch.traps.map((t) => t.code),
    summary_vi: patch.summaryVi,
    confidence: "HIGH",
  };
}
