import type {
  ConditionalOfferInput,
  PlatformName,
  SnapshotPayload,
  VoucherInput,
} from "../shared/types";

const CONDITIONAL_TERMS = [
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
];

const SHOP_DISPLAY_NAMES: Partial<Record<PlatformName, string>> = {
  tgdd: "Thế Giới Di Động",
  cellphones: "CellphoneS",
  fptshop: "FPT Shop",
  tiki: "Tiki",
  tiktok_shop: "TikTok Shop",
};

const TRACKING_QUERY_PARAMS = new Set([
  "sp_atk",
  "xptdk",
  "clickTrackInfo",
  "scm",
  "pvid",
  "spm",
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "fbclid",
  "gclid",
  "aff_sid",
  "af_dp",
  "publish_id",
  "from",
]);

const MONEY_TOKEN_SRC = String.raw`(?:\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?)\s*(?:tr(?:iệu)?|k)(?![a-zA-Z0-9])|(?:\d{1,3}(?:[.,]\d{3})+|\d{4,9})(?:\s*(?:₫|đ|d|vnđ|vnd))?`;

const MIN_SPEND_RE = new RegExp(
  String.raw`(?:đơn(?:\s+hàng)?\s+(?:tối\s+thiểu|từ)|cho\s+đơn\s+(?:từ)?|tối\s+thiểu|đh\s+từ)\s*[:.]?\s*(${MONEY_TOKEN_SRC})`,
  "i"
);
const MIN_SPEND_GLOBAL_RE = new RegExp(MIN_SPEND_RE.source, "gi");
const MAX_CAP_RE = new RegExp(
  String.raw`tối\s+đa\s*[:.]?\s*(${MONEY_TOKEN_SRC})`,
  "i"
);
const DISCOUNT_RE = new RegExp(
  String.raw`(?:giảm(?:\s+(?:ngay|thêm|trực\s+tiếp|đến))?|trợ\s+giá(?:\s+đến)?|tặng\s+voucher|hoàn(?:\s+tiền)?|ưu\s+đãi)\s*[:.]?\s*(${MONEY_TOKEN_SRC})`,
  "i"
);

function shortStableHash(input: string): string {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

function clampString(val: string, maxLen: number): string {
  const cleaned = val.replace(/\s+/g, " ").trim();
  return cleaned.length <= maxLen ? cleaned : cleaned.slice(0, maxLen).trim();
}

function clampIdentifier(val: string, maxLen: number, fallback: string): string {
  const cleaned = val.replace(/\s+/g, " ").trim() || fallback;
  if (cleaned.length <= maxLen) return cleaned;
  const suffix = `#${shortStableHash(cleaned)}`;
  return `${cleaned.slice(0, maxLen - suffix.length)}${suffix}`;
}

function normalizeTitle(raw: string | null | undefined, fallbackId: string): string {
  const cleaned = clampString(raw || "", 500);
  if (cleaned.length > 0) return cleaned;
  return clampIdentifier(fallbackId, 500, "Sản phẩm");
}

export function normalizeProductUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim();
  if (trimmed.length <= 1024) return trimmed;
  try {
    const parsed = new URL(trimmed);
    for (const param of Array.from(parsed.searchParams.keys())) {
      if (TRACKING_QUERY_PARAMS.has(param)) {
        parsed.searchParams.delete(param);
      }
    }
    let candidate = parsed.toString();
    if (candidate.length <= 1024) return candidate;
    parsed.search = "";
    parsed.hash = "";
    candidate = parsed.toString();
    return candidate.length <= 1024 ? candidate : candidate.slice(0, 1024);
  } catch {
    return trimmed.slice(0, 1024);
  }
}

export function parseMoneyToken(raw: string | null | undefined): number {
  if (!raw) return 0;
  const trMatch = raw.match(
    /(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?)\s*(?:tr(?:iệu)?)(?![a-zA-Z0-9])/i
  );
  if (trMatch) {
    const numStr = trMatch[1];
    if (/^\d{1,3}(?:[.,]\d{3})+$/.test(numStr)) {
      return Number.parseInt(numStr.replace(/[^\d]/g, ""), 10) * 1_000_000;
    }
    const num = Number.parseFloat(numStr.replace(",", "."));
    return Number.isFinite(num) ? Math.round(num * 1_000_000) : 0;
  }

  const kMatch = raw.match(
    /(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?)\s*k(?![a-zA-Z0-9])/i
  );
  if (kMatch) {
    const numStr = kMatch[1];
    if (/^\d{1,3}(?:[.,]\d{3})+$/.test(numStr)) {
      return Number.parseInt(numStr.replace(/[^\d]/g, ""), 10) * 1_000;
    }
    const num = Number.parseFloat(numStr.replace(",", "."));
    return Number.isFinite(num) ? Math.round(num * 1_000) : 0;
  }

  const fullMatch = raw.match(/(\d{1,3}(?:[.,]\d{3})+|\d{4,9})/);
  if (!fullMatch) return 0;
  const digits = fullMatch[1].replace(/[^\d]/g, "");
  return digits ? Number.parseInt(digits, 10) : 0;
}

function parseVnd(raw: string | null | undefined): number {
  if (!raw) return 0;
  const match = raw.match(/(\d{1,3}(?:[.,]\d{3})+|\d{4,9})/);
  if (!match) return 0;
  const digits = match[1].replace(/[^\d]/g, "");
  return digits ? Number.parseInt(digits, 10) : 0;
}

function parseJsonPrice(raw: unknown): number {
  if (typeof raw === "number") {
    return Number.isFinite(raw) && raw > 0 ? Math.round(raw) : 0;
  }
  if (typeof raw !== "string") return 0;
  const trimmed = raw.trim();
  if (/^\d+(?:\.\d{1,2})?$/.test(trimmed)) {
    const val = Number.parseFloat(trimmed);
    return Number.isFinite(val) && val > 0 ? Math.round(val) : 0;
  }
  return parseVnd(trimmed);
}

function parseMinSpendVnd(text: string): number {
  const m = text.match(MIN_SPEND_RE);
  return m ? parseMoneyToken(m[1]) : 0;
}

function parsePromoVnd(text: string, isInstallment = false): number {
  const explicitDiscount = text.match(DISCOUNT_RE);
  if (explicitDiscount) {
    return parseMoneyToken(explicitDiscount[1]);
  }
  if (isInstallment) return 0;
  const withoutMinSpend = text.replace(MIN_SPEND_GLOBAL_RE, " ");
  return parseMoneyToken(withoutMinSpend);
}

function classifyConditionalKind(low: string): ConditionalOfferInput["kind"] {
  if (low.includes("thu cũ") || low.includes("đổi mới")) return "trade_in";
  if (
    low.includes("smember") ||
    low.includes("svip") ||
    low.includes("hssv") ||
    low.includes("sinh viên")
  ) {
    return "member_tier";
  }
  if (
    low.includes("vnpay") ||
    low.includes("momo") ||
    low.includes("zalopay") ||
    low.includes("kredivo")
  ) {
    return "ewallet";
  }
  if (low.includes("trả góp")) return "installment";
  return "bank_card";
}

export function detectPlatform(urlStr: string): PlatformName | null {
  try {
    const host = new URL(urlStr).hostname.toLowerCase();
    if (host.includes("shopee.vn")) return "shopee";
    if (host.includes("lazada.vn")) return "lazada";
    if (host.includes("tiktok.com")) return "tiktok_shop";
    if (host.includes("tiki.vn")) return "tiki";
    if (host.includes("thegioididong.com")) return "tgdd";
    if (host.includes("cellphones.com.vn")) return "cellphones";
    if (host.includes("fptshop.com.vn")) return "fptshop";
    return null;
  } catch {
    return null;
  }
}

function extractPackQuantity(titleAndSku: string): { qty: number; unit: string } {
  const comboMatch = titleAndSku.match(/\bcombo\s+(\d+)\b/i);
  if (comboMatch) {
    const qty = Number.parseFloat(comboMatch[1]);
    if (Number.isFinite(qty) && qty >= 1) {
      return { qty, unit: "sản phẩm" };
    }
  }
  return { qty: 1, unit: "sản phẩm" };
}

interface StructuredProductMeta {
  name?: string;
  sku?: string;
  price?: number;
  highPrice?: number;
  seller?: string;
}

function isProductNodeType(nodeType: unknown): boolean {
  if (nodeType === "Product") return true;
  return Array.isArray(nodeType) && nodeType.includes("Product");
}

function extractJsonLdProduct(): StructuredProductMeta {
  const scripts = document.querySelectorAll('script[type="application/ld+json"]');
  let fallbackMeta: StructuredProductMeta = {};

  for (const s of scripts) {
    try {
      const parsed = JSON.parse(s.textContent || "");
      const queue: unknown[] = Array.isArray(parsed) ? [...parsed] : [parsed];
      while (queue.length > 0) {
        const rawNode = queue.shift();
        if (!rawNode || typeof rawNode !== "object") continue;
        const node = rawNode as Record<string, unknown>;
        if (Array.isArray(node["@graph"])) {
          queue.push(...node["@graph"]);
        }
        if (!isProductNodeType(node["@type"])) continue;

        const offers = node.offers;
        const offerRaw = Array.isArray(offers) ? offers[0] : offers;
        const offer =
          offerRaw && typeof offerRaw === "object"
            ? (offerRaw as Record<string, unknown>)
            : undefined;
        const price = offer ? parseJsonPrice(offer.price ?? offer.lowPrice) : 0;
        const high = offer ? parseJsonPrice(offer.highPrice) : 0;
        const sellerObj =
          offer?.seller && typeof offer.seller === "object"
            ? (offer.seller as Record<string, unknown>)
            : undefined;

        const meta: StructuredProductMeta = {
          name: typeof node.name === "string" ? node.name : undefined,
          sku: typeof node.sku === "string" ? node.sku : undefined,
          price: price > 0 ? price : undefined,
          highPrice: high > 0 ? high : undefined,
          seller: typeof sellerObj?.name === "string" ? sellerObj.name : undefined,
        };
        if (meta.price && meta.price > 0) return meta;
        fallbackMeta = { ...fallbackMeta, ...meta };
      }
    } catch {
      // Ignore malformed JSON-LD blocks on host page
    }
  }
  return fallbackMeta;
}

function extractNextDataProduct(): StructuredProductMeta {
  const tag = document.querySelector("script#__NEXT_DATA__");
  if (!tag?.textContent) return {};
  try {
    const parsed = JSON.parse(tag.textContent) as Record<string, unknown>;
    const props = parsed.props as Record<string, unknown> | undefined;
    const pageProps = props?.pageProps as Record<string, unknown> | undefined;
    if (!pageProps || typeof pageProps !== "object") return {};

    for (const key of ["product", "productDetail", "initialProduct", "data"]) {
      const candidate = pageProps[key];
      if (!candidate || typeof candidate !== "object") continue;
      const obj = candidate as Record<string, unknown>;
      const pricing =
        obj.pricing && typeof obj.pricing === "object"
          ? (obj.pricing as Record<string, unknown>)
          : obj;
      const sell = parseJsonPrice(
        pricing.sellingPrice ?? pricing.currentPrice ?? pricing.price
      );
      const orig = parseJsonPrice(
        pricing.originalPrice ?? pricing.marketPrice ?? pricing.listPrice
      );
      const nameRaw = obj.name ?? obj.title;
      const skuRaw = obj.sku ?? obj.skuCode;
      if (sell > 0) {
        return {
          name: typeof nameRaw === "string" ? nameRaw : undefined,
          sku: typeof skuRaw === "string" ? skuRaw : undefined,
          price: sell,
          highPrice: orig > sell ? orig : sell,
        };
      }
    }
  } catch {
    // Ignore malformed __NEXT_DATA__
  }
  return {};
}

function extractVouchersFromText(
  texts: string[],
  defaultScope: VoucherInput["scope"]
): VoucherInput[] {
  const seen = new Set<string>();
  const out: VoucherInput[] = [];
  for (const t of texts) {
    const clean = t.replace(/\s+/g, " ").trim();
    if (!clean || seen.has(clean)) continue;
    seen.add(clean);

    const low = clean.toLowerCase();
    const isPersonal = low.includes("live") || low.includes("video");
    const isFreeship = low.includes("freeship") || low.includes("vận chuyển");
    const scope: VoucherInput["scope"] = isPersonal
      ? "personal_live_video"
      : isFreeship
        ? "freeship_public"
        : defaultScope;
    const minSpend = parseMinSpendVnd(clean);

    const pctMatch = clean.match(/giảm\s*(\d{1,2})\s*%/i);
    if (pctMatch) {
      const capMatch = clean.match(MAX_CAP_RE);
      const maxCap = capMatch ? parseMoneyToken(capMatch[1]) : 0;
      out.push({
        code: "",
        title: clampString(clean, 120),
        scope,
        discount_type: "percent",
        discount_value: Number.parseFloat(pctMatch[1]),
        max_discount_vnd: maxCap > 0 ? maxCap : null,
        min_spend_vnd: minSpend,
      });
      continue;
    }

    const vnd = parsePromoVnd(clean);
    if (vnd >= 5000 && vnd <= 5_000_000) {
      out.push({
        code: "",
        title: clampString(clean, 120),
        scope,
        discount_type: "fixed_vnd",
        discount_value: vnd,
        min_spend_vnd: minSpend,
      });
    }
  }
  return out;
}

function findShopeeFallbackPrice(): number {
  const titleEl = document.querySelector('[data-sqe="name"], h1');
  const candidates = Array.from(document.querySelectorAll("div, span, p"));
  const validNodes: Array<{ el: Element; price: number; afterTitle: boolean }> = [];

  for (const el of candidates) {
    if (
      el.closest(
        'header, nav, del, s, [class*="line-through"], [class*="voucher"], [class*="header"]'
      )
    ) {
      continue;
    }
    const cls = typeof el.className === "string" ? el.className : "";
    if (cls.includes("line-through")) continue;
    const txt = (el.textContent || "").replace(/\s+/g, " ").trim();
    if (!txt || txt.length > 28) continue;
    if (!/^(?:₫\s*[\d.,]+(?:\s*-\s*₫?\s*[\d.,]+)?|[\d.,]+\s*₫)$/.test(txt)) continue;
    const val = parseVnd(txt);
    if (val <= 0) continue;
    const afterTitle = titleEl
      ? Boolean(titleEl.compareDocumentPosition(el) & 4)
      : true;
    validNodes.push({ el, price: val, afterTitle });
  }

  const preferred = validNodes.find((n) => n.afterTitle) || validNodes[0];
  return preferred ? preferred.price : 0;
}

function extractShopee(rawUrl: string): SnapshotPayload | null {
  const idsMatch =
    rawUrl.match(/-i\.(\d+)\.(\d+)/) || rawUrl.match(/\/product\/(\d+)\/(\d+)/);
  if (!idsMatch) return null;
  const shopId = clampIdentifier(idsMatch[1], 128, "shopee");
  const itemId = clampIdentifier(idsMatch[2], 128, "item");

  const rawTitle =
    document.querySelector('[data-sqe="name"]')?.textContent?.trim() ||
    document.querySelector("h1")?.textContent?.trim() ||
    document.title;
  const title = normalizeTitle(rawTitle, itemId);

  const selectedVariants = Array.from(
    document.querySelectorAll(
      'button[aria-checked="true"], .product-variation--selected, button[aria-pressed="true"]'
    )
  )
    .map((el) => (el.textContent || "").replace(/\s+/g, " ").trim())
    .filter(Boolean);
  const skuName = clampString(selectedVariants.join(" / ") || "Mặc định", 255) || "Mặc định";
  const skuId = clampIdentifier(
    selectedVariants.length > 0 ? `${itemId}:${skuName}` : itemId,
    128,
    itemId
  );

  const primaryPriceText =
    document.querySelector(
      '[class*="pqTWkA"], [class*="G27FPf"], [data-testid="pdp-price"], [data-sqe="price"]'
    )?.textContent || "";
  const selling = parseVnd(primaryPriceText) || findShopeeFallbackPrice();
  if (selling <= 0) return null;

  const origText =
    document.querySelector(
      'del, s, [class*="ZA5sW5"], [class*="Y3DvsN"], [class*="line-through"]'
    )?.textContent || "";
  const original = Math.max(parseVnd(origText), selling);

  const voucherNodes = Array.from(
    document.querySelectorAll(
      '[class*="voucher-ticket"], [class*="mini-vouchers"] span, [data-sqe="voucher"] span'
    )
  ).map((el) => el.textContent || "");
  const vouchers = extractVouchersFromText(voucherNodes, "shop_public");

  const rawShopName =
    document
      .querySelector('[class*="page-product__shop"] [class*="VlDRe3"], a[href*="/shop/"]')
      ?.textContent?.trim() || `Shopee #${shopId}`;
  const shopName = clampString(rawShopName, 255) || `Shopee #${shopId}`;
  const isMall = Boolean(document.querySelector('[class*="official-shop"], [alt*="Mall"]'));
  const pack = extractPackQuantity(`${title} ${skuName}`);

  return {
    platform: "shopee",
    platform_item_id: itemId,
    platform_sku_id: skuId,
    sku_name: skuName,
    title,
    url: normalizeProductUrl(rawUrl),
    shop_id: shopId,
    shop_name: shopName,
    is_official_mall: isMall,
    pack_quantity: pack.qty,
    unit_label: pack.unit,
    original_price_vnd: original,
    selling_price_vnd: selling,
    public_vouchers: vouchers,
    conditional_offers: [],
    est_shipping_vnd: 0,
    gifts: [],
    stock_status: "in_stock",
    observed_at: new Date().toISOString(),
    peer_selling_prices: [],
  };
}

function extractLazada(rawUrl: string): SnapshotPayload | null {
  const idMatch = rawUrl.match(/-i(\d+)(?:-s(\d+))?/);
  if (!idMatch) return null;
  const itemId = clampIdentifier(idMatch[1], 128, "item");
  const skuId = clampIdentifier(idMatch[2] || itemId, 128, itemId);
  const ld = extractJsonLdProduct();
  const nextData = extractNextDataProduct();

  const rawTitle =
    document.querySelector(".pdp-mod-product-badge-title, h1")?.textContent?.trim() ||
    ld.name ||
    nextData.name ||
    document.title;
  const title = normalizeTitle(rawTitle, itemId);

  let selling = 0;
  for (const sel of [
    ".pdp-price_type_normal",
    ".pdp-v2-product-price-content-salePrice-amount",
    '[data-spm="price"]',
    ".pdp-product-price span:not(.pdp-price_type_deleted)",
  ]) {
    const val = parseVnd(document.querySelector(sel)?.textContent);
    if (val > 0) {
      selling = val;
      break;
    }
  }
  if (selling <= 0) selling = ld.price || nextData.price || 0;
  if (selling <= 0) return null;

  let original = Math.max(ld.highPrice || 0, nextData.highPrice || 0, selling);
  for (const sel of [
    ".pdp-price_type_deleted",
    ".pdp-v2-product-price-content-originalPrice-amount",
    "del",
  ]) {
    const val = parseVnd(document.querySelector(sel)?.textContent);
    if (val > original) original = val;
  }

  const selectedSkus = Array.from(
    document.querySelectorAll(".sku-prop-content-selected, .sku-prop-value-selected")
  )
    .map((el) => (el.textContent || "").replace(/\s+/g, " ").trim())
    .filter(Boolean);
  const skuName = clampString(selectedSkus.join(" / ") || "Mặc định", 255) || "Mặc định";

  const voucherTexts = Array.from(
    document.querySelectorAll(".voucher-item, .pdp-mod-promotion-tags span, .pdp-v2-voucher-item")
  ).map((el) => el.textContent || "");
  const rawShopName =
    document.querySelector(".seller-name__detail-name")?.textContent?.trim() ||
    ld.seller ||
    "Lazada Seller";
  const shopName = clampString(rawShopName, 255) || "Lazada Seller";
  const pack = extractPackQuantity(`${title} ${skuName}`);

  return {
    platform: "lazada",
    platform_item_id: itemId,
    platform_sku_id: skuId,
    sku_name: skuName,
    title,
    url: normalizeProductUrl(rawUrl),
    shop_id: "",
    shop_name: shopName,
    is_official_mall: Boolean(document.querySelector('[alt*="LazMall"], .pdp-mod-lazmall')),
    pack_quantity: pack.qty,
    unit_label: pack.unit,
    original_price_vnd: original,
    selling_price_vnd: selling,
    public_vouchers: extractVouchersFromText(voucherTexts, "shop_public"),
    conditional_offers: [],
    est_shipping_vnd: 0,
    gifts: [],
    stock_status: "in_stock",
    observed_at: new Date().toISOString(),
    peer_selling_prices: [],
  };
}

function extractTikTokOrRetail(platform: PlatformName, rawUrl: string): SnapshotPayload | null {
  const ld = extractJsonLdProduct();
  const nextData = extractNextDataProduct();

  let cleanPath = "item";
  try {
    cleanPath = new URL(rawUrl).pathname.replace(/^\/+|\/+$/g, "") || "item";
  } catch {
    cleanPath = "item";
  }
  const itemMatch =
    rawUrl.match(/\/product\/(\d+)/) ||
    rawUrl.match(/\/shop\/pdp\/[^/]*?(\d{6,})/) ||
    rawUrl.match(/-p(\d+)\.html/);
  const itemId = clampIdentifier(itemMatch ? itemMatch[1] : cleanPath, 128, "item");

  const rawTitle =
    document.querySelector("h1")?.textContent?.trim() ||
    ld.name ||
    nextData.name ||
    document.title;
  const title = normalizeTitle(rawTitle, itemId);

  // Prefer live DOM selling price over potentially stale JSON-LD / __NEXT_DATA__
  let selling = 0;
  for (const sel of [
    ".box-price-present",
    ".product__price--show",
    ".st-price-main",
    '[data-e2e="pdp-price"]',
    '[data-testid="pdp-price"]',
    "[data-price]",
  ]) {
    const el = document.querySelector(sel);
    if (!el) continue;
    const rawPrice = el.getAttribute("data-price") || el.textContent;
    const val = parseVnd(rawPrice);
    if (val > 0) {
      selling = val;
      break;
    }
  }
  if (selling <= 0) selling = ld.price || nextData.price || 0;
  if (selling <= 0) return null;

  let original = Math.max(ld.highPrice || 0, nextData.highPrice || 0);
  for (const sel of [
    ".box-price-old",
    ".product__price--through",
    ".st-price-sub",
    "del",
    '[class*="line-through"]',
  ]) {
    const val = parseVnd(document.querySelector(sel)?.textContent);
    if (val > original) original = val;
  }
  original = Math.max(original, selling);

  const conditionalOffers: ConditionalOfferInput[] = [];
  const gifts: string[] = [];
  for (const el of document.querySelectorAll(
    ".promo-item, .box-promo-item, .promotion-item, .item-promotion, [data-promo-item]"
  )) {
    const txt = (el.textContent || "").replace(/\s+/g, " ").trim();
    if (!txt) continue;
    const low = txt.toLowerCase();
    if (CONDITIONAL_TERMS.some((kw) => low.includes(kw))) {
      const kind = classifyConditionalKind(low);
      conditionalOffers.push({
        title: clampString(txt, 180),
        kind,
        estimated_discount_vnd: parsePromoVnd(txt, kind === "installment"),
      });
    } else if (
      low.includes("tặng") ||
      low.includes("quà") ||
      low.includes("phiếu mua hàng")
    ) {
      gifts.push(clampString(txt, 180));
    }
  }

  let publicVouchers: VoucherInput[] = [];
  if (platform === "tiktok_shop") {
    const voucherTexts = Array.from(
      document.querySelectorAll('[data-testid*="voucher"], [class*="voucher"] span')
    ).map((el) => el.textContent || "");
    publicVouchers = extractVouchersFromText(voucherTexts, "shop_public");
  }

  const skuId = clampIdentifier(ld.sku || nextData.sku || itemId, 128, itemId);
  const rawShopName =
    ld.seller ||
    document
      .querySelector('[data-e2e="shop-name"], [data-testid="shop-name"]')
      ?.textContent?.trim() ||
    SHOP_DISPLAY_NAMES[platform] ||
    platform.toUpperCase();
  const shopName = clampString(rawShopName, 255) || platform.toUpperCase();
  const pack = extractPackQuantity(title);

  return {
    platform,
    platform_item_id: itemId,
    platform_sku_id: skuId,
    sku_name: "Mặc định",
    title,
    url: normalizeProductUrl(rawUrl),
    shop_id: platform,
    shop_name: shopName,
    is_official_mall: platform !== "tiktok_shop",
    pack_quantity: pack.qty,
    unit_label: pack.unit,
    original_price_vnd: original,
    selling_price_vnd: selling,
    public_vouchers: publicVouchers,
    conditional_offers: conditionalOffers,
    est_shipping_vnd: 0,
    gifts,
    stock_status: "in_stock",
    observed_at: new Date().toISOString(),
    peer_selling_prices: [],
  };
}

export function extractSnapshotFromPage(): SnapshotPayload | null {
  const url = window.location.href;
  const platform = detectPlatform(url);
  if (!platform) return null;
  if (platform === "shopee") return extractShopee(url);
  if (platform === "lazada") return extractLazada(url);
  return extractTikTokOrRetail(platform, url);
}
