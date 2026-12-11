const memoryStorage = new Map<string, string>();

export function safeGetStorage(key: string): string {
  try {
    return window.localStorage.getItem(key) ?? memoryStorage.get(key) ?? "";
  } catch {
    return memoryStorage.get(key) ?? "";
  }
}

export function safeSetStorage(key: string, value: string): void {
  memoryStorage.set(key, value);
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Ignore storage quota or private-mode security exceptions
  }
}

export async function copyTextSafe(text: string): Promise<boolean> {
  if (!text) return false;
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below when Clipboard API is blocked by permissions or insecure context
    }
  }
  try {
    const el = document.createElement("textarea");
    el.value = text;
    el.setAttribute("readonly", "");
    el.style.position = "fixed";
    el.style.opacity = "0";
    el.style.pointerEvents = "none";
    document.body.appendChild(el);
    el.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(el);
    return Boolean(ok);
  } catch {
    return false;
  }
}

const TRAP_LABELS_VI: Record<string, string> = {
  T1_MSRP_INFLATION: "Niêm yết bị đẩy cao",
  T2_PUMP_AND_DROP: "Bơm giá rồi hạ ảo",
  T3_SHRINKFLATION_UNIT: "Giảm quy cách / đổi đơn vị",
  T4_GIFT_REMOVAL: "Cắt bớt quà tặng kèm",
  T5_CONDITIONAL_MASK: "Gộp ưu đãi kén điều kiện",
};

export function translateTrapCode(code: string): string {
  return TRAP_LABELS_VI[code] ?? code;
}

export function translateConfidence(confidence: string): string {
  switch (confidence) {
    case "HIGH":
      return "Độ tin cậy cao";
    case "MEDIUM":
      return "Độ tin cậy trung bình";
    default:
      return "Đang tích lũy dữ liệu";
  }
}

const PLATFORM_NAMES_VI: Record<string, string> = {
  tiki: "Tiki",
  cellphones: "CellphoneS",
  fptshop: "FPT Shop",
  tgdd: "Thế Giới Di Động",
  shopee: "Shopee",
  lazada: "Lazada",
  tiktok_shop: "TikTok Shop",
};

export function formatPlatformName(platform: string): string {
  const key = platform.trim().toLowerCase();
  return PLATFORM_NAMES_VI[key] ?? platform.toUpperCase();
}
