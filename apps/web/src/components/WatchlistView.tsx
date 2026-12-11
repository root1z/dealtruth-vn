import { useEffect, useMemo, useState } from "react";
import { ArrowDownRight, ArrowUpRight, ExternalLink, Minus, RotateCcw, Search } from "lucide-react";
import { fmtVnd } from "../api";
import type { WatchlistItem } from "../types";
import { formatPlatformName, translateConfidence, translateTrapCode } from "../utils/browser";
import { PriceRangeRuler } from "./PriceRangeRuler";
import { VerdictStamp } from "./VerdictStamp";

interface Props {
  items: WatchlistItem[];
  selectedSkuId: number | null;
  onSelectSku: (skuId: number) => void;
  loading?: boolean;
  errorMsg?: string;
  onRetry?: () => void;
  isOpsMode?: boolean;
}

type SortKey = "default" | "discount" | "price_asc" | "price_desc";
const PAGE_BATCH = 24;

function isNoiseSkuLabel(skuName: string): boolean {
  const low = skuName.trim().toLowerCase();
  return !low || low === "tiêu chuẩn" || low === "mặc định" || low === "default";
}

export function WatchlistView({
  items,
  selectedSkuId,
  onSelectSku,
  loading = false,
  errorMsg = "",
  onRetry,
  isOpsMode = false,
}: Props) {
  const [query, setQuery] = useState("");
  const [platformFilter, setPlatformFilter] = useState("ALL");
  const [verdictFilter, setVerdictFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [sortBy, setSortBy] = useState<SortKey>("default");
  const [visibleCount, setVisibleCount] = useState(PAGE_BATCH);

  const platformCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    items.forEach((it) => {
      counts[it.platform] = (counts[it.platform] || 0) + 1;
    });
    return counts;
  }, [items]);

  const filtered = useMemo(() => {
    const base = items.filter((item) => {
      const q = query.trim().toLowerCase();
      const matchText =
        !q ||
        item.title.toLowerCase().includes(q) ||
        item.shop_name.toLowerCase().includes(q) ||
        item.platform.toLowerCase().includes(q) ||
        formatPlatformName(item.platform).toLowerCase().includes(q);
      const matchPlat = platformFilter === "ALL" || item.platform === platformFilter;
      const matchVerdict = verdictFilter === "ALL" || item.verdict === verdictFilter;
      const matchCat = categoryFilter === "ALL" || item.category === categoryFilter;
      return matchText && matchPlat && matchVerdict && matchCat;
    });

    if (sortBy === "default") return base;
    const sorted = [...base];
    sorted.sort((a, b) => {
      if (sortBy === "discount") {
        const da = a.delta_vs_old_pct ?? 999;
        const db = b.delta_vs_old_pct ?? 999;
        return da - db;
      }
      if (sortBy === "price_asc") {
        return (a.effective_public_price_vnd ?? Number.MAX_SAFE_INTEGER) - (b.effective_public_price_vnd ?? Number.MAX_SAFE_INTEGER);
      }
      return (b.effective_public_price_vnd ?? 0) - (a.effective_public_price_vnd ?? 0);
    });
    return sorted;
  }, [items, query, platformFilter, verdictFilter, categoryFilter, sortBy]);

  useEffect(() => {
    setVisibleCount(PAGE_BATCH);
  }, [query, platformFilter, verdictFilter, categoryFilter, sortBy]);

  const hasActiveFilter =
    query.trim() !== "" ||
    platformFilter !== "ALL" ||
    verdictFilter !== "ALL" ||
    categoryFilter !== "ALL" ||
    sortBy !== "default";

  function resetFilters() {
    setQuery("");
    setPlatformFilter("ALL");
    setVerdictFilter("ALL");
    setCategoryFilter("ALL");
    setSortBy("default");
  }

  const visibleItems = filtered.slice(0, visibleCount);
  const remaining = Math.max(0, filtered.length - visibleItems.length);

  return (
    <section className="sheet ledger-pane" aria-label="Sổ danh sách sản phẩm theo dõi">
      <div className="ledger-controls">
        <div style={{ position: "relative" }}>
          <Search
            size={15}
            aria-hidden="true"
            style={{ position: "absolute", left: 10, top: 11, color: "var(--ink-muted)" }}
          />
          <input
            className="input"
            aria-label="Tìm tên sản phẩm, cửa hàng hoặc sàn"
            style={{ paddingLeft: 32 }}
            placeholder="Tìm tên sản phẩm, shop, sàn..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 8 }}>
          <select
            aria-label="Lọc theo sàn"
            value={platformFilter}
            onChange={(e) => setPlatformFilter(e.target.value)}
          >
            <option value="ALL">Tất cả sàn ({items.length})</option>
            <option value="cellphones">CellphoneS ({platformCounts.cellphones || 0})</option>
            <option value="tiki">Tiki ({platformCounts.tiki || 0})</option>
            <option value="fptshop">FPT Shop ({platformCounts.fptshop || 0})</option>
            <option value="tgdd">TGDĐ ({platformCounts.tgdd || 0})</option>
            <option value="lazada">Lazada ({platformCounts.lazada || 0})</option>
            <option value="shopee">Shopee ({platformCounts.shopee || 0})</option>
            <option value="tiktok_shop">TikTok Shop ({platformCounts.tiktok_shop || 0})</option>
          </select>
          <select
            aria-label="Lọc theo kết luận kiểm toán"
            value={verdictFilter}
            onChange={(e) => setVerdictFilter(e.target.value)}
          >
            <option value="ALL">Tất cả kết luận</option>
            <option value="GENUINE_DEEP_DEAL">Sale thật sâu</option>
            <option value="GENUINE_MODEST_DEAL">Sale thật nhẹ</option>
            <option value="FAKE_DISCOUNT_PUMP_AND_DROP">Bơm giá ảo</option>
            <option value="NO_REAL_DISCOUNT">Bình ổn / Không giảm</option>
            <option value="OVERPRICED_VS_HISTORY">Đắt hơn thường ngày</option>
            <option value="INSUFFICIENT_HISTORY">Đang tích lũy</option>
          </select>
          <select
            aria-label="Lọc theo ngành hàng"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="ALL">Tất cả ngành hàng</option>
            <option value="tech_appliance">Tech &amp; Gia dụng</option>
            <option value="cosmetics_fmcg">Mỹ phẩm &amp; FMCG</option>
          </select>
          <select
            aria-label="Sắp xếp danh sách"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortKey)}
          >
            <option value="default">Mới cập nhật</option>
            <option value="discount">Giảm thật sâu nhất</option>
            <option value="price_asc">Giá thấp đến cao</option>
            <option value="price_desc">Giá cao đến thấp</option>
          </select>
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, fontSize: 12.5, color: "var(--ink-muted)" }}>
          <span>
            Đang hiện <strong className="mono" style={{ color: "var(--ink-primary)" }}>{visibleItems.length}</strong> /{" "}
            <span className="mono">{filtered.length}</span> sản phẩm
          </span>
          {hasActiveFilter && (
            <button type="button" className="btn btn-sm" onClick={resetFilters}>
              <RotateCcw size={13} aria-hidden="true" /> Đặt lại bộ lọc
            </button>
          )}
        </div>
      </div>

      {loading && items.length === 0 ? (
        <div style={{ textAlign: "center", padding: "36px 18px", color: "var(--ink-muted)", fontSize: 13 }}>
          Đang tải danh sách sản phẩm kiểm toán...
        </div>
      ) : errorMsg && items.length === 0 ? (
        <div style={{ textAlign: "center", padding: "32px 18px", color: "var(--audit-fake)", fontSize: 13 }}>
          <div style={{ marginBottom: 10 }}>{errorMsg}</div>
          {onRetry && (
            <button type="button" className="btn btn-sm" onClick={onRetry}>
              Thử lại
            </button>
          )}
        </div>
      ) : filtered.length === 0 ? (
        <div style={{ textAlign: "center", padding: "32px 18px", color: "var(--ink-muted)", fontSize: 13 }}>
          <div style={{ marginBottom: 10 }}>
            {items.length === 0
              ? isOpsMode
                ? 'Chưa có sản phẩm trong Watchlist. Hãy bấm "Khám phá & Lấy giá" hoặc "Theo dõi mới".'
                : "Chưa có sản phẩm nào đang theo dõi."
              : "Không tìm thấy sản phẩm phù hợp với bộ lọc hiện tại."}
          </div>
          {hasActiveFilter && (
            <button type="button" className="btn btn-sm" onClick={resetFilters}>
              Đặt lại bộ lọc
            </button>
          )}
        </div>
      ) : (
        <>
          <ul
            className="ledger-list"
            aria-label="Danh sách SKU theo dõi"
            style={{ listStyle: "none", margin: 0, padding: 0 }}
          >
            {visibleItems.map((item) => {
              const isSelected = item.sku_id === selectedSkuId;
              const deltaPct = item.delta_vs_old_pct;
              const isCheap = deltaPct !== null && deltaPct < 0;
              const isZero = deltaPct !== null && deltaPct === 0;
              const deltaColor = isCheap
                ? "var(--audit-real)"
                : deltaPct !== null && deltaPct > 3
                  ? "var(--audit-fake)"
                  : "var(--ink-muted)";
              const platName = formatPlatformName(item.platform);
              const cleanShop = item.shop_name?.trim() ?? "";
              const showShop =
                cleanShop !== "" &&
                cleanShop.toLowerCase() !== platName.toLowerCase() &&
                cleanShop.toLowerCase() !== item.platform.toLowerCase();

              return (
                <li key={item.sku_id} className={`ledger-row ${isSelected ? "selected" : ""}`}>
                  <div className="ledger-row-top">
                    <span className="ledger-meta">
                      {platName}
                      {showShop ? ` • ${cleanShop}` : ""}
                      {item.is_official_mall ? " (Chính hãng)" : ""}
                    </span>
                    <VerdictStamp verdict={item.verdict} size="sm" deltaPct={item.delta_vs_old_pct} />
                  </div>

                  <button
                    type="button"
                    aria-current={isSelected ? "true" : undefined}
                    onClick={() => onSelectSku(item.sku_id)}
                    style={{
                      border: "none",
                      background: "transparent",
                      padding: 0,
                      margin: 0,
                      textAlign: "left",
                      color: "inherit",
                      cursor: "pointer",
                      display: "flex",
                      flexDirection: "column",
                      gap: 6,
                      width: "100%",
                    }}
                  >
                    <div className="ledger-title">{item.title}</div>
                    {!isNoiseSkuLabel(item.sku_name) && (
                      <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>Phiên bản: {item.sku_name}</div>
                    )}

                    <div className="ledger-prices">
                      <div>
                        <span className="ledger-eff" style={{ color: isCheap ? "var(--audit-real)" : "var(--ink-primary)" }}>
                          {fmtVnd(item.effective_public_price_vnd)}
                        </span>
                        {item.selling_price_vnd !== null &&
                          item.effective_public_price_vnd !== null &&
                          item.selling_price_vnd !== item.effective_public_price_vnd && (
                            <span style={{ fontSize: 12, color: "var(--ink-muted)", marginLeft: 7 }}>
                              (Bán {fmtVnd(item.selling_price_vnd)})
                            </span>
                          )}
                      </div>
                      {item.delta_vs_old_vnd !== null && deltaPct !== null ? (
                        <span className="ledger-delta" style={{ color: deltaColor }}>
                          {isCheap ? (
                            <ArrowDownRight size={13} aria-hidden="true" />
                          ) : isZero ? (
                            <Minus size={13} aria-hidden="true" />
                          ) : (
                            <ArrowUpRight size={13} aria-hidden="true" />
                          )}
                          {item.delta_vs_old_vnd > 0 ? "+" : ""}
                          {fmtVnd(item.delta_vs_old_vnd)} ({deltaPct > 0 ? "+" : ""}
                          {deltaPct.toFixed(1)}%)
                        </span>
                      ) : item.original_price_vnd !== null &&
                        item.effective_public_price_vnd !== null &&
                        item.original_price_vnd > item.effective_public_price_vnd ? (
                        <span className="ledger-delta" style={{ color: "var(--ink-muted)" }}>
                          Giảm từ niêm yết -{Math.round(((item.original_price_vnd - item.effective_public_price_vnd) / item.original_price_vnd) * 100)}%
                        </span>
                      ) : (
                        <span className="ledger-delta" style={{ color: "var(--ink-muted)" }}>
                          Đang tích lũy 7 ngày
                        </span>
                      )}
                    </div>

                    <PriceRangeRuler
                      effective={item.effective_public_price_vnd}
                      oldNormal={item.old_normal_price_vnd}
                      min90={item.min_90d_price_vnd}
                      originalOrPeak={item.original_price_vnd}
                      verdict={item.verdict}
                    />
                  </button>

                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, paddingTop: 2 }}>
                    <div>
                      {item.traps.length > 0 ? (
                        item.traps.map((t) => (
                          <span key={t} className="trap-pill">
                            {translateTrapCode(t)}
                          </span>
                        ))
                      ) : (
                        <span className="ledger-meta">
                          {isOpsMode
                            ? `${item.poll_mode === "worker_24x7" ? "Worker 24/7" : "Chrome Ext"} • ${item.confidence}`
                            : translateConfidence(item.confidence)}
                        </span>
                      )}
                    </div>
                    <a
                      href={item.affiliate_url || item.url}
                      target="_blank"
                      rel="nofollow sponsored noreferrer"
                      style={{
                        fontSize: 12,
                        color: "var(--audit-modest)",
                        textDecoration: "none",
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 4,
                        fontWeight: 600,
                        flexShrink: 0,
                      }}
                    >
                      Xem tại sàn <ExternalLink size={12} aria-hidden="true" />
                    </a>
                  </div>
                </li>
              );
            })}
          </ul>
          {remaining > 0 && (
            <div style={{ padding: 12, textAlign: "center", borderTop: "1px solid var(--border-hair)" }}>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setVisibleCount((prev) => prev + PAGE_BATCH)}
              >
                Xem thêm {Math.min(remaining, PAGE_BATCH)} / {remaining} sản phẩm
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
