import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Check, ClipboardPaste, Copy, ExternalLink, Loader2, RefreshCw, RotateCcw, Search, Ticket, Trash2 } from "lucide-react";
import { api, fmtVnd } from "../api";
import type { VoucherOfferItem, VoucherVaultResponse } from "../types";
import { copyTextSafe } from "../utils/browser";

interface Props {
  token: string;
  initialPlatform?: string;
  onAuthError?: () => void;
  isOpsMode?: boolean;
}

function formatDiscountHeadline(v: VoucherOfferItem): string {
  if (v.discount_type === "coins") {
    return `Hoàn ${Math.round(v.discount_value).toLocaleString("vi-VN")} Xu`;
  }
  if (v.discount_type === "percent") {
    const capTxt = v.max_discount_vnd ? ` (Tối đa ${fmtVnd(v.max_discount_vnd)})` : "";
    return `Giảm ${v.discount_value}%${capTxt}`;
  }
  return `Giảm ${fmtVnd(Math.round(v.discount_value))}`;
}

function simulateVoucher(v: VoucherOfferItem, orderVnd: number): { ok: boolean; text: string } {
  if (orderVnd <= 0 || v.discount_type === "coins") return { ok: true, text: "" };
  const missing = Math.max(0, v.min_spend_vnd - orderVnd);
  if (missing > 0) {
    return { ok: false, text: `Cần mua thêm ${fmtVnd(missing)} (tối thiểu ${fmtVnd(v.min_spend_vnd)})` };
  }
  let disc =
    v.discount_type === "percent"
      ? Math.round(orderVnd * (v.discount_value / 100))
      : Math.round(v.discount_value);
  if (v.max_discount_vnd && v.max_discount_vnd > 0) {
    disc = Math.min(disc, v.max_discount_vnd);
  }
  disc = Math.min(disc, orderVnd);
  return { ok: true, text: `Áp được cho đơn này: tiết kiệm -${fmtVnd(disc)}` };
}

export function VoucherVaultView({
  token,
  initialPlatform = "ALL",
  onAuthError,
  isOpsMode = false,
}: Props) {
  const [vault, setVault] = useState<VoucherVaultResponse | null>(null);
  const [platform, setPlatform] = useState(initialPlatform);
  const [scope, setScope] = useState("ALL");
  const [query, setQuery] = useState("");
  const [orderSim, setOrderSim] = useState("");
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [showPasteBox, setShowPasteBox] = useState(false);
  const [pasteText, setPasteText] = useState("");
  const [pastePlatform, setPastePlatform] = useState("shopee");
  const [pasteCategory, setPasteCategory] = useState("all");
  const [importing, setImporting] = useState(false);
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [copyFeedback, setCopyFeedback] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const isFirstRender = useRef(true);

  useEffect(() => {
    if (initialPlatform) setPlatform(initialPlatform);
  }, [initialPlatform]);

  async function loadVault(nextPlatform = platform, nextQuery = query, nextScope = scope) {
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await api.fetchVouchers({
        platform: nextPlatform,
        q: nextQuery,
        scope: nextScope,
        limit: 90,
      });
      setVault(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadVault(platform, query, scope);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [platform, scope]);

  useEffect(() => {
    if (isFirstRender.current) {
      isFirstRender.current = false;
      return;
    }
    const timer = window.setTimeout(() => {
      loadVault(platform, query, scope);
    }, 300);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  function handleWriteErr(err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    setErrorMsg(msg);
    const low = msg.toLowerCase();
    if (low.includes("bearer") || low.includes("401") || low.includes("token")) {
      onAuthError?.();
    }
  }

  async function handleSyncAccessTrade() {
    setSyncing(true);
    setErrorMsg("");
    setStatusMsg("Đang đồng bộ kho voucher mới nhất từ ACCESSTRADE (Shopee + Tiki)...");
    try {
      const res = await api.syncAccessTradeVouchers(token, ["tikivn", "shopee"], 5);
      setStatusMsg(
        `Đã đồng bộ ${res.fetched} ưu đãi từ ACCESSTRADE (${res.inserted} mới, ${res.updated} cập nhật).`
      );
      await loadVault();
    } catch (err) {
      setStatusMsg("");
      handleWriteErr(err);
    } finally {
      setSyncing(false);
    }
  }

  async function handlePasteImport(e: FormEvent) {
    e.preventDefault();
    if (!pasteText.trim()) return;
    setImporting(true);
    setErrorMsg("");
    try {
      const res = await api.importVouchersText(token, {
        raw_text: pasteText.trim(),
        default_platform: pastePlatform,
        default_scope: "platform_public",
        default_category: pasteCategory,
      });
      setPasteText("");
      setShowPasteBox(false);
      setStatusMsg(`Đã tách và lưu ${res.parsed_count} mã giảm giá vào Kho Voucher.`);
      await loadVault();
    } catch (err) {
      handleWriteErr(err);
    } finally {
      setImporting(false);
    }
  }

  async function handleRemove(id: number, code: string) {
    if (!window.confirm(`Bạn chắc chắn muốn gỡ mã ${code || "#" + id} khỏi Kho Voucher?`)) {
      return;
    }
    setErrorMsg("");
    try {
      await api.deleteVoucher(token, id);
      await loadVault();
    } catch (err) {
      handleWriteErr(err);
    }
  }

  async function handleCopyCode(id: number, code: string) {
    const ok = await copyTextSafe(code);
    if (ok) {
      setCopiedId(id);
      setCopyFeedback(`Đã sao chép mã ${code}`);
      window.setTimeout(() => {
        setCopiedId((prev) => (prev === id ? null : prev));
        setCopyFeedback("");
      }, 1800);
    } else {
      setCopyFeedback(`Không thể tự copy — bạn hãy sao chép thủ công mã ${code}.`);
    }
  }

  function resetFilters() {
    setPlatform("ALL");
    setScope("ALL");
    setQuery("");
    setOrderSim("");
  }

  const parsedOrderVnd = useMemo(() => {
    const digits = orderSim.replace(/[^\d]/g, "");
    return digits ? Number(digits) : 0;
  }, [orderSim]);

  const byPlat = vault?.by_platform ?? {};
  const shopeeCount = byPlat["shopee"] ?? 0;
  const tikiCount = byPlat["tiki"] ?? 0;
  const otherCount = Object.entries(byPlat)
    .filter(([k]) => k !== "shopee" && k !== "tiki")
    .reduce((acc, [, v]) => acc + v, 0);

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="metrics-rail" aria-label="Thống kê kho voucher">
        <div className="metric-cell">
          <span className="metric-label">Tổng mã đang hiệu lực</span>
          <span className="metric-val">{vault?.total_active ?? 0}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Mã Shopee</span>
          <span className="metric-val" style={{ color: "var(--audit-amber)" }}>
            {shopeeCount}
          </span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Mã Tiki</span>
          <span className="metric-val" style={{ color: "var(--audit-modest)" }}>
            {tikiCount}
          </span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Sàn khác / Ưu đãi riêng</span>
          <span className="metric-val" style={{ color: "var(--audit-real)" }}>
            {otherCount}
          </span>
        </div>
      </div>

      <section className="sheet sheet-pad" aria-label="Bộ lọc Kho Voucher">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="serif" style={{ margin: 0, fontSize: 21 }}>
              {isOpsMode ? "Kho Mã Giảm Giá Sàn (ACCESSTRADE + Nhập Nhanh)" : "Kho Mã Giảm Giá Công Khai Đang Hiệu Lực"}
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--ink-secondary)" }}>
              Lọc theo sàn hoặc nhập thử giá trị đơn hàng để biết chính xác mức giảm thực tế trước khi thanh toán.
              {vault?.last_synced_at
                ? ` Cập nhật lúc ${new Date(vault.last_synced_at).toLocaleString("vi-VN")}.`
                : ""}
            </p>
          </div>
          {isOpsMode && (
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="btn btn-primary" disabled={syncing} onClick={handleSyncAccessTrade}>
                {syncing ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <RefreshCw size={14} aria-hidden="true" />}
                {syncing ? "Đang đồng bộ..." : "Đồng bộ ACCESSTRADE"}
              </button>
              <button type="button" className="btn" onClick={() => setShowPasteBox((v) => !v)}>
                <ClipboardPaste size={14} aria-hidden="true" /> Dán nhanh tin nhắn mã
              </button>
            </div>
          )}
        </div>

        {isOpsMode && showPasteBox && (
          <form
            onSubmit={handlePasteImport}
            style={{
              marginTop: 14,
              paddingTop: 14,
              borderTop: "1px dashed var(--border-hair)",
              display: "grid",
              gap: 10,
            }}
          >
            <div className="filter-pair">
              <label style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                Sàn mặc định (nếu dòng không ghi rõ)
                <select
                  aria-label="Sàn mặc định khi nhập mã"
                  value={pastePlatform}
                  onChange={(e) => setPastePlatform(e.target.value)}
                  style={{ marginTop: 4 }}
                >
                  <option value="shopee">Shopee</option>
                  <option value="tiki">Tiki</option>
                  <option value="lazada">Lazada</option>
                  <option value="tiktok_shop">TikTok Shop</option>
                  <option value="fptshop">FPT Shop</option>
                </select>
              </label>
              <label style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                Ngành hàng áp dụng
                <select
                  aria-label="Ngành hàng áp dụng cho mã nhập tay"
                  value={pasteCategory}
                  onChange={(e) => setPasteCategory(e.target.value)}
                  style={{ marginTop: 4 }}
                >
                  <option value="all">Tất cả ngành hàng</option>
                  <option value="cosmetics_fmcg">Mỹ phẩm &amp; FMCG</option>
                  <option value="tech_appliance">Tech &amp; Gia dụng</option>
                </select>
              </label>
            </div>
            <textarea
              rows={4}
              aria-label="Nội dung tin nhắn chứa mã giảm giá"
              placeholder={"Dán mỗi dòng 1 mã từ nhóm Telegram/Facebook săn sale, VD:\nShopee giảm 15% tối đa 50k đơn từ 199k Mã SP15K12\nLazada giảm 40k đơn từ 250k Mã LAZ40K"}
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
            />
            <div style={{ display: "flex", gap: 8 }}>
              <button type="submit" className="btn btn-primary btn-sm" disabled={importing}>
                {importing ? "Đang tách mã..." : "Tách & Lưu vào Kho"}
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setShowPasteBox(false)}>
                Đóng
              </button>
            </div>
          </form>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadVault(platform, query, scope);
          }}
          className="discover-search-bar"
          style={{ marginTop: 14 }}
        >
          <div style={{ position: "relative", flex: "1 1 240px" }}>
            <Search
              size={14}
              aria-hidden="true"
              style={{ position: "absolute", left: 10, top: 12, color: "var(--ink-muted)" }}
            />
            <input
              className="input"
              aria-label="Tìm tên shop, thương hiệu hoặc mã code"
              style={{ paddingLeft: 30 }}
              placeholder="Tìm tên shop, mã code (VD: HELI08, Anker, Long Hưng...)"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <select
            aria-label="Lọc voucher theo sàn"
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
            style={{ width: "auto" }}
          >
            <option value="ALL">Tất cả sàn</option>
            <option value="shopee">Shopee</option>
            <option value="tiki">Tiki</option>
            <option value="lazada">Lazada</option>
            <option value="tiktok_shop">TikTok Shop</option>
          </select>
          <select
            aria-label="Lọc voucher theo phạm vi"
            value={scope}
            onChange={(e) => setScope(e.target.value)}
            style={{ width: "auto" }}
          >
            <option value="ALL">Mọi phạm vi</option>
            <option value="shop_public">Theo Shop</option>
            <option value="platform_public">Toàn sàn / Ngành</option>
          </select>
          <input
            className="input"
            style={{ width: 175 }}
            placeholder="Thử giá đơn (₫)..."
            value={orderSim}
            onChange={(e) => setOrderSim(e.target.value)}
            aria-label="Thử mức đơn hàng để tính tiền giảm"
          />
          <button type="submit" className="btn" disabled={loading}>
            Lọc mã
          </button>
        </form>
      </section>

      {copyFeedback && (
        <div className="status-strip" style={{ borderLeftColor: "var(--audit-real)" }} role="status" aria-live="polite">
          {copyFeedback}
        </div>
      )}

      {statusMsg && (
        <div className="status-strip" style={{ borderLeftColor: "var(--audit-real)" }} role="status">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="status-strip" style={{ borderLeftColor: "var(--audit-fake)", color: "var(--audit-fake)" }} role="alert">
          {errorMsg}
        </div>
      )}

      {loading ? (
        <div className="sheet sheet-pad" style={{ textAlign: "center", color: "var(--ink-muted)" }}>
          Đang tải danh sách voucher...
        </div>
      ) : !vault || vault.items.length === 0 ? (
        <div className="sheet sheet-pad" style={{ textAlign: "center", color: "var(--ink-muted)", fontSize: 13 }}>
          <div style={{ marginBottom: 10 }}>
            Chưa có mã nào khớp bộ lọc hiện tại.
          </div>
          <button type="button" className="btn btn-sm" onClick={resetFilters}>
            <RotateCcw size={13} aria-hidden="true" /> Đặt lại bộ lọc
          </button>
        </div>
      ) : (
        <div className="voucher-grid">
          {vault.items.map((v) => {
            const sim = parsedOrderVnd > 0 ? simulateVoucher(v, parsedOrderVnd) : null;
            return (
              <article key={v.id} className="sheet voucher-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <span className="mono compare-plat-tag">{v.platform.toUpperCase()}</span>
                    <span className="ledger-meta">
                      {v.scope === "shop_public" ? v.shop_name || "Shop Voucher" : "Toàn sàn / Ngành"}
                    </span>
                  </div>
                  {isOpsMode && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => handleRemove(v.id, v.coupon_code)}
                      aria-label={`Gỡ mã ${v.coupon_code || v.id}`}
                      style={{ color: "var(--ink-muted)" }}
                    >
                      <Trash2 size={13} aria-hidden="true" />
                    </button>
                  )}
                </div>

                <div
                  className="mono"
                  style={{
                    fontSize: 15,
                    fontWeight: 700,
                    color: v.discount_type === "coins" ? "var(--audit-amber)" : "var(--audit-real)",
                    marginTop: 8,
                  }}
                >
                  <Ticket size={14} style={{ verticalAlign: "-2px", marginRight: 5 }} aria-hidden="true" />
                  {formatDiscountHeadline(v)}
                </div>

                <div style={{ fontSize: 13, color: "var(--ink-secondary)", marginTop: 5, lineHeight: 1.45 }}>
                  {v.description || v.title}
                </div>

                <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 6 }}>
                  {v.min_spend_vnd > 0 ? `Đơn từ ${fmtVnd(v.min_spend_vnd)}` : "Không yêu cầu tối thiểu"}
                  {v.end_time ? ` • HSD ${v.end_time}` : ""}
                </div>

                {sim && sim.text && (
                  <div
                    className="mono"
                    style={{
                      marginTop: 7,
                      fontSize: 12,
                      color: sim.ok ? "var(--audit-real)" : "var(--audit-amber)",
                      fontWeight: 600,
                    }}
                  >
                    {sim.text}
                  </div>
                )}

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginTop: 10 }}>
                  {v.coupon_code ? (
                    <button
                      type="button"
                      className="coupon-code-pill"
                      onClick={() => handleCopyCode(v.id, v.coupon_code)}
                    >
                      <span>{v.coupon_code}</span>
                      {copiedId === v.id ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                      <span style={{ fontSize: 12 }}>{copiedId === v.id ? "Đã copy" : "Copy"}</span>
                    </button>
                  ) : (
                    <span className="ledger-meta">Áp tự động trên link</span>
                  )}

                  {(v.aff_link || v.link) && (
                    <a
                      href={v.aff_link || v.link}
                      target="_blank"
                      rel="nofollow sponsored noreferrer"
                      className="btn btn-sm"
                      style={{ textDecoration: "none" }}
                    >
                      Mở áp mã <ExternalLink size={12} aria-hidden="true" />
                    </a>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
