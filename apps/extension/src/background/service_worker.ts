import type {
  DeadLetterPayload,
  ExtensionConfig,
  ForceExtractResponse,
  IngestResponse,
  SnapshotPayload,
} from "../shared/types";

const DEFAULT_CONFIG: ExtensionConfig = {
  apiBaseUrl: "http://127.0.0.1:8000",
  ingestToken: "dev-local-ingest-token",
  autoCapture: true,
};

const activeSyncTabs = new Set<number>();

async function getConfig(): Promise<ExtensionConfig> {
  return new Promise((resolve) => {
    chrome.storage.sync.get(DEFAULT_CONFIG, (items) => {
      resolve(items as ExtensionConfig);
    });
  });
}

async function postDeadLetter(dl: DeadLetterPayload): Promise<void> {
  try {
    const cfg = await getConfig();
    const base = cfg.apiBaseUrl.replace(/\/+$/, "");
    await fetch(`${base}/api/v1/ingest/dead-letter`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${cfg.ingestToken}`,
      },
      body: JSON.stringify(dl),
    });
  } catch {
    // Best-effort dead-letter logging
  }
}

async function postSnapshot(payload: SnapshotPayload): Promise<IngestResponse> {
  const cfg = await getConfig();
  const base = cfg.apiBaseUrl.replace(/\/+$/, "");
  const resp = await fetch(`${base}/api/v1/ingest/snapshot`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${cfg.ingestToken}`,
    },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    const detail = await resp.text().catch(() => "");
    if (resp.status === 400 || resp.status === 422) {
      void postDeadLetter({
        platform: payload.platform,
        url: payload.url,
        error_reason: `Snapshot HTTP ${resp.status}: ${detail.slice(0, 300)}`,
        raw_snippet: JSON.stringify(payload).slice(0, 2000),
      });
    }
    throw new Error(`HTTP ${resp.status}${detail ? `: ${detail.slice(0, 120)}` : ""}`);
  }
  return (await resp.json()) as IngestResponse;
}

async function syncPendingTabsSequential(): Promise<{ synced: number; total: number }> {
  const cfg = await getConfig();
  const base = cfg.apiBaseUrl.replace(/\/+$/, "");
  const pendingResp = await fetch(`${base}/api/v1/extension/pending`, {
    headers: { Authorization: `Bearer ${cfg.ingestToken}` },
  });
  if (!pendingResp.ok) {
    throw new Error(`Pending fetch failed: HTTP ${pendingResp.status}`);
  }
  const items = (await pendingResp.json()) as Array<{ url: string; platform?: string }>;
  let synced = 0;

  for (const item of items.slice(0, 15)) {
    const tab = await chrome.tabs.create({ url: item.url, active: false });
    if (tab.id !== undefined) {
      activeSyncTabs.add(tab.id);
      try {
        // Polite wait 7.5s for page load & SPA hydration without double-posting via autoCapture
        await new Promise((r) => setTimeout(r, 7500));
        const res = (await chrome.tabs.sendMessage(tab.id, {
          type: "DEALTRUTH_FORCE_EXTRACT",
          showOverlay: false,
        })) as ForceExtractResponse | undefined;
        if (res?.ok && res?.payload) {
          synced += 1;
        } else {
          void postDeadLetter({
            platform: item.platform || "unknown",
            url: item.url,
            error_reason: res?.error || "Watchlist sync extract/ingest failed",
          });
        }
      } catch (err) {
        void postDeadLetter({
          platform: item.platform || "unknown",
          url: item.url,
          error_reason: `Watchlist sync messaging error: ${String(err).slice(0, 300)}`,
        });
      } finally {
        activeSyncTabs.delete(tab.id);
        await chrome.tabs.remove(tab.id).catch(() => undefined);
      }
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
  return { synced, total: items.length };
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "DEALTRUTH_SHOULD_AUTO_CAPTURE") {
    getConfig()
      .then((cfg) => {
        const isSyncTab = sender.tab?.id !== undefined && activeSyncTabs.has(sender.tab.id);
        sendResponse({ autoCapture: cfg.autoCapture && !isSyncTab });
      })
      .catch(() => sendResponse({ autoCapture: false }));
    return true;
  }
  if (msg?.type === "DEALTRUTH_CAPTURE_SNAPSHOT") {
    postSnapshot(msg.payload as SnapshotPayload)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  if (msg?.type === "DEALTRUTH_REPORT_DEAD_LETTER") {
    postDeadLetter(msg.payload as DeadLetterPayload)
      .then(() => sendResponse({ ok: true }))
      .catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg?.type === "DEALTRUTH_SYNC_WATCHLIST") {
    syncPendingTabsSequential()
      .then((res) => sendResponse({ ok: true, ...res }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  return false;
});
