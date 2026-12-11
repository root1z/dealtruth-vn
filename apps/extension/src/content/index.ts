import type {
  ForceExtractResponse,
  IngestResponse,
  PlatformName,
  SnapshotPayload,
} from "../shared/types";
import { detectPlatform, extractSnapshotFromPage, normalizeProductUrl } from "./extractors";
import { refreshOverlayTheme, renderOverlayHud } from "./overlay";

const HOST_ID = "dealtruth-vn-hud-host";
let currentUiTheme: "paper" | "night" = "paper";

chrome.storage?.sync?.get({ uiTheme: "paper" }, (cfg) => {
  currentUiTheme = cfg.uiTheme === "night" ? "night" : "paper";
});

chrome.storage?.onChanged?.addListener((changes, areaName) => {
  if (areaName === "sync" && changes.uiTheme) {
    currentUiTheme = changes.uiTheme.newValue === "night" ? "night" : "paper";
    refreshOverlayTheme(currentUiTheme);
  }
});
let lastCapturedSignature = "";
let lastDeadLetterKey = "";
let debounceTimer: ReturnType<typeof setTimeout> | null = null;
let captureInFlight = false;

function looksLikeProductPage(platform: PlatformName, rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    const path = parsed.pathname.replace(/^\/+|\/+$/g, "");
    if (!path) return false;
    if (/^(search|tim-kiem|cart|gio-hang|tin-tuc|khuyen-mai)(\/|$)/i.test(path)) {
      return false;
    }
    if (platform === "shopee") {
      return /-i\.\d+\.\d+/.test(rawUrl) || /\/product\/\d+\/\d+/.test(rawUrl);
    }
    if (platform === "lazada") {
      return /-i\d+/.test(rawUrl);
    }
    if (platform === "tiktok_shop") {
      return /\/product\/\d+/.test(rawUrl) || /\/shop\/pdp\//.test(rawUrl);
    }
    if (platform === "tiki") {
      return /-p\d+\.html/.test(rawUrl);
    }
    return true;
  } catch {
    return false;
  }
}

function reportDeadLetter(platform: string, rawUrl: string, errorReason: string): void {
  const url = normalizeProductUrl(rawUrl);
  const key = `${platform}|${url}|${errorReason}`;
  if (key === lastDeadLetterKey) return;
  lastDeadLetterKey = key;
  chrome.runtime.sendMessage(
    {
      type: "DEALTRUTH_REPORT_DEAD_LETTER",
      payload: {
        platform,
        url,
        error_reason: errorReason,
        title: document.title.slice(0, 200),
      },
    },
    () => {
      void chrome.runtime.lastError;
    }
  );
}

function sendSnapshot(
  payload: SnapshotPayload,
  showOverlay: boolean
): Promise<{ ok: boolean; data?: IngestResponse; error?: string }> {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage(
      { type: "DEALTRUTH_CAPTURE_SNAPSHOT", payload },
      (response: { ok: boolean; data?: IngestResponse; error?: string } | undefined) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: chrome.runtime.lastError.message });
          return;
        }
        if (response?.ok && response.data) {
          if (showOverlay) {
            renderOverlayHud(
              response.data,
              () => {
                void captureAndSend({ showOverlay: true, bypassDedup: true });
              },
              currentUiTheme
            );
          }
          resolve({ ok: true, data: response.data });
        } else {
          resolve({ ok: false, error: response?.error || "Ingest failed" });
        }
      }
    );
  });
}

function buildPayloadSignature(payload: SnapshotPayload): string {
  return [
    payload.url,
    payload.platform_sku_id,
    payload.selling_price_vnd,
    payload.original_price_vnd,
    payload.public_vouchers.length,
    payload.conditional_offers.length,
  ].join("|");
}

async function captureAndSend(options?: {
  showOverlay?: boolean;
  bypassDedup?: boolean;
}): Promise<ForceExtractResponse> {
  const showOverlay = options?.showOverlay ?? true;
  const bypassDedup = options?.bypassDedup ?? false;

  const payload = extractSnapshotFromPage();
  if (!payload) {
    const platform = detectPlatform(window.location.href);
    if (platform && looksLikeProductPage(platform, window.location.href)) {
      reportDeadLetter(platform, window.location.href, "extractSnapshotFromPage returned null");
    }
    return {
      ok: false,
      payload: null,
      error: "Trang này không phải trang chi tiết sản phẩm hỗ trợ.",
    };
  }

  const sig = buildPayloadSignature(payload);
  if (!bypassDedup && sig === lastCapturedSignature) {
    return { ok: true, payload };
  }
  if (!bypassDedup && captureInFlight) {
    return { ok: true, payload };
  }

  captureInFlight = true;
  try {
    const res = await sendSnapshot(payload, showOverlay);
    if (res.ok) {
      lastCapturedSignature = sig;
    }
    return {
      ok: res.ok,
      payload,
      data: res.data,
      error: res.error,
    };
  } finally {
    captureInFlight = false;
  }
}

function shouldAutoCapture(): Promise<boolean> {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage(
      { type: "DEALTRUTH_SHOULD_AUTO_CAPTURE" },
      (response: { autoCapture?: boolean } | undefined) => {
        if (chrome.runtime.lastError) {
          resolve(false);
          return;
        }
        resolve(Boolean(response?.autoCapture));
      }
    );
  });
}

async function runPassiveCapture(): Promise<void> {
  if (!(await shouldAutoCapture())) return;
  await captureAndSend({ showOverlay: true, bypassDedup: false });
}

function schedulePassiveCapture(delayMs = 1200): void {
  if (debounceTimer !== null) {
    clearTimeout(debounceTimer);
  }
  debounceTimer = setTimeout(() => {
    debounceTimer = null;
    void runPassiveCapture();
  }, delayMs);
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "DEALTRUTH_FORCE_EXTRACT") {
    void captureAndSend({
      showOverlay: msg.showOverlay !== false,
      bypassDedup: true,
    }).then((result) => sendResponse(result));
    return true;
  }
  return false;
});

function startSpaObserver(): void {
  if (!document.body) return;
  let lastHref = window.location.href;
  const observer = new MutationObserver((mutations) => {
    const hasRelevantMutation = mutations.some((m) => {
      const targetEl = m.target instanceof Element ? m.target : m.target.parentElement;
      return !targetEl?.closest(`#${HOST_ID}`);
    });
    if (!hasRelevantMutation && window.location.href === lastHref) return;
    lastHref = window.location.href;
    schedulePassiveCapture(1200);
  });
  observer.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["aria-checked", "aria-pressed", "class"],
  });
}

window.addEventListener("popstate", () => schedulePassiveCapture(1200));
window.addEventListener("hashchange", () => schedulePassiveCapture(1200));

if (document.body) {
  startSpaObserver();
} else {
  window.addEventListener("DOMContentLoaded", startSpaObserver, { once: true });
}

// Run passive capture after initial SPA hydration settles
schedulePassiveCapture(2200);
