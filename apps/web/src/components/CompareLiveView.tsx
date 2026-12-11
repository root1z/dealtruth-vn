import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Check, Copy, ExternalLink, GitCompare, Link2, Loader2, Plus, RotateCcw, Search, ShieldCheck, Ticket, Truck } from "lucide-react";
import { api, fmtVnd } from "../api";
import type { DiscoveredProduct, LiveCompareResponse } from "../types";
import { copyTextSafe } from "../utils/browser";

interface Props {
  token: string;
  onTokenChange?: (nextToken: string) => void;
  onTracked: (skuId: number, statusMessage: string) => void;
  onAuthError?: () => void;
  onOpenVouchers?: (platform: string) => void;
  onConvertLink?: (item: DiscoveredProduct) => void;
  isOpsMode?: boolean;
  initialQuery?: string;
}

const PLATFORM_OPTIONS: Array<{ id: string; label: string; publicHint: string; opsHint: string }> = [
  { id: "tiki", label: "Tiki", publicHint: "Tìm trực tiếp", opsHint: "Crawl trực tiếp" },
  { id: "lazada", label: "Lazada", publicHint: "Tìm trực tiếp", opsHint: "Crawl trực tiếp" },
  { id: "fptshop", label: "FPT Shop", publicHint: "Tìm trực tiếp", opsHint: "Crawl trực tiếp" },
  { id: "shopee", label: "Shopee", publicHint: "Voucher & Link", opsHint: "Chrome Ext" },
  { id: "tiktok_shop", label: "TikTok Shop", publicHint: "Voucher & Link", opsHint: "Chrome Ext" },
  { id: "tgdd", label: "TGDĐ", publicHint: "Kiểm tra link", opsHint: "Dán link" },
  { id: "cellphones", label: "CellphoneS", publicHint: "Kiểm tra link", opsHint: "Dán link" },
];

const QUICK_QUERIES: string[] = [
  "sữa TH true milk",
  "AirPods 4",
  "kem chống nắng La Roche-Posay",
  "nồi chiên không dầu",
  "sữa rửa mặt CeraVe",
  "pin sạc dự phòng Anker",
];

type SortKey = "price_asc" | "unit_asc" | "discount_desc" | "sold_desc";

function badgeClass(text: string): string {
  const low = text.toLowerCase();
  if (low.includes("freeship")) return "promo-badge promo-badge-freeship";
  if (low.includes("voucher") || low.includes("giảm") || low.includes("quà") || low.includes("campaign")) {
    return "promo-badge promo-badge-voucher";
  }
  return "promo-badge";
}

function makeItemKey(it: DiscoveredProduct): string {
  return `${it.platform}:${it.platform_item_id}`;
}

export function CompareLiveView({
  token,
  onTracked,
  onAuthError,
  onOpenVouchers,
  onConvertLink,
  isOpsMode = false,
  initialQuery = "",
}: Props) {
  const [copiedVoucherKey, setCopiedVoucherKey] = useState<string | null>(null);
  const [copyStatusText, setCopyStatusText] = useState("");
  const [query, setQuery] = useState(initialQuery);
  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>(["tiki", "lazada", "shopee"]);
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<LiveCompareResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState("");

  const [sortBy, setSortBy] = useState<SortKey>("price_asc");
  const [platformFilter, setPlatformFilter] = useState<string>("ALL");
  const [onlyMall, setOnlyMall] = useState(false);
  const [onlyPromoOrFree, setOnlyPromoOrFree] = useState(false);

  const [checkedKeys, setCheckedKeys] = useState<Record<string, boolean>>({});
  const [trackedKeys, setTrackedKeys] = useState<Record<string, boolean>>({});
  const [savingBatch, setSavingBatch] = useState(false);
  const [savingSingleKey, setSavingSingleKey] = useState<string | null>(null);
  const [trackNotice, setTrackNotice] = useState("");

  async function runCompare(qText: string, plats: string[]) {
    const cleaned = qText.trim();
    if (cleaned.length < 2) {
      setErrorMsg("Từ khóa tìm kiếm cần ít nhất 2 ký tự.");
      return;
    }
    if (plats.length === 0) {
      setErrorMsg("Hãy chọn ít nhất 1 sàn để tìm & so sánh.");
      return;
    }
    setErrorMsg("");
    setTrackNotice("");
    setLoading(true);
    setPlatformFilter("ALL");
    setCheckedKeys({});
    try {
      const res = await api.compareLive(cleaned, plats, 8, "auto");
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const initQ = initialQuery.trim();
    if (initQ.length >= 2) {
      setQuery(initQ);
      runCompare(initQ, selectedPlatforms);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery]);

  function togglePlatform(platId: string) {
    setSelectedPlatforms((prev) =>
      prev.includes(platId) ? prev.filter((p) => p !== platId) : [...prev, platId]
    );
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    runCompare(query, selectedPlatforms);
  }

  function resetResultFilters() {
    setPlatformFilter("ALL");
    setSortBy("price_asc");
    setOnlyMall(false);
    setOnlyPromoOrFree(false);
  }

  const filteredItems = useMemo(() => {
    if (!data) return [];
    const base = data.items.filter((it) => {
      if (platformFilter !== "ALL" && it.platform !== platformFilter) return false;
      if (onlyMall && !it.is_official_mall) return false;
      if (onlyPromoOrFree && !it.has_freeship && it.voucher_discount_vnd === 0 && it.discount_rate_pct === 0) {
        return false;
      }
      return true;
    });

    const sorted = [...base];
    sorted.sort((a, b) => {
      if (sortBy === "unit_asc") {
        const ua = a.unit_price_vnd ?? a.effective_price_vnd;
        const ub = b.unit_price_vnd ?? b.effective_price_vnd;
        return ua - ub;
      }
      if (sortBy === "discount_desc") return b.discount_rate_pct - a.discount_rate_pct;
      if (sortBy === "sold_desc") return b.quantity_sold - a.quantity_sold;
      return a.effective_price_vnd - b.effective_price_vnd;
    });
    return sorted;
  }, [data, platformFilter, onlyMall, onlyPromoOrFree, sortBy]);

  const checkedItemsList = useMemo(() => {
    if (!data) return [];
    return data.items.filter((it) => checkedKeys[makeItemKey(it)]);
  }, [data, checkedKeys]);

  function handleWriteError(err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    setErrorMsg(msg);
    const low = msg.toLowerCase();
    if (low.includes("401") || low.includes("bearer") || low.includes("token")) {
      onAuthError?.();
    }
  }

  async function handleSaveItems(itemsToSave: DiscoveredProduct[], singleKey?: string) {
    if (!data || itemsToSave.length === 0) return;
    setErrorMsg("");
    setTrackNotice("");
    if (singleKey) setSavingSingleKey(singleKey);
    else setSavingBatch(true);

    try {
      const slugBase = data.query
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "");
      const res = await api.trackCompareItems(token, {
        items: itemsToSave.map((it) => ({
          platform: it.platform,
          platform_item_id: it.platform_item_id,
          title: it.title,
          url: it.url,
          shop_name: it.shop_name,
          is_official_mall: it.is_official_mall,
          selling_price_vnd: it.selling_price_vnd,
          original_price_vnd: it.original_price_vnd,
          voucher_discount_vnd: it.voucher_discount_vnd,
          promo_badges: it.promo_badges,
          pack_quantity: it.pack_quantity,
          unit_label: it.unit_label,
          category: it.category,
        })),
        group_slug: itemsToSave.length >= 2 ? `compare-${slugBase || "group"}` : undefined,
        group_name: itemsToSave.length >= 2 ? data.query : undefined,
        category: data.inferred_category,
      });

      const nextTracked: Record<string, boolean> = { ...trackedKeys };
      itemsToSave.forEach((it) => {
        nextTracked[makeItemKey(it)] = true;
      });
      setTrackedKeys(nextTracked);
      setCheckedKeys({});
      const msg =
        res.saved_count >= 2
          ? `Đã lưu ${res.saved_count} sản phẩm vào cùng nhóm đối chiếu chéo trong Sổ Deal.`
          : `Đã lưu "${itemsToSave[0].title}" vào Sổ Deal.`;
      setTrackNotice(msg);
      if (res.sku_ids.length > 0) {
        onTracked(res.sku_ids[0], msg);
      }
    } catch (err) {
      handleWriteError(err);
    } finally {
      setSavingSingleKey(null);
      setSavingBatch(false);
    }
  }

  async function handleCopyVoucher(vKey: string, code: string) {
    if (!code) return;
    const ok = await copyTextSafe(code);
    if (ok) {
      setCopiedVoucherKey(vKey);
      setCopyStatusText(`Đã copy mã ${code}`);
      window.setTimeout(() => {
        setCopiedVoucherKey((prev) => (prev === vKey ? null : prev));
        setCopyStatusText("");
      }, 1800);
    } else {
      setCopyStatusText(`Trình duyệt không hỗ trợ tự copy, vui lòng sao chép thủ công mã ${code}.`);
    }
  }

  const lowestEffPrice = useMemo(() => {
    if (!filteredItems.length) return null;
    return Math.min(...filteredItems.map((x) => x.effective_price_vnd));
  }, [filteredItems]);

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <section className="sheet sheet-pad" aria-label="Tìm kiếm và chọn sàn so sánh giá">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="serif" style={{ margin: 0, fontSize: 21 }}>
              {isOpsMode ? "Tìm kiếm & Crawl So Sánh Giá Đa Sàn" : "Tìm & So Sánh Giá Đa Sàn"}
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--ink-secondary)" }}>
              Nhập tên sản phẩm và chọn sàn để đối chiếu giá thực tế, đơn giá theo hộp/ml và tự khớp voucher công khai.
            </p>
          </div>
          {data && (
            <span className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
              Ngành hàng: {data.inferred_category === "cosmetics_fmcg" ? "Mỹ phẩm & FMCG" : "Tech & Gia dụng"}
            </span>
          )}
        </div>

        <form onSubmit={handleSubmit} className="discover-search-bar" style={{ marginTop: 14 }}>
          <div style={{ position: "relative", flex: "1 1 320px" }}>
            <Search
              size={15}
              aria-hidden="true"
              style={{ position: "absolute", left: 11, top: 12, color: "var(--ink-muted)" }}
            />
            <input
              className="input"
              aria-label="Từ khóa sản phẩm cần so sánh giá"
              style={{ paddingLeft: 34 }}
              placeholder="VD: sữa TH true milk, AirPods 4, kem chống nắng Anessa..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <GitCompare size={14} aria-hidden="true" />}
            {loading ? "Đang tìm giá..." : "Tìm & So sánh giá"}
          </button>
        </form>

        <div className="discover-chips" aria-label="Từ khóa gợi ý">
          {QUICK_QUERIES.map((qText) => (
            <button
              key={qText}
              type="button"
              className="discover-chip"
              onClick={() => {
                setQuery(qText);
                runCompare(qText, selectedPlatforms);
              }}
            >
              {qText}
            </button>
          ))}
        </div>

        <div style={{ marginTop: 14 }}>
          <div className="section-heading" style={{ marginBottom: 6 }}>
            Chọn sàn muốn so sánh
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {PLATFORM_OPTIONS.map((p) => {
              const active = selectedPlatforms.includes(p.id);
              return (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={active}
                  className={`platform-toggle ${active ? "active" : ""}`}
                  onClick={() => togglePlatform(p.id)}
                >
                  <span>{p.label}</span>
                  <span className="platform-hint">{isOpsMode ? p.opsHint : p.publicHint}</span>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {copyStatusText && (
        <div className="status-strip" role="status" aria-live="polite" style={{ borderLeftColor: "var(--audit-real)" }}>
          {copyStatusText}
        </div>
      )}

      {errorMsg && (
        <div className="status-strip" style={{ borderLeftColor: "var(--audit-fake)", color: "var(--audit-fake)" }} role="alert">
          {errorMsg}
        </div>
      )}

      {trackNotice && (
        <div className="status-strip" style={{ borderLeftColor: "var(--audit-real)" }} role="status">
          {trackNotice}
        </div>
      )}

      {!data && !loading && (
        <div className="sheet sheet-pad" style={{ textAlign: "center", color: "var(--ink-secondary)", padding: "32px 20px" }}>
          Chọn một từ khóa gợi ý phía trên hoặc nhập tên sản phẩm bạn muốn mua để hệ thống so sánh giá trực tiếp giữa các sàn.
        </div>
      )}

      {data && (
        <>
          <div className="compare-summary-grid" aria-label="Tổng hợp theo từng sàn">
            {data.platform_summaries.map((sum) => {
              const isOk = sum.status === "ok";
              return (
                <div key={sum.platform} className="sheet compare-card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <span className="mono" style={{ fontWeight: 700, fontSize: 13 }}>
                      {sum.label}
                    </span>
                    <span
                      className="mono"
                      style={{
                        fontSize: 12,
                        padding: "2px 7px",
                        borderRadius: 2,
                        border: "1px solid var(--border-hair)",
                        color: isOk
                          ? "var(--audit-real)"
                          : sum.status === "extension_required" || sum.status === "direct_url_only"
                            ? "var(--audit-amber)"
                            : "var(--audit-fake)",
                      }}
                    >
                      {isOk
                        ? `${sum.count} kết quả`
                        : sum.status === "extension_required"
                          ? "Xem trực tiếp"
                          : sum.status === "direct_url_only"
                            ? "Chờ link SP"
                            : sum.status === "empty"
                              ? "0 kết quả"
                              : "Tạm gián đoạn"}
                    </span>
                  </div>

                  {isOk ? (
                    <div style={{ display: "grid", gap: 4, marginTop: 8 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                        <span style={{ color: "var(--ink-muted)" }}>Giá thấp nhất</span>
                        <span className="mono" style={{ fontWeight: 700, color: "var(--audit-real)" }}>
                          {fmtVnd(sum.min_price_vnd)}
                        </span>
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                        <span style={{ color: "var(--ink-muted)" }}>Giá trung vị</span>
                        <span className="mono">{fmtVnd(sum.median_price_vnd)}</span>
                      </div>
                      <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 2 }}>
                        Chính hãng: {sum.mall_count}/{sum.count} • Freeship: {sum.freeship_count}/{sum.count}
                      </div>
                    </div>
                  ) : null}

                  <p style={{ margin: "8px 0 0", fontSize: 12.5, color: "var(--ink-secondary)", lineHeight: 1.45 }}>
                    {sum.note_vi}
                  </p>

                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 10 }}>
                    {sum.search_url && (
                      <a
                        href={sum.search_url}
                        target="_blank"
                        rel="nofollow sponsored noreferrer"
                        className="btn btn-sm"
                        style={{ textDecoration: "none" }}
                      >
                        Tìm trên {sum.label} <ExternalLink size={12} aria-hidden="true" />
                      </a>
                    )}
                    {sum.vault_voucher_count > 0 && onOpenVouchers && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => onOpenVouchers(sum.platform)}
                      >
                        <Ticket size={12} aria-hidden="true" /> Kho mã: {sum.vault_voucher_count}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <section className="sheet" aria-label="Bảng kết quả so sánh chi tiết">
            <div className="ledger-controls" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <select
                  aria-label="Lọc theo sàn trong kết quả"
                  value={platformFilter}
                  onChange={(e) => setPlatformFilter(e.target.value)}
                  style={{ width: "auto" }}
                >
                  <option value="ALL">Tất cả sàn ({data.total_items})</option>
                  {data.platform_summaries
                    .filter((s) => s.count > 0)
                    .map((s) => (
                      <option key={s.platform} value={s.platform}>
                        {s.label} ({s.count})
                      </option>
                    ))}
                </select>
                <select
                  aria-label="Sắp xếp kết quả"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortKey)}
                  style={{ width: "auto" }}
                >
                  <option value="price_asc">Sắp xếp: Giá thấp nhất</option>
                  <option value="unit_asc">Sắp xếp: Giá/đơn vị thấp nhất</option>
                  <option value="discount_desc">Sắp xếp: % Giảm cao nhất</option>
                  <option value="sold_desc">Sắp xếp: Bán chạy nhất</option>
                </select>
                <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 13, cursor: "pointer" }}>
                  <input type="checkbox" checked={onlyMall} onChange={(e) => setOnlyMall(e.target.checked)} />
                  <ShieldCheck size={14} aria-hidden="true" /> Chỉ Mall / Chính hãng
                </label>
                <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 13, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={onlyPromoOrFree}
                    onChange={(e) => setOnlyPromoOrFree(e.target.checked)}
                  />
                  <Truck size={14} aria-hidden="true" /> Có Freeship / Giảm giá
                </label>
              </div>

              {isOpsMode && checkedItemsList.length > 0 && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={savingBatch}
                  onClick={() => handleSaveItems(checkedItemsList)}
                >
                  {savingBatch ? <Loader2 size={13} className="spin" aria-hidden="true" /> : <Plus size={13} aria-hidden="true" />}
                  Lưu &amp; Nhóm so sánh chéo ({checkedItemsList.length} đã chọn)
                </button>
              )}
            </div>

            {filteredItems.length === 0 ? (
              <div style={{ padding: 28, textAlign: "center", color: "var(--ink-muted)", fontSize: 13 }}>
                <div style={{ marginBottom: 10 }}>Không có kết quả nào khớp bộ lọc hiện tại.</div>
                <button type="button" className="btn btn-sm" onClick={resetResultFilters}>
                  <RotateCcw size={13} aria-hidden="true" /> Đặt lại bộ lọc
                </button>
              </div>
            ) : (
              <div>
                {filteredItems.map((it) => {
                  const key = makeItemKey(it);
                  const isSaved = it.already_tracked || Boolean(trackedKeys[key]);
                  const isLowest = lowestEffPrice !== null && it.effective_price_vnd === lowestEffPrice;
                  const isBusy = savingSingleKey === key;
                  return (
                    <div key={key} className="compare-row">
                      <div style={{ display: "flex", alignItems: "flex-start", gap: 10, flex: "1 1 380px", minWidth: 0 }}>
                        {isOpsMode && (
                          <input
                            type="checkbox"
                            aria-label={`Chọn ${it.title}`}
                            checked={Boolean(checkedKeys[key])}
                            onChange={(e) =>
                              setCheckedKeys((prev) => ({ ...prev, [key]: e.target.checked }))
                            }
                            style={{ marginTop: 4, width: 18, height: 18, flexShrink: 0 }}
                          />
                        )}
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                            <span className="mono compare-plat-tag">{it.platform.toUpperCase()}</span>
                            <span className="ledger-meta">
                              {it.shop_name}
                              {it.is_official_mall ? " (Chính hãng)" : ""}
                              {it.rating_average > 0 ? ` • ★ ${it.rating_average.toFixed(1)}` : ""}
                              {it.quantity_sold > 0 ? ` • Đã bán ${it.quantity_sold.toLocaleString("vi-VN")}` : ""}
                            </span>
                            {isLowest && (
                              <span className="mono" style={{ fontSize: 12, fontWeight: 700, color: "var(--audit-real)" }}>
                                ★ RẺ NHẤT HIỆN TẠI
                              </span>
                            )}
                          </div>

                          <div style={{ fontWeight: 600, fontSize: 14, marginTop: 3, lineHeight: 1.35 }}>
                            {it.title}
                          </div>

                          {it.pack_quantity > 1 && it.unit_price_vnd && (
                            <div className="mono" style={{ fontSize: 12, color: "var(--audit-modest)", marginTop: 3 }}>
                              Quy cách: {it.pack_quantity} {it.unit_label} • ~{fmtVnd(it.unit_price_vnd)} / {it.unit_label.split(" ")[0]}
                            </div>
                          )}

                          {it.promo_badges.length > 0 && (
                            <div style={{ display: "flex", flexWrap: "wrap", gap: 5, marginTop: 6 }}>
                              {it.promo_badges.map((b) => (
                                <span key={b} className={badgeClass(b)}>
                                  {b}
                                </span>
                              ))}
                            </div>
                          )}

                          {it.matched_vouchers && it.matched_vouchers.length > 0 && (
                            <div style={{ display: "flex", flexWrap: "wrap", gap: 5, marginTop: 6 }}>
                              {it.matched_vouchers.map((mv, idx) => {
                                const vKey = `${key}:mv:${idx}:${mv.code}`;
                                const isNear = mv.missing_vnd > 0;
                                return (
                                  <button
                                    key={vKey}
                                    type="button"
                                    className={`matched-voucher-pill ${isNear ? "matched-voucher-near" : ""}`}
                                    title={mv.code ? `Bấm để copy mã ${mv.code}` : mv.label}
                                    onClick={() => handleCopyVoucher(vKey, mv.code)}
                                  >
                                    <Ticket size={12} aria-hidden="true" />
                                    <span>{mv.label}</span>
                                    {mv.code &&
                                      (copiedVoucherKey === vKey ? (
                                        <Check size={12} aria-hidden="true" />
                                      ) : (
                                        <Copy size={12} aria-hidden="true" />
                                      ))}
                                  </button>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      </div>

                      <div className="compare-row-right">
                        <div style={{ textAlign: "right" }}>
                          <div
                            className="mono"
                            style={{
                              fontSize: 16,
                              fontWeight: 700,
                              color: isLowest ? "var(--audit-real)" : "var(--ink-primary)",
                            }}
                          >
                            {fmtVnd(it.effective_price_vnd)}
                          </div>
                          {it.voucher_discount_vnd > 0 && it.effective_price_vnd < it.selling_price_vnd && (
                            <div className="mono" style={{ fontSize: 12, color: "var(--audit-real)" }}>
                              Đã áp mã -{fmtVnd(it.voucher_discount_vnd)} (từ {fmtVnd(it.selling_price_vnd)})
                            </div>
                          )}
                          {it.original_price_vnd > it.effective_price_vnd && (
                            <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                              <span style={{ textDecoration: "line-through" }}>
                                {fmtVnd(it.original_price_vnd)}
                              </span>
                              {it.discount_rate_pct > 0 ? ` (-${it.discount_rate_pct}%)` : ""}
                            </div>
                          )}
                        </div>

                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                          {isOpsMode && (
                            <button
                              type="button"
                              className={`btn btn-sm ${isSaved ? "" : "btn-primary"}`}
                              disabled={isSaved || isBusy}
                              onClick={() => handleSaveItems([it], key)}
                            >
                              {isBusy ? (
                                <Loader2 size={12} className="spin" aria-hidden="true" />
                              ) : isSaved ? (
                                <Check size={12} aria-hidden="true" />
                              ) : (
                                <Plus size={12} aria-hidden="true" />
                              )}
                              {isSaved ? "Đã theo dõi" : "Theo dõi"}
                            </button>
                          )}
                          {isOpsMode && onConvertLink && (
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => onConvertLink(it)}
                              title="Tạo link Affiliate & mẫu bài đăng cho sản phẩm này"
                            >
                              <Link2 size={12} aria-hidden="true" /> Bọc link
                            </button>
                          )}
                          <a
                            href={it.affiliate_url || it.url}
                            target="_blank"
                            rel="nofollow sponsored noreferrer"
                            className={`btn btn-sm ${!isOpsMode && isLowest ? "btn-primary" : ""}`}
                            style={{ textDecoration: "none" }}
                          >
                            Xem tại sàn <ExternalLink size={12} aria-hidden="true" />
                          </a>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <div style={{ padding: "10px 14px", borderTop: "1px dashed var(--border-hair)", fontSize: 12, color: "var(--ink-muted)" }}>
              Ghi chú minh bạch: Kết quả hiển thị giá niêm yết, giá bán, Freeship, chính hãng và mã giảm giá công khai khớp tự động. Mã ví hoặc ưu đãi riêng từng tài khoản được kiểm tra ở bước thanh toán trên sàn.
            </div>
          </section>
        </>
      )}
    </div>
  );
}
