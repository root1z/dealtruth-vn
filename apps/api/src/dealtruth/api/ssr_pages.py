"""Public Server-Side Rendered (SSR) Consumer Pages, Calculators (OPP_04 + OPP_05), Legal Disclosure & Sitemap."""

import html
import json
import re
import unicodedata

from fastapi import Request

from dealtruth.opp04_05 import compute_opp05_checkout_optimization

_SVG_FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect x='1.5' y='1.5' width='29' height='29' rx='8' fill='%23ffc531' stroke='%2317140d' stroke-width='3'/%3E"
    "%3Cpath d='M6 18c3.5-8 7.5 6 11-2 2.5-6 5 4 7 0' fill='none' stroke='%2317140d' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E"
)

_SSR_FONTS_HEAD = f"""  <link rel="icon" type="image/svg+xml" href="{_SVG_FAVICON}" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700;800&family=Bricolage+Grotesque:opsz,wght@12..96,700;12..96,800&family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,700&family=IBM+Plex+Mono:wght@400;500;600;700&display=swap" rel="stylesheet" />"""

_TRAP_LABELS_VI: dict[str, str] = {
    "T1_MSRP_INFLATION": "Niêm yết bị đẩy cao",
    "T2_PUMP_AND_DROP": "Bơm giá rồi hạ ảo",
    "T3_SHRINKFLATION_UNIT": "Giảm quy cách / đổi đơn vị",
    "T4_GIFT_REMOVAL": "Cắt bớt quà tặng kèm",
    "T5_CONDITIONAL_MASK": "Gộp ưu đãi kén điều kiện",
}

_PLATFORM_LABELS_VI: dict[str, str] = {
    "tiki": "Tiki",
    "cellphones": "CellphoneS",
    "fptshop": "FPT Shop",
    "tgdd": "Thế Giới Di Động",
    "shopee": "Shopee",
    "lazada": "Lazada",
    "tiktok_shop": "TikTok Shop",
}


def resolve_public_base_url(request: Request, configured_base_url: str = "") -> str:
    """Return configured PUBLIC_BASE_URL or safely derive from forwarded headers."""
    clean_cfg = (configured_base_url or "").strip().rstrip("/")
    if clean_cfg.startswith(("http://", "https://")):
        return clean_cfg
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
        or "localhost:5173"
    ).split(",")[0].strip()
    return f"{proto}://{host}"


def _fmt_vnd(amount: int | None) -> str:
    if amount is None:
        return "—"
    return f"{amount:,.0f} ₫".replace(",", ".")


def _fmt_num_dots(amount: int) -> str:
    return f"{max(0, int(amount)):,}".replace(",", ".")


def _verdict_badge_vi(verdict: str) -> tuple[str, str]:
    mapping = {
        "GENUINE_DEEP_DEAL": ("Giảm Thật Sâu", "badge-real"),
        "GENUINE_MODEST_DEAL": ("Giảm Thật Nhẹ", "badge-modest"),
        "FAKE_DISCOUNT_PUMP_AND_DROP": ("Cảnh Báo Bơm Giá Ảo", "badge-fake"),
        "OVERPRICED_VS_HISTORY": ("Đắt Hơn Thường Ngày", "badge-amber"),
        "NO_REAL_DISCOUNT": ("Giá Bình Ổn", "badge-neutral"),
    }
    return mapping.get(verdict, ("Đang Tích Lũy Lịch Sử", "badge-modest"))


def _dedupe_opp05_for_public(offers: list[dict], limit: int = 2) -> list[dict]:
    """Select distinct high-priority payment offers without repeating iOS/Android twins."""
    selected: list[dict] = []
    seen_families: set[str] = set()
    for off in offers:
        merchant = str(off.get("merchant") or "").lower()
        family = "beapp" if merchant.startswith("beapp") else (str(off.get("kind") or "") + ":" + merchant)
        if family in seen_families:
            continue
        seen_families.add(family)
        selected.append(off)
        if len(selected) >= limit:
            break
    return selected


def _fold_vi_search(text: str) -> str:
    raw = (text or "").replace("đ", "d").replace("Đ", "D")
    stripped = "".join(
        ch for ch in unicodedata.normalize("NFD", raw) if unicodedata.category(ch) != "Mn"
    )
    return re.sub(r"\s+", " ", stripped).strip().lower()


def _render_ssr_topbar(active_nav: str, *, telegram_handle: str) -> str:
    nav_items = [
        ("/", "Bảng giá", "deals"),
        ("/?tab=compare", "So sánh đa sàn", "compare"),
        ("/?tab=vouchers", "Kho mã giảm", "vouchers"),
        ("/cong-cu", "Máy tính & Radar", "tools"),
        ("/chinh-sach", "Minh bạch", "policy"),
    ]
    links_html = "".join(
        f"<a class='dtp-ssr-navlink{' active' if key == active_nav else ''}' href='{href}'>{label}</a>"
        for href, label, key in nav_items
    )
    return (
        "<header class='dtp-ssr-header'>"
        "<div class='dtp-ssr-header-inner'>"
        "<a href='/' class='dtp-ssr-brand'>"
        "<span class='dtp-ssr-mark' aria-hidden='true'>"
        "<svg width='22' height='22' viewBox='0 0 28 28' fill='none'>"
        "<path d='M4 16 C8 6, 13 22, 17 12 C20 5, 23 18, 25 13' stroke='#17140d' stroke-width='3.2' stroke-linecap='round'/>"
        "</svg>"
        "</span>"
        "<span><span class='dtp-ssr-bname'>DealTruth VN</span><span class='dtp-ssr-bsub'>Kiểm tra giá thật</span></span>"
        "</a>"
        f"<nav class='dtp-ssr-nav' aria-label='Điều hướng chính'>{links_html}</nav>"
        f"<a class='btn dtp-ssr-tg' href='https://t.me/{html.escape(telegram_handle, quote=True)}' target='_blank' rel='noopener noreferrer'>Telegram</a>"
        "</div>"
        "</header>"
    )


_SSR_SHARED_CSS = """
:root {
  --bg-canvas: #f5efe2;
  --bg-sheet: #ffffff;
  --bg-inset: #faf6ed;
  --ink-primary: #17140d;
  --ink-secondary: #453f35;
  --ink-muted: #5c5549;
  --border-hair: #17140d;
  --border-ink: #17140d;
  --audit-real: #096b62;
  --audit-real-bg: #dff7f4;
  --audit-real-border: #17140d;
  --audit-modest: #4b3bc9;
  --audit-modest-bg: #efeafd;
  --audit-modest-border: #17140d;
  --audit-fake: #7a1210;
  --audit-fake-bg: #ffe4e3;
  --audit-fake-border: #17140d;
  --audit-amber: #17140d;
  --audit-amber-bg: #ffc531;
  --teal: #12b3a4;
  --mustard: #ffc531;
  --violet: #6b5be6;
  --sky: #3aa0ff;
  --cta: #ff5b57;
  --cta-hover: #e84c48;
  --font-display: "Bricolage Grotesque", "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
  --font-sans: "DM Sans", "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
}
* { box-sizing: border-box; }
::selection { background: var(--mustard); color: var(--ink-primary); }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg-canvas);
  color: var(--ink-primary);
  font-family: var(--font-sans);
  font-size: 14px;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
.dtp-ssr-header {
  position: sticky;
  top: 0;
  z-index: 30;
  background: var(--bg-canvas);
  border-bottom: 3px solid var(--border-ink);
}
.dtp-ssr-header-inner {
  max-width: 1320px;
  margin: 0 auto;
  padding: 12px 20px;
  min-height: 70px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.dtp-ssr-brand {
  display: inline-flex;
  align-items: center;
  gap: 11px;
  text-decoration: none;
  color: var(--ink-primary);
  flex-shrink: 0;
}
.dtp-ssr-mark {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: var(--mustard);
  border: 3px solid var(--border-ink);
  box-shadow: 4px 4px 0 #17140d;
  display: grid;
  place-items: center;
}
.dtp-ssr-bname {
  display: block;
  font-family: var(--font-display);
  font-size: 19px;
  font-weight: 800;
  letter-spacing: -0.025em;
  line-height: 1.08;
}
.dtp-ssr-bsub {
  display: block;
  font-size: 12px;
  font-weight: 700;
  color: var(--ink-secondary);
}
.dtp-ssr-nav {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.dtp-ssr-navlink {
  text-decoration: none;
  color: var(--ink-primary);
  background: var(--bg-sheet);
  border: 2.5px solid var(--border-ink);
  box-shadow: 3px 3px 0 #17140d;
  font-size: 13px;
  font-weight: 700;
  padding: 7px 13px;
  border-radius: 9999px;
  white-space: nowrap;
  transition: transform 150ms ease-out, box-shadow 150ms ease-out;
}
.dtp-ssr-navlink:hover {
  transform: translate(1px, 1px);
  box-shadow: 2px 2px 0 #17140d;
  background: var(--bg-inset);
}
.dtp-ssr-navlink.active {
  background: var(--teal);
  color: var(--ink-primary);
}
.dtp-ssr-tg {
  min-height: 38px;
  padding: 6px 14px;
  font-size: 13px;
}
.wrap { max-width: 1320px; margin: 0 auto; padding: 24px 20px 56px; }
.prose-wrap { max-width: 780px; margin: 0 auto; }
.prose-wrap p, .prose-wrap li { max-width: 58ch; }
header.top {
  background: var(--bg-sheet);
  border: 3px solid var(--border-ink);
  box-shadow: 8px 8px 0 #17140d;
  border-radius: 22px;
  padding: 20px 24px;
  margin-bottom: 20px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
}
h1, h2, h3 {
  font-family: var(--font-display);
  margin: 0;
  letter-spacing: -0.025em;
  text-wrap: balance;
  line-height: 1.2;
}
p, li, .lead, .disclosure-copy { text-wrap: pretty; }
.lead { margin: 6px 0 0; font-size: 14.5px; color: var(--ink-secondary); }
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 700;
  color: var(--ink-primary);
  text-decoration: none;
  margin-bottom: 8px;
}
.back-link:hover { color: var(--cta); text-decoration: underline; }
.nav-links { display: flex; gap: 10px; flex-wrap: wrap; }
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 16px;
  min-height: 42px;
  border: 3px solid var(--border-ink);
  box-shadow: 5px 5px 0 #17140d;
  background: var(--bg-sheet);
  color: var(--ink-primary);
  text-decoration: none;
  font-family: var(--font-sans);
  font-size: 13.5px;
  font-weight: 700;
  border-radius: 14px;
  cursor: pointer;
  transition: transform 150ms ease-out, box-shadow 150ms ease-out, background-color 150ms ease-out;
}
.btn:hover {
  transform: translate(2px, 2px);
  box-shadow: 3px 3px 0 #17140d;
  background: var(--bg-inset);
}
.btn-primary { background: var(--teal); color: var(--ink-primary); }
.btn-primary:hover { background: #0fa193; }
.btn-real { background: var(--cta); color: var(--ink-primary); }
.btn-real:hover { background: var(--cta-hover); }
.btn:focus-visible, input:focus-visible, select:focus-visible, a:focus-visible {
  outline: 3px solid var(--violet);
  outline-offset: 2px;
}
.card {
  background: var(--bg-sheet);
  border: 3px solid var(--border-ink);
  box-shadow: 8px 8px 0 #17140d;
  border-radius: 22px;
  padding: 20px 22px;
  margin-bottom: 20px;
}
.grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(330px, 1fr)); gap: 20px; }
.field-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-top: 12px; }
label.field-label { display: grid; gap: 5px; min-width: 0; font-size: 12.5px; color: var(--ink-primary); font-weight: 700; }
input, select {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: 9px 12px;
  min-height: 42px;
  border: 2.5px solid var(--border-ink);
  box-shadow: 3px 3px 0 #17140d;
  border-radius: 12px;
  background: var(--bg-inset);
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-primary);
  caret-color: var(--ink-primary);
}
input:focus, select:focus { background: #ffffff; }
input::placeholder { color: var(--ink-muted); opacity: 1; }
.mono { font-family: var(--font-sans); font-variant-numeric: tabular-nums; }
.badge {
  display: inline-flex;
  align-items: center;
  padding: 4px 11px;
  font-size: 12px;
  font-weight: 700;
  border-radius: 9999px;
  border: 2px solid var(--border-ink);
}
.badge-real { background: var(--teal); color: var(--ink-primary); }
.badge-modest { background: var(--mustard); color: var(--ink-primary); }
.badge-fake { background: var(--cta); color: var(--ink-primary); }
.badge-amber { background: var(--mustard); color: var(--ink-primary); }
.badge-neutral { background: var(--bg-canvas); color: var(--ink-primary); }
.result-box {
  margin-top: 16px;
  padding: 14px 16px;
  background: var(--audit-real-bg);
  border: 3px solid var(--border-ink);
  box-shadow: 4px 4px 0 #17140d;
  border-radius: 14px;
}
.flat-list {
  margin-top: 12px;
  border: 3px solid var(--border-ink);
  border-radius: 14px;
  box-shadow: 4px 4px 0 #17140d;
  overflow: hidden;
}
.flat-item {
  padding: 12px 14px;
  background: var(--bg-sheet);
  border-bottom: 2px solid var(--border-ink);
}
.flat-item:last-child { border-bottom: none; }
.flat-item.is-recommended {
  background: var(--audit-real-bg);
  padding-left: 14px;
}
.flat-item-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  font-weight: 700;
  font-size: 14px;
}
.flat-item-head .mono {
  white-space: nowrap;
  flex-shrink: 0;
}
.flat-item-note {
  font-size: 12.5px;
  color: var(--ink-secondary);
  margin-top: 3px;
}
.compliance-note {
  font-size: 12.5px;
  color: var(--ink-muted);
  margin: 4px 0 8px;
}
.search-bar {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.search-bar input { flex: 1 1 260px; width: auto; min-width: 0; }
table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
th, td { text-align: left; padding: 12px 10px; border-bottom: 2px solid var(--border-ink); }
th { font-size: 12px; font-weight: 800; color: var(--ink-primary); background: var(--mustard); }
.disclosure {
  font-size: 13px;
  color: var(--ink-primary);
  background: var(--bg-sheet);
  padding: 14px 18px;
  border: 3px solid var(--border-ink);
  box-shadow: 5px 5px 0 #17140d;
  border-radius: 16px;
  margin-bottom: 18px;
}
.disclosure-copy { max-width: 58ch; margin: 0; }
.toc-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  padding: 12px 16px;
  background: var(--bg-sheet);
  border: 3px solid var(--border-ink);
  box-shadow: 5px 5px 0 #17140d;
  border-radius: 16px;
  margin-bottom: 18px;
}
.toc-bar a {
  font-size: 13px;
  font-weight: 700;
  color: var(--ink-primary);
  background: var(--bg-inset);
  border: 2px solid var(--border-ink);
  text-decoration: none;
  padding: 5px 10px;
  border-radius: 9999px;
}
.toc-bar a:hover { background: var(--mustard); text-decoration: none; }
footer {
  margin-top: 28px;
  background: var(--bg-sheet);
  border-top: 3px solid var(--border-ink);
  padding: 20px;
  font-size: 13px;
  color: var(--ink-secondary);
}
.dtp-ssr-footer-inner {
  max-width: 1320px;
  margin: 0 auto;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.dtp-ssr-footer-links {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
}
.dtp-ssr-footer-links a {
  color: var(--ink-primary);
  text-decoration: none;
  font-weight: 700;
}
.dtp-ssr-footer-links a:hover {
  color: var(--cta);
  text-decoration: underline;
}
@media (max-width: 720px) {
  .dtp-ssr-header-inner { padding: 10px 14px; }
  .dtp-ssr-tg { display: none; }
  .wrap { padding: 16px 14px 40px; }
  .btn, input, select { min-height: 44px; }
  .radar-table thead { display: none; }
  .radar-table, .radar-table tbody, .radar-table tr, .radar-table td { display: block; width: 100%; }
  .radar-table tr {
    padding: 12px 0;
    border-bottom: 2px solid var(--border-ink);
  }
  .radar-table td {
    padding: 3px 0;
    border-bottom: none;
  }
  .radar-table td:last-child { margin-top: 8px; }
  .radar-table td:last-child .btn { width: 100%; }
}
"""


def render_public_tools_hub_html(
    *,
    base_url: str,
    tech_deals: list[dict],
    opp05_offers: list[dict],
    telegram_channel: str,
    calc_params: dict[str, int | float],
) -> str:
    """Render SSR HTML for /cong-cu (OPP_04 Real-Price Calculator + OPP_05 Payment Optimizer + Live Radar)."""
    orig_p = int(calc_params.get("orig", 22_990_000))
    sell_p = int(calc_params.get("sell", 18_990_000))
    old_p = int(calc_params.get("old", 19_990_000))
    shop_v = int(calc_params.get("shop_v", 0))
    plat_v = int(calc_params.get("plat_v", 500_000))
    cond_v = int(calc_params.get("cond_v", 500_000))

    eff_public = max(0, sell_p - shop_v - plat_v)
    eff_cond = max(0, eff_public - cond_v)
    delta_vnd = eff_public - old_p
    delta_pct = (delta_vnd / old_p * 100.0) if old_p > 0 else 0.0
    msrp_inflated = old_p > 0 and orig_p > 1.15 * old_p
    cond_masked = eff_public > 0 and (eff_public - eff_cond) / eff_public >= 0.05

    opp05_calc = compute_opp05_checkout_optimization(item_price_vnd=eff_public)
    tg_handle = (telegram_channel or "@affconsole").strip().lstrip("@")
    concise_offers = _dedupe_opp05_for_public(opp05_offers, limit=2)

    deals_rows_html: list[str] = []
    for d in tech_deals[:18]:
        v_lbl, v_cls = _verdict_badge_vi(str(d.get("verdict") or ""))
        sku_id = int(d["sku_id"])
        title_str = str(d.get("title") or "")
        plat_raw = str(d.get("platform") or "").lower()
        plat_disp = _PLATFORM_LABELS_VI.get(plat_raw, plat_raw.upper())
        shop_raw = str(d.get("shop_name") or "").strip()
        meta_parts = [plat_disp]
        if shop_raw and shop_raw.lower() != plat_disp.lower() and shop_raw.lower() != plat_raw:
            meta_parts.append(shop_raw)
        if d.get("campaign_approved"):
            meta_parts.append("Chính hãng")
        search_blob = html.escape(_fold_vi_search(f"{title_str} {plat_disp} {shop_raw}"), quote=True)
        buy_href = html.escape(str(d.get("buy_url") or d.get("url") or "#"), quote=True)
        delta_s = f" ({d['delta_pct']:+.1f}%)" if d.get("delta_pct") is not None else ""
        old_line = (
            f"{_fmt_vnd(d.get('old_normal_price_vnd'))}{delta_s}"
            if d.get("old_normal_price_vnd") is not None
            else "Đang tích lũy"
        )
        deals_rows_html.append(
            f"<tr data-search='{search_blob}'>"
            f"<td><a href='/deal/{sku_id}' style='color:var(--ink-primary);font-weight:600;text-decoration:none'>{html.escape(title_str)}</a>"
            f"<div style='font-size:12.5px;color:var(--ink-muted);margin-top:2px'>{html.escape(' • '.join(meta_parts))}</div></td>"
            f"<td class='mono' style='font-weight:700;color:var(--audit-real);white-space:nowrap'>{_fmt_vnd(d.get('effective_price_vnd'))}</td>"
            f"<td class='mono' style='white-space:nowrap'>{html.escape(old_line)}</td>"
            f"<td><span class='badge {v_cls}'>{v_lbl}</span></td>"
            f"<td><a class='btn btn-real' href='{buy_href}' rel='nofollow sponsored' target='_blank'>Xem &amp; Mua</a></td>"
            f"</tr>"
        )

    opp05_rows_html: list[str] = []
    for off in concise_offers:
        go_href = html.escape(str(off["tracked_go_path"]), quote=True)
        opp05_rows_html.append(
            f"<div class='flat-item'>"
            f"<div style='font-weight:700;font-size:13.5px'>{html.escape(off['title_vi'])}</div>"
            f"<p class='flat-item-note' style='margin:4px 0'>{html.escape(off['benefit_vi'])}</p>"
            f"<div class='compliance-note'>Lưu ý tuân thủ: {html.escape(off['compliance_note_vi'])}</div>"
            f"<a class='btn btn-primary' href='{go_href}' rel='nofollow sponsored' target='_blank'>Mở trang ưu đãi chính thức</a>"
            f"</div>"
        )

    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": "DealTruth VN — Máy Tính Kiểm Tra Giá Thực 3 Lớp & Radar Công Nghệ",
            "url": f"{base_url}/cong-cu",
            "applicationCategory": "ShoppingApplication",
            "operatingSystem": "All",
            "description": "Công cụ kiểm tra giảm giá thật hay bơm giá ảo ngày đôi theo 3 lớp giá, so sánh phương thức thanh toán tối ưu và theo dõi đồ công nghệ chính hãng.",
        },
        ensure_ascii=False,
    )

    if old_p <= 0:
        verdict_line = "Chưa nhập giá thường ngày — đang hiển thị giá thực trả phổ thông và giá kèm điều kiện."
    elif delta_pct <= -4.0:
        verdict_line = f"Giảm thật {abs(delta_pct):.1f}% (rẻ hơn thường ngày {_fmt_vnd(abs(delta_vnd))})"
    elif delta_pct >= 3.0:
        verdict_line = f"Đắt hơn thường ngày {_fmt_vnd(abs(delta_vnd))} ({delta_pct:+.1f}%)"
    else:
        verdict_line = f"Biến động nhỏ ({delta_pct:+.1f}%) — chưa phải giảm sâu so với nền 30–90 ngày"

    trap_items: list[str] = []
    if msrp_inflated:
        trap_items.append("Cảnh báo: Giá gạch bỏ cao hơn trên 15% so với giá bán thường ngày.")
    if cond_masked:
        trap_items.append("Cảnh báo: Ưu đãi thẻ/thu cũ chiếm từ 5% trở lên, không trộn vào giá giảm đại trà.")

    rec_id = opp05_calc["recommended_option_id"]
    opt_rows_meta = [
        ("ewallet_qr", "opt-ewallet"),
        ("credit_card_cashback", "opt-card"),
        ("installment_0pct", "opt-inst"),
    ]
    opt_divs: list[str] = []
    for opt, (opt_key, dom_prefix) in zip(opp05_calc["options"], opt_rows_meta, strict=True):
        is_rec = opt["id"] == rec_id
        rec_cls = " is-recommended" if is_rec else ""
        opt_divs.append(
            f"<div class='flat-item{rec_cls}' id='{dom_prefix}-row' data-opt-id='{opt_key}'>"
            f"<div class='flat-item-head'>"
            f"<span>{html.escape(opt['label_vi'])}</span>"
            f"<span class='mono' id='{dom_prefix}-val'>{_fmt_vnd(opt['net_outlay_vnd'])}</span>"
            f"</div>"
            f"<div class='flat-item-note' id='{dom_prefix}-note'>{html.escape(opt['note_vi'])}</div>"
            f"</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>DealTruth VN — Máy Tính Kiểm Tra Giá Thực &amp; Radar Công Nghệ</title>
  <meta name="description" content="Kiểm chứng giảm giá thật hay bơm giá ảo trên CellphoneS, Shopee, TikTok Shop, FPT Shop, TGDĐ theo 3 lớp giá và so sánh chi phí ví, thẻ hoàn tiền, trả góp 0%." />
  <link rel="canonical" href="{html.escape(base_url, quote=True)}/cong-cu" />
{_SSR_FONTS_HEAD}
  <script type="application/ld+json">{ld_json}</script>
  <style>{_SSR_SHARED_CSS}</style>
</head>
<body>
  {_render_ssr_topbar("tools", telegram_handle=tg_handle)}
  <div class="wrap">
    <header class="top">
      <div>
        <h1 style="font-size:26px">Máy Tính Giá Thực &amp; Radar Công Nghệ</h1>
        <p class="lead">Tách 3 lớp giá minh bạch, tính chi phí thanh toán ròng và đối chiếu lịch sử 30–90 ngày.</p>
      </div>
      <nav class="nav-links" aria-label="Điều hướng nhanh">
        <a class="btn" href="/">Bảng giá thực hôm nay</a>
        <a class="btn" href="/chinh-sach">Chính sách &amp; Minh bạch</a>
      </nav>
    </header>

    <div class="disclosure">
      <p class="disclosure-copy">
        <strong>Minh bạch Tiếp thị Liên kết (Affiliate Disclosure):</strong> Một số nút mua hàng dùng liên kết đối tác chính thức — bạn không trả thêm phí, và kết luận giá được tính độc lập từ lịch sử 30–90 ngày (<a href="/chinh-sach">xem chi tiết</a>).
      </p>
    </div>

    <section class="card" aria-label="Tìm nhanh sản phẩm đã kiểm toán">
      <div class="search-bar">
        <input
          type="text"
          id="radar-search"
          aria-label="Tìm sản phẩm trong Radar hoặc mở so sánh đa sàn"
          placeholder="Tìm nhanh iPhone 16, MacBook M3, Sony WH-1000XM5, JBL Go 4..."
        />
        <a class="btn" href="/?tab=compare" id="radar-compare-link">Mở So Sánh Đa Sàn</a>
      </div>
    </section>

    <div class="grid-2">
      <section class="card" aria-labelledby="calc-opp04-heading">
        <h2 id="calc-opp04-heading" style="font-size:21px">Kiểm Tra Giảm Giá Thật Hay Ảo Ngày Đôi</h2>
        <p class="lead">Nhập mức giá trên trang sản phẩm để tách riêng mã công khai ai cũng dùng được và ưu đãi kén thẻ/thu cũ.</p>
        <form method="get" action="/cong-cu" id="opp04-form">
          <div class="field-grid">
            <label class="field-label">Giá gạch bỏ (Niêm yết)
              <input type="text" inputmode="numeric" class="mono" name="orig" id="in-orig" value="{_fmt_num_dots(orig_p)}" />
            </label>
            <label class="field-label">Giá bán hiện tại
              <input type="text" inputmode="numeric" class="mono" name="sell" id="in-sell" value="{_fmt_num_dots(sell_p)}" />
            </label>
            <label class="field-label">Giá thường ngày (30–90 ngày)
              <input type="text" inputmode="numeric" class="mono" name="old" id="in-old" value="{_fmt_num_dots(old_p)}" />
            </label>
            <label class="field-label">Mã Shop công khai
              <input type="text" inputmode="numeric" class="mono" name="shop_v" id="in-shopv" value="{_fmt_num_dots(shop_v)}" />
            </label>
            <label class="field-label">Mã sàn công khai
              <input type="text" inputmode="numeric" class="mono" name="plat_v" id="in-platv" value="{_fmt_num_dots(plat_v)}" />
            </label>
            <label class="field-label">Ưu đãi riêng (Thẻ/Thu cũ)
              <input type="text" inputmode="numeric" class="mono" name="cond_v" id="in-condv" value="{_fmt_num_dots(cond_v)}" />
            </label>
          </div>
          <div style="margin-top:12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
            <button type="submit" class="btn btn-primary">Tính Giá Thực 3 Lớp</button>
            <span style="font-size:12.5px;color:var(--ink-muted)">Cập nhật tức thì khi gõ giá hoặc chia sẻ qua URL.</span>
          </div>
        </form>

        <div class="result-box" id="opp04-result" aria-live="polite">
          <div><strong>Lớp 2 — Giá thực trả phổ thông:</strong> <span class="mono" id="out-eff" style="font-size:18px;font-weight:700;color:var(--audit-real)">{_fmt_vnd(eff_public)}</span></div>
          <div style="font-size:13.5px;margin-top:4px"><strong>Lớp 3 — Giá kèm điều kiện riêng:</strong> <span class="mono" id="out-cond">{_fmt_vnd(eff_cond)}</span></div>
          <div style="font-size:13.5px;margin-top:5px"><strong>Đối chiếu giá thường ngày:</strong> <span id="out-verdict-text">{html.escape(verdict_line)}</span></div>
          <div style="font-size:12.5px;color:var(--audit-fake);margin-top:5px;font-weight:600" id="out-traps">{" ".join(trap_items)}</div>
        </div>
      </section>

      <section class="card" aria-labelledby="calc-opp05-heading">
        <h2 id="calc-opp05-heading" style="font-size:21px">So Sánh Ví Điện Tử, Thẻ Hoàn Tiền &amp; Trả Góp 0%</h2>
        <p class="lead">
          Đang tính trên mức giá thực trả <strong class="mono" id="opp05-price-lbl">{_fmt_vnd(eff_public)}</strong> (trả góp 6 tháng, phí chuyển đổi 2,5% vs thẻ hoàn 3% trần 300.000 ₫).
        </p>
        <div class="flat-list" id="opp05-options">
          {"".join(opt_divs)}
        </div>
        {f"<div style='margin-top:14px'><h3 style='font-size:16px'>Ưu Đãi Thanh Toán Chính Thức</h3><div class='flat-list'>{''.join(opp05_rows_html)}</div></div>" if opp05_rows_html else ""}
      </section>
    </div>

    <section class="card" aria-labelledby="radar-heading">
      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:8px">
        <h2 id="radar-heading" style="font-size:22px">Bảng Kiểm Toán Đồ Công Nghệ Chính Hãng (<span id="radar-count">{len(tech_deals)}</span>)</h2>
        <span style="font-size:13px;color:var(--ink-muted)">CellphoneS, FPT Shop, Thế Giới Di Động &amp; Tiki</span>
      </div>
      {
          "<div style='overflow-x:auto'><table class='radar-table'><thead><tr><th>Sản phẩm &amp; Nơi bán</th><th>Giá thực trả</th><th>Giá nền 30–90 ngày</th><th>Kết luận</th><th>Hành động</th></tr></thead><tbody id='radar-tbody'>"
          + "".join(deals_rows_html)
          + "</tbody></table></div>"
          "<p id='radar-empty' style='display:none;color:var(--ink-muted);margin:12px 0 0'>Không có sản phẩm khớp từ khóa trong bảng Radar. Bạn có thể mở So Sánh Đa Sàn để tìm toàn thị trường.</p>"
          if deals_rows_html
          else "<p style='color:var(--ink-muted)'>Đang cập nhật danh mục sản phẩm công nghệ chính hãng.</p>"
      }
    </section>

    <footer>
      <div class="dtp-ssr-footer-inner">
        <span>DealTruth VN — Kiểm chứng giảm giá thực &amp; minh bạch 3 lớp giá.</span>
        <div class="dtp-ssr-footer-links">
          <a href="/">Bảng giá</a>
          <a href="/?tab=compare">So sánh đa sàn</a>
          <a href="/chinh-sach">Chính sách</a>
          <a href="/sitemap.xml">Sitemap</a>
        </div>
      </div>
    </footer>
  </div>

  <script>
    (function () {{
      var form = document.getElementById("opp04-form");
      var numIds = ["in-orig", "in-sell", "in-old", "in-shopv", "in-platv", "in-condv"];
      function parseVnd(str) {{
        var d = String(str || "").replace(/[^\\d]/g, "");
        return d ? Math.max(0, Number(d)) : 0;
      }}
      function fmtDots(n) {{
        return Math.max(0, Math.round(n)).toLocaleString("vi-VN");
      }}
      function fmtVnd(n) {{
        return fmtDots(n) + " ₫";
      }}
      function updateOpp05(eff) {{
        var ewalletPromo = Math.min(eff, 50000);
        var ewalletNet = Math.max(0, eff - ewalletPromo);
        var cashback = Math.min(Math.round(eff * 0.03), 300000);
        var cardNet = Math.max(0, eff - cashback);
        var convFee = Math.round(eff * 0.025);
        var instNet = eff + convFee;
        var monthly = Math.round(instNet / 6);

        var rows = [
          {{ id: "ewallet_qr", rowEl: "opt-ewallet-row", valEl: "opt-ewallet-val", noteEl: "opt-ewallet-note", net: ewalletNet,
             note: "Trừ ngay mã thanh toán QR/Ví ~" + fmtDots(ewalletPromo) + "đ, không phát sinh phí chuyển đổi." }},
          {{ id: "credit_card_cashback", rowEl: "opt-card-row", valEl: "opt-card-val", noteEl: "opt-card-note", net: cardNet,
             note: "Tối ưu nhất nếu tất toán dư nợ đúng hạn 45–55 ngày (0đ lãi phát sinh)." }},
          {{ id: "installment_0pct", rowEl: "opt-inst-row", valEl: "opt-inst-val", noteEl: "opt-inst-note", net: instNet,
             note: convFee > 0 ? "Mỗi tháng trả ~" + fmtDots(monthly) + "đ; tổng chi đội thêm " + fmtDots(convFee) + "đ phí chuyển đổi kỳ hạn." : "Trả góp 0% miễn phí chuyển đổi." }}
        ];
        var bestNet = Math.min(ewalletNet, cardNet, instNet);
        rows.forEach(function (r) {{
          var rowNode = document.getElementById(r.rowEl);
          var valNode = document.getElementById(r.valEl);
          var noteNode = document.getElementById(r.noteEl);
          if (valNode) valNode.textContent = fmtVnd(r.net);
          if (noteNode) noteNode.textContent = r.note;
          if (rowNode) {{
            if (r.net === bestNet) rowNode.classList.add("is-recommended");
            else rowNode.classList.remove("is-recommended");
          }}
        }});
      }}
      function recalc() {{
        var orig = parseVnd(document.getElementById("in-orig").value);
        var sell = parseVnd(document.getElementById("in-sell").value);
        var oldP = parseVnd(document.getElementById("in-old").value);
        var shopV = parseVnd(document.getElementById("in-shopv").value);
        var platV = parseVnd(document.getElementById("in-platv").value);
        var condV = parseVnd(document.getElementById("in-condv").value);

        var eff = Math.max(0, sell - shopV - platV);
        var cond = Math.max(0, eff - condV);
        document.getElementById("out-eff").textContent = fmtVnd(eff);
        document.getElementById("out-cond").textContent = fmtVnd(cond);
        document.getElementById("opp05-price-lbl").textContent = fmtVnd(eff);

        var verdictText = "";
        if (oldP <= 0) {{
          verdictText = "Chưa nhập giá thường ngày — đang hiển thị giá thực trả phổ thông và giá kèm điều kiện.";
        }} else {{
          var dVnd = eff - oldP;
          var dPct = (dVnd / oldP) * 100;
          if (dPct <= -4) {{
            verdictText = "Giảm thật " + Math.abs(dPct).toFixed(1) + "% (rẻ hơn thường ngày " + fmtVnd(Math.abs(dVnd)) + ")";
          }} else if (dPct >= 3) {{
            verdictText = "Đắt hơn thường ngày " + fmtVnd(Math.abs(dVnd)) + " (+" + dPct.toFixed(1) + "%)";
          }} else {{
            verdictText = "Biến động nhỏ (" + dPct.toFixed(1) + "%) — chưa giảm sâu so với nền 30–90 ngày";
          }}
        }}
        document.getElementById("out-verdict-text").textContent = verdictText;

        var traps = [];
        if (oldP > 0 && orig > 1.15 * oldP) traps.push("Cảnh báo: Giá gạch bỏ cao hơn trên 15% so với giá bán thường ngày.");
        if (eff > 0 && (eff - cond) / eff >= 0.05) traps.push("Cảnh báo: Ưu đãi thẻ/thu cũ chiếm từ 5% trở lên, không trộn vào giá giảm đại trà.");
        document.getElementById("out-traps").textContent = traps.join(" ");
        updateOpp05(eff);
      }}
      if (form) {{
        form.addEventListener("input", recalc);
        numIds.forEach(function (id) {{
          var el = document.getElementById(id);
          if (!el) return;
          el.addEventListener("blur", function () {{ el.value = fmtDots(parseVnd(el.value)); }});
        }});
        form.addEventListener("submit", function () {{
          numIds.forEach(function (id) {{
            var el = document.getElementById(id);
            if (el) el.value = String(parseVnd(el.value));
          }});
        }});
      }}

      var searchIn = document.getElementById("radar-search");
      var tbody = document.getElementById("radar-tbody");
      var cmpLink = document.getElementById("radar-compare-link");
      var countEl = document.getElementById("radar-count");
      var emptyEl = document.getElementById("radar-empty");
      function foldVi(s) {{
        return String(s || "")
          .replace(/đ/g, "d")
          .replace(/Đ/g, "D")
          .normalize("NFD")
          .replace(/[\\u0300-\\u036f]/g, "")
          .replace(/\\s+/g, " ")
          .trim()
          .toLowerCase();
      }}
      if (searchIn) {{
        searchIn.addEventListener("input", function () {{
          var rawQ = searchIn.value.trim();
          var q = foldVi(rawQ);
          if (cmpLink) {{
            cmpLink.href = rawQ ? "/?tab=compare&q=" + encodeURIComponent(rawQ) : "/?tab=compare";
          }}
          if (!tbody) return;
          var rows = tbody.querySelectorAll("tr");
          var shown = 0;
          rows.forEach(function (tr) {{
            var hay = foldVi(tr.getAttribute("data-search") || "");
            var ok = !q || hay.indexOf(q) !== -1;
            tr.style.display = ok ? "" : "none";
            if (ok) shown += 1;
          }});
          if (countEl) countEl.textContent = String(shown);
          if (emptyEl) emptyEl.style.display = shown === 0 ? "block" : "none";
        }});
      }}
    }})();
  </script>
</body>
</html>"""


def _build_deal_price_svg(
    *,
    orig_p: int,
    sell_p: int,
    eff_p: int,
    old_p: int | None,
) -> str:
    """Build a compact responsive inline SVG comparing the product's price layers."""
    rows: list[tuple[str, int, str]] = []
    if orig_p > 0:
        rows.append(("Niêm yết", orig_p, "#ebe3d3"))
    if sell_p > 0:
        rows.append(("Giá bán", sell_p, "#3aa0ff"))
    if eff_p > 0:
        rows.append(("Thực trả", eff_p, "#12b3a4"))
    if old_p is not None and old_p > 0:
        rows.append(("Nền 30–90d", old_p, "#ffc531"))
    if not rows:
        return ""

    max_v = max(v for _, v, _ in rows) or 1
    row_h = 34
    svg_h = 16 + row_h * len(rows)
    bars: list[str] = []
    for idx, (lbl, val, color) in enumerate(rows):
        y = 14 + idx * row_h
        w = max(8, round((val / max_v) * 290))
        bars.append(
            f"<text x='0' y='{y + 15}' font-size='12.5' font-weight='700' fill='#453f35' font-family='DM Sans,Be Vietnam Pro,sans-serif'>{html.escape(lbl)}</text>"
            f"<rect x='98' y='{y + 2}' width='{w}' height='16' rx='5' fill='{color}' stroke='#17140d' stroke-width='2' />"
            f"<text x='{108 + w}' y='{y + 15}' font-size='12.5' font-weight='800' fill='#17140d' font-family='DM Sans,Be Vietnam Pro,sans-serif'>{html.escape(_fmt_vnd(val))}</text>"
        )
    return (
        f"<svg viewBox='0 0 540 {svg_h}' width='540' height='{svg_h}' role='img' "
        "aria-label='So sánh trực quan các tầng giá sản phẩm' "
        "style='width:100%;max-width:540px;height:auto;display:block;margin:8px 0 8px'>"
        + "".join(bars)
        + "</svg>"
    )


def render_public_deal_detail_html(
    *,
    base_url: str,
    sku_detail: dict,
    opp05_offers: list[dict],
    telegram_channel: str,
) -> str:
    """Render SSR HTML for /deal/{sku_id} with Product JSON-LD, 3-layer audit, and OPP_05 payment box."""
    info = sku_detail["sku_info"]
    analysis = sku_detail.get("analysis")
    cross_quotes = sku_detail.get("cross_shop_quotes") or []
    title_str = str(info["title"])
    plat_raw = str(info["platform"]).lower()
    plat_str = _PLATFORM_LABELS_VI.get(plat_raw, plat_raw.upper())
    shop_str = str(info["shop_name"] or plat_str)
    buy_url = str(info.get("affiliate_url") or info["url"])

    if analysis:
        bd = analysis["current_breakdown"]
        eff_p = int(bd["effective_public_price_vnd"])
        sell_p = int(bd["selling_price_vnd"])
        orig_p = int(bd["original_price_vnd"])
        cond_p = int(bd["conditional_promo_price_vnd"])
        baseline = analysis.get("baseline") or {}
        old_p = baseline.get("old_normal_price_vnd")
        min90_p = baseline.get("min_90d_price_vnd")
        raw_clean_days = float(baseline.get("clean_observed_days") or 0.0)
        clean_days = max(1, round(raw_clean_days)) if baseline else 1
        verdict = str(analysis["verdict"])
        summary_vi = re.sub(
            r"\(\d+\.\d+/7 ngày tối thiểu\)",
            f"({clean_days}/7 ngày tối thiểu)",
            str(analysis["summary_vi"]),
        )
        traps = analysis.get("traps") or []
    else:
        eff_p, sell_p, orig_p, cond_p, old_p, min90_p = 0, 0, 0, 0, None, None
        raw_clean_days = 0.0
        clean_days = 1
        verdict = "INSUFFICIENT_HISTORY"
        summary_vi = "Chưa đủ lịch sử (1/7 ngày tối thiểu) — đang tích lũy dữ liệu giá hàng ngày."
        traps = []

    v_lbl, v_cls = _verdict_badge_vi(verdict)
    opp05_calc = compute_opp05_checkout_optimization(item_price_vnd=eff_p or sell_p)
    tg_handle = (telegram_channel or "@affconsole").strip().lstrip("@")
    concise_offers = _dedupe_opp05_for_public(opp05_offers, limit=2)

    ld_product = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": title_str,
        "brand": {"@type": "Brand", "name": shop_str},
        "description": summary_vi,
        "offers": {
            "@type": "Offer",
            "url": f"{base_url}/deal/{info['sku_id']}",
            "priceCurrency": "VND",
            "price": eff_p or sell_p,
            "availability": "https://schema.org/InStock",
            "seller": {"@type": "Organization", "name": shop_str},
        },
    }

    if traps:
        traps_html = (
            "<ul style='margin:6px 0 0;padding-left:18px'>"
            + "".join(
                f"<li><strong>{html.escape(_TRAP_LABELS_VI.get(str(t['code']), str(t['code'])))}:</strong> {html.escape(str(t['message']))}</li>"
                for t in traps
            )
            + "</ul>"
        )
    elif verdict != "INSUFFICIENT_HISTORY" and raw_clean_days >= 7:
        traps_html = (
            "<p style='color:var(--audit-real);font-weight:600;margin:6px 0 0'>"
            "Không phát hiện bẫy bơm giá ảo, tráo voucher hay cắt quà tặng kèm trên sản phẩm này."
            "</p>"
        )
    else:
        traps_html = (
            "<p style='color:var(--ink-secondary);margin:6px 0 0'>"
            "Đang tích lũy tối thiểu 7 ngày lịch sử giá để kết luận bơm giá ảo (hiện đã đối chiếu giá niêm yết, giá bán công khai và ưu đãi thanh toán)."
            "</p>"
        )

    cross_html = ""
    if cross_quotes:
        rows = "".join(
            f"<tr><td>{html.escape(_PLATFORM_LABELS_VI.get(str(q['platform']).lower(), str(q['platform']).upper()))}</td>"
            f"<td>{html.escape(str(q['shop_name']))}</td>"
            f"<td class='mono' style='font-weight:700'>{_fmt_vnd(int(q['effective_public_price_vnd']))}</td>"
            f"<td><a class='btn' href='{html.escape(str(q.get('buy_url') or q['url']), quote=True)}' rel='nofollow sponsored' target='_blank'>Xem nơi bán</a></td></tr>"
            for q in cross_quotes
        )
        cross_html = (
            "<section class='card'><h2 style='font-size:20px;margin-bottom:8px'>Đối Chiếu Giá Chéo Giữa Các Chuỗi Bán Lẻ</h2>"
            f"<div style='overflow-x:auto'><table><thead><tr><th>Sàn / Chuỗi</th><th>Gian hàng</th><th>Giá thực trả</th><th>Liên kết</th></tr></thead><tbody>{rows}</tbody></table></div></section>"
        )

    rec_id = opp05_calc["recommended_option_id"]
    opp05_items_html = "".join(
        f"<div class='flat-item{' is-recommended' if opt['id'] == rec_id else ''}'>"
        f"<div class='flat-item-head'>"
        f"<span>{html.escape(opt['label_vi'])}</span><span class='mono'>{_fmt_vnd(opt['net_outlay_vnd'])}</span></div>"
        f"<div class='flat-item-note'>{html.escape(opt['note_vi'])}</div></div>"
        for opt in opp05_calc["options"]
    )
    opp05_links_html = "".join(
        f"<a class='btn' href='{html.escape(str(off['tracked_go_path']), quote=True)}' rel='nofollow sponsored' target='_blank'>{html.escape(str(off['title_vi']))}</a>"
        for off in concise_offers
    )

    meta_line = plat_str if shop_str.lower() == plat_str.lower() else f"{plat_str} • {shop_str}"
    product_desc = str(info.get("description") or "").strip()
    product_specs = [
        s
        for s in (info.get("specs") or [])
        if isinstance(s, dict) and str(s.get("label") or "").strip() and str(s.get("value") or "").strip()
    ][:10]
    product_info_html = ""
    if product_desc or product_specs:
        desc_block = ""
        if product_desc:
            desc_paras = "".join(
                f"<p style='margin:0 0 6px;font-size:14px;color:var(--ink-secondary)'>{html.escape(line)}</p>"
                for line in (ln.strip() for ln in product_desc.splitlines())
                if line
            )
            desc_block = f"<div>{desc_paras}</div>"
        specs_block = ""
        if product_specs:
            spec_rows = "".join(
                f"<tr><th style='width:38%;color:var(--ink-secondary)'>{html.escape(str(s['label']))}</th>"
                f"<td>{html.escape(str(s['value']))}</td></tr>"
                for s in product_specs
            )
            specs_block = f"<div style='overflow-x:auto;margin-top:10px'><table><tbody>{spec_rows}</tbody></table></div>"
        product_info_html = (
            "<section class='card' style='margin-top:20px'>"
            "<h2 style='font-size:20px;margin-bottom:10px'>Mô Tả &amp; Thông Số Sản Phẩm</h2>"
            f"{desc_block}{specs_block}"
            "</section>"
        )

    price_svg = _build_deal_price_svg(
        orig_p=orig_p,
        sell_p=sell_p,
        eff_p=eff_p,
        old_p=int(old_p) if old_p is not None else None,
    )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(title_str)} — Kiểm Toán Giá Thực | DealTruth VN</title>
  <meta name="description" content="{html.escape(summary_vi[:155])}" />
  <link rel="canonical" href="{html.escape(base_url, quote=True)}/deal/{int(info['sku_id'])}" />
{_SSR_FONTS_HEAD}
  <script type="application/ld+json">{json.dumps(ld_product, ensure_ascii=False)}</script>
  <style>{_SSR_SHARED_CSS}</style>
</head>
<body>
  {_render_ssr_topbar("tools", telegram_handle=tg_handle)}
  <div class="wrap">
    <header class="top">
      <div>
        <a class="back-link" href="/cong-cu">← Quay lại Radar &amp; Máy Tính Giá Thực</a>
        <h1 style="font-size:26px">{html.escape(title_str)}</h1>
        <p class="lead">{html.escape(meta_line)}</p>
      </div>
      <div class="nav-links">
        <a class="btn btn-real" href="{html.escape(buy_url, quote=True)}" rel="nofollow sponsored" target="_blank">Xem tại {html.escape(shop_str)}</a>
        <a class="btn" href="/?sku={int(info['sku_id'])}">Mở biểu đồ tương tác</a>
      </div>
    </header>

    <div class="disclosure">
      <p class="disclosure-copy">
        <strong>Công bố minh bạch:</strong> Nút chuyển tới nhà bán lẻ có thể kèm mã đối tác tiếp thị liên kết chính thức. Giá và nhãn kiểm toán được tính độc lập từ lịch sử giá (<a href="/chinh-sach">xem phương pháp</a>).
      </p>
    </div>

    <div class="grid-2">
      <section class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <h2 style="font-size:20px">Hồ Sơ 3 Lớp Giá</h2>
          <span class="badge {v_cls}">{v_lbl}</span>
        </div>
        <p style="margin:8px 0 8px;font-size:14.5px"><strong>{html.escape(summary_vi)}</strong></p>
        {price_svg}
        <table>
          <tbody>
            <tr><th>Giá gạch bỏ (Niêm yết)</th><td class="mono">{_fmt_vnd(orig_p)}</td></tr>
            <tr><th>Lớp 1 — Giá bán hiển thị</th><td class="mono">{_fmt_vnd(sell_p)}</td></tr>
            <tr><th>Lớp 2 — Giá thực trả phổ thông</th><td class="mono" style="font-weight:700;color:var(--audit-real);font-size:17px">{_fmt_vnd(eff_p)}</td></tr>
            <tr><th>Lớp 3 — Giá kèm ưu đãi thẻ / thu cũ</th><td class="mono">{_fmt_vnd(cond_p)}</td></tr>
            <tr><th>Giá thường ngày (30–90 ngày)</th><td class="mono">{_fmt_vnd(old_p)}</td></tr>
            <tr><th>Đáy 90 ngày gần nhất</th><td class="mono">{_fmt_vnd(min90_p)}</td></tr>
          </tbody>
        </table>
        <div style="margin-top:14px">
          <h3 style="font-size:16px">Kiểm Tra 5 Bẫy Giảm Giá Ảo</h3>
          {traps_html}
        </div>
      </section>

      <section class="card">
        <h2 style="font-size:20px">So Sánh Phương Thức Thanh Toán</h2>
        <p class="lead">Tối ưu chi phí ròng cho đơn <strong class="mono">{_fmt_vnd(eff_p or sell_p)}</strong> (QR / Ví, Thẻ hoàn tiền, Trả góp 0%).</p>
        <div class="flat-list">
          {opp05_items_html}
        </div>
        {f"<div style='margin-top:14px;display:flex;gap:8px;flex-wrap:wrap'>{opp05_links_html}</div>" if opp05_links_html else ""}
      </section>
    </div>

    {product_info_html}

    {cross_html}

    <footer>
      <div class="dtp-ssr-footer-inner">
        <span>DealTruth VN • Hồ sơ sản phẩm #{int(info['sku_id'])}</span>
        <div class="dtp-ssr-footer-links">
          <a href="/">Bảng giá</a>
          <a href="/cong-cu">Radar Công nghệ</a>
          <a href="/chinh-sach">Chính sách</a>
        </div>
      </div>
    </footer>
  </div>
</body>
</html>"""


def render_public_policy_html(*, base_url: str, telegram_channel: str) -> str:
    """Render SSR HTML for /chinh-sach (Methodology, Anti-Scraping Policy, Privacy & Affiliate Disclosure)."""
    tg_handle = (telegram_channel or "@affconsole").strip().lstrip("@")
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Phương Pháp Kiểm Toán, Chính Sách Dữ Liệu &amp; Công Bố Affiliate | DealTruth VN</title>
  <meta name="description" content="Công bố minh bạch về thuật toán kiểm toán giá 3 lớp Dual-Anchor, nguyên tắc tuân thủ API chính thống và chính sách tiếp thị liên kết của DealTruth VN." />
  <link rel="canonical" href="{html.escape(base_url, quote=True)}/chinh-sach" />
{_SSR_FONTS_HEAD}
  <style>{_SSR_SHARED_CSS}</style>
</head>
<body>
  {_render_ssr_topbar("policy", telegram_handle=tg_handle)}
  <div class="wrap">
    <div class="prose-wrap">
      <header class="top">
        <div>
          <h1 style="font-size:26px">Chính Sách Hoạt Động &amp; Công Bố Affiliate</h1>
          <p class="lead">Minh bạch phương pháp chấm điểm giá 3 lớp, quyền riêng tư và tuân thủ quy định thanh toán.</p>
        </div>
        <nav class="nav-links" aria-label="Điều hướng chính sách">
          <a class="btn" href="/cong-cu">Máy Tính &amp; Radar</a>
          <a class="btn" href="/">Bảng giá</a>
        </nav>
      </header>

      <nav class="toc-bar" aria-label="Mục lục nội dung">
        <a href="#phuong-phap">1. Phương pháp 3 lớp giá</a>
        <a href="#affiliate">2. Công bố Affiliate</a>
        <a href="#du-lieu-nhnn">3. Dữ liệu &amp; Tuân thủ NHNN</a>
        <a href="#faq">4. Hỏi đáp &amp; Liên hệ</a>
      </nav>

      <section class="card" id="phuong-phap">
        <h2 style="font-size:20px;margin-bottom:8px">1. Phương Pháp Kiểm Toán Giá Độc Lập (3 Lớp Giá)</h2>
        <p>DealTruth VN tách biệt rạch ròi 3 lớp giá trên mỗi phiên bản sản phẩm (SKU): <strong>(1) Giá bán hiển thị</strong>, <strong>(2) Giá thực trả phổ thông</strong> (chỉ trừ mã giảm giá công khai đại trà ai cũng áp được), và <strong>(3) Giá ưu đãi có điều kiện riêng</strong> (thẻ tín dụng, ví điện tử, thu cũ đổi mới, hạng thành viên).</p>
        <p>Kết luận giảm giá thật hay bơm giá ảo được đối chứng với mốc giá thường ngày 30–90 ngày (Dual-Anchor Time-Weighted Mode/Median) và kiểm tra 5 bẫy giảm giá phổ biến từ T1 đến T5.</p>
      </section>

      <section class="card" id="affiliate">
        <h2 style="font-size:20px;margin-bottom:8px">2. Công Bố Tiếp Thị Liên Kết (Affiliate Disclosure)</h2>
        <p>Để duy trì máy chủ và vận hành hệ thống cảnh báo miễn phí cho người mua, một số nút dẫn sang nhà bán lẻ chính hãng (như CellphoneS, FPT Shop, Shopee, TikTok Shop, Tiki) hoặc đối tác thanh toán/ngân hàng số trên website và kênh Telegram <strong>@{html.escape(tg_handle)}</strong> sử dụng liên kết tiếp thị liên kết qua mạng lưới đối tác chính thức.</p>
        <ul>
          <li>Người tiêu dùng <strong>không bao giờ phải trả thêm phụ phí</strong> khi bấm qua liên kết của DealTruth VN.</li>
          <li>Tuân thủ <strong>Luật Thương mại điện tử 122/2025/QH15</strong> và <strong>Luật Quảng cáo sửa đổi 75/2025/QH15</strong>: DealTruth VN công bố minh bạch bản chất nội dung có gắn tiếp thị liên kết; toàn bộ kết quả kiểm toán dựa trên lịch sử chụp giá thực có dấu thời gian (timestamp), thuật toán tự động chấm <em>Giảm Thật / Bơm Giá Ảo</em> không nhận tài trợ để thay đổi nhãn kết luận, và tuyệt đối không hiển thị dữ liệu giả lập trên môi trường vận hành công khai.</li>
          <li>Tiện ích mở rộng trình duyệt (Chrome Extension MV3) là công cụ nội bộ kiểm thử và xác minh dữ liệu, không phát hành công khai cho người tiêu dùng trên Chrome Web Store, tuyệt đối không tự ý chèn cookie ngầm.</li>
        </ul>
      </section>

      <section class="card" id="du-lieu-nhnn">
        <h2 style="font-size:20px;margin-bottom:8px">3. Thu Thập Dữ Liệu Hợp Lệ &amp; Tuân Thủ Tài Chính</h2>
        <ul>
          <li>Hệ thống ưu tiên sử dụng nguồn dữ liệu công khai của chuỗi bán lẻ chính hãng, API đối tác chính thức (AccessTrade API, Shopee Affiliate Open GraphQL API) và dữ liệu người dùng chủ động kiểm tra.</li>
          <li>Các công cụ so sánh thanh toán ví điện tử, thẻ hoàn tiền và trả góp 0% chỉ mang tính chất tham khảo toán học minh bạch; mọi thủ tục mở tài khoản hoặc thẻ đều thực hiện trực tiếp trên ứng dụng chính thức của ngân hàng/tổ chức tài chính, tuân thủ quy định định danh sinh trắc học eKYC (Quyết định 2345/QĐ-NHNN &amp; Thông tư 17/2024/TT-NHNN).</li>
        </ul>
      </section>

      <section class="card" id="faq">
        <h2 style="font-size:20px;margin-bottom:8px">4. Câu Hỏi Thường Gặp &amp; Quyền Riêng Tư</h2>
        <p><strong>Tôi có bị tăng giá khi bấm mua qua DealTruth VN không?</strong> Không. Giá thanh toán tại nhà bán lẻ giữ nguyên hoàn toàn.</p>
        <p><strong>Vì sao có sản phẩm ghi &ldquo;Đang tích lũy lịch sử&rdquo;?</strong> Hệ thống yêu cầu tối thiểu 7 ngày quan sát độc lập mới kết luận giảm thật hoặc bơm giá ảo.</p>
        <p><strong>Quyền riêng tư (Luật Bảo vệ Dữ liệu Cá nhân 91/2025/QH15, hiệu lực 01/01/2026):</strong> DealTruth VN không thu thập, không lưu trữ dữ liệu cá nhân người tiêu dùng B2C (không lưu email, số điện thoại, CCCD, tài khoản ngân hàng, mật khẩu, thông tin thẻ thanh toán hay <code>chat_id</code> trên máy chủ). Lưu ý theo <strong>Điều 20</strong> Luật 91/2025/QH15: việc người dùng chủ động tham gia kênh hoặc nhắn tin với bot Telegram <a href="https://t.me/{html.escape(tg_handle, quote=True)}">@{html.escape(tg_handle)}</a> sử dụng hạ tầng nhắn tin xuyên biên giới theo chính sách riêng tư của Telegram.</p>
      </section>
    </div>
  </div>
</body>
</html>"""
