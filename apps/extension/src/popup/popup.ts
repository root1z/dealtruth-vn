import type { ForceExtractResponse } from "../shared/types";

const apiInput = document.getElementById("apiBaseUrl") as HTMLInputElement;
const tokenInput = document.getElementById("ingestToken") as HTMLInputElement;
const autoCheck = document.getElementById("autoCapture") as HTMLInputElement;
const statusEl = document.getElementById("statusText") as HTMLDivElement;
const themeBtn = document.getElementById("themeBtn") as HTMLButtonElement;

let uiTheme: "paper" | "night" = "paper";

function applyPopupTheme(next: "paper" | "night"): void {
  uiTheme = next;
  document.documentElement.dataset.theme = next;
  themeBtn.textContent = next === "paper" ? "Đêm Ấm" : "Giấy Ấm";
}

chrome.storage.sync.get(
  {
    apiBaseUrl: "http://127.0.0.1:8000",
    ingestToken: "dev-local-ingest-token",
    autoCapture: true,
    uiTheme: "paper",
  },
  (cfg) => {
    apiInput.value = cfg.apiBaseUrl;
    tokenInput.value = cfg.ingestToken;
    autoCheck.checked = Boolean(cfg.autoCapture);
    applyPopupTheme(cfg.uiTheme === "night" ? "night" : "paper");
  }
);

themeBtn?.addEventListener("click", () => {
  const next = uiTheme === "paper" ? "night" : "paper";
  applyPopupTheme(next);
  chrome.storage.sync.set({ uiTheme: next });
});

document.getElementById("saveBtn")?.addEventListener("click", async () => {
  const apiBaseUrl = apiInput.value.trim();
  const ingestToken = tokenInput.value.trim();
  let parsedUrl: URL;
  try {
    parsedUrl = new URL(apiBaseUrl);
  } catch {
    statusEl.textContent = "URL API không hợp lệ.";
    return;
  }

  let permissionNotice = "";
  if (parsedUrl.protocol === "https:") {
    try {
      const granted = await chrome.permissions.request({
        origins: [`${parsedUrl.origin}/*`],
      });
      if (!granted) {
        permissionNotice = " (chưa cấp quyền HTTPS host)";
      }
    } catch {
      permissionNotice = " (không thể xin quyền HTTPS host)";
    }
  }

  chrome.storage.sync.set(
    {
      apiBaseUrl,
      ingestToken,
      autoCapture: autoCheck.checked,
      uiTheme,
    },
    () => {
      statusEl.textContent = `Đã lưu cấu hình đồng bộ${permissionNotice}.`;
    }
  );
});

document.getElementById("scanTabBtn")?.addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  statusEl.textContent = "Đang trích xuất và gửi giá lên API...";
  chrome.tabs.sendMessage(
    tab.id,
    { type: "DEALTRUTH_FORCE_EXTRACT" },
    (res: ForceExtractResponse | undefined) => {
      if (chrome.runtime.lastError || !res) {
        statusEl.textContent = "Trang này không phải trang chi tiết sản phẩm hỗ trợ.";
        return;
      }
      if (!res.payload) {
        statusEl.textContent =
          res.error || "Trang này không phải trang chi tiết sản phẩm hỗ trợ.";
        return;
      }
      if (!res.ok) {
        statusEl.textContent = `Lỗi gửi API: ${res.error || "Unknown"}`;
        return;
      }
      statusEl.textContent = `Đã gửi: ${res.payload.selling_price_vnd.toLocaleString("vi-VN")}đ`;
    }
  );
});

document.getElementById("syncBtn")?.addEventListener("click", () => {
  statusEl.textContent = "Đang chạy Watchlist Sync tuần tự (giãn cách an toàn)...";
  chrome.runtime.sendMessage({ type: "DEALTRUTH_SYNC_WATCHLIST" }, (res) => {
    if (chrome.runtime.lastError) {
      statusEl.textContent = `Lỗi đồng bộ: ${chrome.runtime.lastError.message}`;
      return;
    }
    if (res?.ok) {
      statusEl.textContent = `Hoàn tất: ${res.synced}/${res.total} sản phẩm.`;
    } else {
      statusEl.textContent = `Lỗi đồng bộ: ${res?.error || "Unknown"}`;
    }
  });
});
