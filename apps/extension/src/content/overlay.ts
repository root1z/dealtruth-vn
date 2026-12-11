import type { IngestResponse } from "../shared/types";

const HOST_ID = "dealtruth-vn-hud-host";

type OverlayTheme = "paper" | "night";

let lastRendered: { resp: IngestResponse; onRecapture: () => void } | null = null;

function fmtVnd(val: number): string {
  return `${val.toLocaleString("vi-VN")} ₫`;
}

function escapeHtml(val: unknown): string {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

interface Palette {
  sheet: string;
  inset: string;
  ink: string;
  muted: string;
  hair: string;
  strong: string;
  real: string;
  realBg: string;
  modest: string;
  modestBg: string;
  fake: string;
  fakeBg: string;
  amber: string;
  amberBg: string;
  neutral: string;
  neutralBg: string;
}

const PALETTES: Record<OverlayTheme, Palette> = {
  paper: {
    sheet: "#FCFBF8",
    inset: "#EFEAE0",
    ink: "#171412",
    muted: "#665E54",
    hair: "#DDD5C7",
    strong: "#171412",
    real: "#1A6B4A",
    realBg: "#E7F3EC",
    modest: "#2A5E7A",
    modestBg: "#E7F1F6",
    fake: "#C43B27",
    fakeBg: "#FCECE9",
    amber: "#9A6310",
    amberBg: "#FAF1E1",
    neutral: "#575047",
    neutralBg: "#EBE5DA",
  },
  night: {
    sheet: "#1D1A17",
    inset: "#26221E",
    ink: "#F2ECE2",
    muted: "#A39A8D",
    hair: "#332E28",
    strong: "#E2D9CB",
    real: "#4EAD7F",
    realBg: "rgba(78, 173, 127, 0.14)",
    modest: "#6BA9CC",
    modestBg: "rgba(107, 169, 204, 0.14)",
    fake: "#E86855",
    fakeBg: "rgba(232, 104, 85, 0.16)",
    amber: "#DFA044",
    amberBg: "rgba(223, 160, 68, 0.15)",
    neutral: "#B7AEA0",
    neutralBg: "#2A2520",
  },
};

function verdictStyle(
  verdict: string,
  p: Palette
): { label: string; color: string; bg: string } {
  switch (verdict) {
    case "GENUINE_DEEP_DEAL":
      return { label: "SALE THẬT SÂU", color: p.real, bg: p.realBg };
    case "GENUINE_MODEST_DEAL":
      return { label: "SALE THẬT NHẸ", color: p.modest, bg: p.modestBg };
    case "FAKE_DISCOUNT_PUMP_AND_DROP":
      return { label: "BƠM GIÁ ẢO", color: p.fake, bg: p.fakeBg };
    case "OVERPRICED_VS_HISTORY":
      return { label: "ĐẮT HƠN THƯỜNG", color: p.amber, bg: p.amberBg };
    case "NO_REAL_DISCOUNT":
      return { label: "BÌNH ỔN / KHÔNG GIẢM", color: p.neutral, bg: p.neutralBg };
    default:
      return { label: "ĐANG TÍCH LŨY", color: p.modest, bg: p.modestBg };
  }
}

export function renderOverlayHud(
  resp: IngestResponse,
  onRecapture: () => void,
  theme: OverlayTheme = "paper"
): void {
  lastRendered = { resp, onRecapture };
  let host = document.getElementById(HOST_ID);
  if (!host) {
    host = document.createElement("div");
    host.id = HOST_ID;
    host.style.cssText =
      "position:fixed;bottom:18px;right:18px;z-index:2147483647;font-family:'Be Vietnam Pro',system-ui,-apple-system,sans-serif;";
    document.body.appendChild(host);
  }
  const shadow = host.shadowRoot || host.attachShadow({ mode: "open" });
  const p = PALETTES[theme];
  const { analysis } = resp;
  const st = verdictStyle(analysis.verdict, p);
  const eff = analysis.current_breakdown.effective_public_price_vnd;
  const oldP = analysis.baseline?.old_normal_price_vnd;
  const min90 = analysis.baseline?.min_90d_price_vnd;
  const pct = analysis.delta_vs_old_pct;
  const pctText = pct !== null && pct !== undefined ? `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%` : "";

  shadow.innerHTML = `
    <style>
      .card {
        width: 332px;
        background: ${p.sheet};
        color: ${p.ink};
        border: 1px solid ${p.hair};
        border-left: 4px solid ${st.color};
        border-radius: 3px;
        box-shadow: 0 8px 24px rgba(20, 16, 12, 0.18);
        padding: 12px 14px;
        font-size: 12.5px;
        line-height: 1.45;
      }
      .top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding-bottom: 8px;
        margin-bottom: 8px;
        border-bottom: 2px solid ${p.strong};
      }
      .brand-kicker {
        font-family: Georgia, "Times New Roman", serif;
        font-weight: 700;
        font-size: 13px;
        letter-spacing: -0.01em;
      }
      .stamp {
        background: ${st.bg};
        border: 1.5px solid ${st.color};
        color: ${st.color};
        font-family: ui-monospace, Menlo, monospace;
        font-weight: 700;
        font-size: 10.5px;
        padding: 2px 7px;
        border-radius: 2px;
        letter-spacing: 0.04em;
        text-transform: uppercase;
      }
      .close {
        background: none;
        border: none;
        color: ${p.muted};
        cursor: pointer;
        font-size: 16px;
        line-height: 1;
        padding: 2px 4px;
      }
      .grid2 {
        display: grid;
        grid-template-columns: 1fr 1fr;
        border: 1px solid ${p.hair};
        margin-bottom: 8px;
      }
      .cell {
        padding: 7px 9px;
      }
      .cell-left {
        background: ${p.inset};
        border-right: 1px solid ${p.hair};
      }
      .cell-label {
        font-family: ui-monospace, Menlo, monospace;
        font-size: 10px;
        text-transform: uppercase;
        color: ${p.muted};
        margin-bottom: 2px;
      }
      .num {
        font-family: ui-monospace, Menlo, monospace;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
      }
      .row {
        display: flex;
        justify-content: space-between;
        font-size: 12px;
        margin: 4px 0;
      }
      .muted { color: ${p.muted}; }
      .trap {
        margin-top: 7px;
        padding: 6px 8px;
        border-radius: 2px;
        background: ${p.fakeBg};
        border: 1px solid ${p.fake};
        color: ${p.ink};
        font-size: 11.5px;
      }
      .actions {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-top: 10px;
        padding-top: 8px;
        border-top: 1px solid ${p.hair};
      }
      .btn {
        background: ${p.ink};
        color: ${p.sheet};
        border: 1px solid ${p.ink};
        border-radius: 2px;
        padding: 5px 10px;
        font-size: 11.5px;
        font-weight: 600;
        cursor: pointer;
      }
      .btn:hover { opacity: 0.88; }
    </style>
    <div class="card">
      <div class="top">
        <div>
          <div class="brand-kicker">DealTruth VN</div>
        </div>
        <div style="display:flex;align-items:center;gap:6px;">
          <span class="stamp">${escapeHtml(st.label)}</span>
          <button class="close" id="dt-close" title="Đóng">×</button>
        </div>
      </div>
      <div class="grid2">
        <div class="cell cell-left">
          <div class="cell-label">Giá cũ chuẩn</div>
          <div class="num">${oldP ? escapeHtml(fmtVnd(oldP)) : "—"}</div>
        </div>
        <div class="cell">
          <div class="cell-label">Thực trả ${pctText ? `(${escapeHtml(pctText)})` : ""}</div>
          <div class="num" style="color:${st.color};">${escapeHtml(fmtVnd(eff))}</div>
        </div>
      </div>
      ${
        min90
          ? `<div class="row">
              <span class="muted">Đáy 90 ngày:</span>
              <span class="num">${escapeHtml(fmtVnd(min90))}${analysis.is_at_90d_low ? " (Đáy!)" : ""}</span>
            </div>`
          : ""
      }
      ${
        analysis.traps.length > 0
          ? `<div class="trap">${escapeHtml(analysis.traps[0].message)}</div>`
          : ""
      }
      <div class="actions">
        <span class="muted num">SKU #${escapeHtml(resp.sku_id)} • ${escapeHtml(analysis.confidence)}</span>
        <button class="btn" id="dt-rescan">Quét lại biến thể</button>
      </div>
    </div>
  `;

  shadow.getElementById("dt-close")?.addEventListener("click", () => host?.remove());
  shadow.getElementById("dt-rescan")?.addEventListener("click", onRecapture);
}

export function refreshOverlayTheme(theme: OverlayTheme): void {
  if (lastRendered && document.getElementById(HOST_ID)) {
    renderOverlayHud(lastRendered.resp, lastRendered.onRecapture, theme);
  }
}
