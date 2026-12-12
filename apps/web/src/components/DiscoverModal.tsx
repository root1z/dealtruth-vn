import { useEffect, useState, type FormEvent } from "react";
import { Check, Database, Globe, Link2, Loader2, Search, X } from "lucide-react";
import { api, fmtVnd } from "../api";
import type { DiscoveredProduct } from "../types";

export type DiscoverTab = "search" | "url";

interface Props {
  initialTab: DiscoverTab;
  token: string;
  onTokenChange?: (nextToken: string) => void;
  onAuthError?: () => void;
  onClose: () => void;
  onAdded: (skuId: number, statusMessage: string) => void;
  onSeedLiveComplete: (statusMessage: string) => void;
}

const PRESET_CHIPS: Array<{ label: string; query: string; category: "tech_appliance" | "cosmetics_fmcg" }> = [
  { label: "AirPods", query: "Apple AirPods", category: "tech_appliance" },
  { label: "Anker", query: "pin sac du phong anker", category: "tech_appliance" },
  { label: "Sony", query: "tai nghe sony wh-1000xm5", category: "tech_appliance" },
  { label: "Philips", query: "noi chien khong dau philips", category: "tech_appliance" },
  { label: "Xiaomi", query: "may loc khong khi xiaomi", category: "tech_appliance" },
  { label: "La Roche-Posay", query: "kem chong nang la roche posay", category: "cosmetics_fmcg" },
  { label: "Anessa", query: "kem chong nang anessa", category: "cosmetics_fmcg" },
  { label: "CeraVe", query: "sua rua mat cerave", category: "cosmetics_fmcg" },
];

function detectUrlPlatform(rawUrl: string): { label: string; mode: "worker" | "ext" | "unknown" } | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  try {
    const candidate = /^[a-z][a-z0-9+.-]*:/i.test(trimmed) ? trimmed : `https://${trimmed}`;
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return { label: "URL phải bắt đầu bằng http:// hoặc https://", mode: "unknown" };
    }
    const host = parsed.hostname.toLowerCase();
    if (!host.includes(".")) {
      return { label: "URL chưa đúng định dạng", mode: "unknown" };
    }
    const matchDomain = (d: string) => host === d || host.endsWith(`.${d}`);
    if (matchDomain("ti.ki")) return { label: "Tiki (link rút gọn) • Tự giải mã & cào giá thật ngay (Worker 24/7)", mode: "worker" };
    if (matchDomain("tiki.vn")) return { label: "Tiki • Tự cào giá thật ngay (Worker 24/7)", mode: "worker" };
    if (matchDomain("thegioididong.com")) return { label: "Thế Giới Di Động • Tự cào giá thật ngay (Worker 24/7)", mode: "worker" };
    if (matchDomain("cellphones.com.vn")) return { label: "CellphoneS • Tự cào giá thật ngay (Worker 24/7)", mode: "worker" };
    if (matchDomain("fptshop.com.vn")) return { label: "FPT Shop • Tự cào giá thật ngay (Worker 24/7)", mode: "worker" };
    if (
      matchDomain("vn.shp.ee") ||
      matchDomain("shp.ee") ||
      matchDomain("shope.ee") ||
      matchDomain("s.shopee.vn")
    ) {
      return { label: "Shopee (link rút gọn) • Tự giải mã link gốc, lưu Watchlist & khớp mã giảm", mode: "ext" };
    }
    if (matchDomain("shopee.vn")) return { label: "Shopee • Lưu Watchlist, cần Chrome Extension quét giá", mode: "ext" };
    if (matchDomain("s.lazada.vn") || matchDomain("c.lazada.vn")) {
      return { label: "Lazada (link rút gọn) • Tự giải mã link gốc, lưu Watchlist & khớp mã giảm", mode: "ext" };
    }
    if (matchDomain("lazada.vn")) return { label: "Lazada • Lưu Watchlist, cần Chrome Extension quét giá", mode: "ext" };
    if (matchDomain("vt.tiktok.com") || matchDomain("vm.tiktok.com")) {
      return { label: "TikTok Shop (link rút gọn) • Tự giải mã link gốc, lưu Watchlist & khớp mã giảm", mode: "ext" };
    }
    if (matchDomain("tiktok.com")) return { label: "TikTok Shop • Lưu Watchlist, cần Chrome Extension quét giá", mode: "ext" };
    if (matchDomain("shorten.asia")) {
      return { label: "Link rút gọn Affiliate • Tự giải mã link gốc & khớp sàn", mode: "ext" };
    }
    return { label: "Tên miền chưa hỗ trợ (hỗ trợ Tiki, TGDĐ, CellphoneS, FPT Shop, Shopee, Lazada, TikTok)", mode: "unknown" };
  } catch {
    return { label: "URL chưa đúng định dạng", mode: "unknown" };
  }
}

function isAuthErrorMessage(msg: string): boolean {
  const low = msg.toLowerCase();
  return low.includes("401") || low.includes("bearer") || low.includes("token");
}

export function DiscoverModal({
  initialTab,
  token,
  onAuthError,
  onClose,
  onAdded,
  onSeedLiveComplete,
}: Props) {
  const [tab, setTab] = useState<DiscoverTab>(initialTab);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<"tech_appliance" | "cosmetics_fmcg">("tech_appliance");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<DiscoveredProduct[]>([]);
  const [trackedIds, setTrackedIds] = useState<Record<string, boolean>>({});
  const [addingId, setAddingId] = useState<string | null>(null);
  const [seedingLive, setSeedingLive] = useState(false);

  const [urlInput, setUrlInput] = useState("");
  const [urlCategory, setUrlCategory] = useState<"tech_appliance" | "cosmetics_fmcg">("tech_appliance");
  const [targetPrice, setTargetPrice] = useState("");
  const [submittingUrl, setSubmittingUrl] = useState(false);

  const [errorMsg, setErrorMsg] = useState("");
  const [infoMsg, setInfoMsg] = useState("");

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  async function runSearch(searchTerm: string, searchCat: "tech_appliance" | "cosmetics_fmcg") {
    const trimmed = searchTerm.trim();
    if (trimmed.length < 2) {
      setErrorMsg("Từ khóa tìm kiếm cần ít nhất 2 ký tự.");
      return;
    }
    setErrorMsg("");
    setInfoMsg("");
    setSearching(true);
    try {
      const items = await api.discoverSearch(trimmed, searchCat, 12);
      setResults(items);
      if (items.length === 0) {
        setInfoMsg("Không tìm thấy sản phẩm phù hợp trên Tiki.");
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSearching(false);
    }
  }

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    runSearch(query, category);
  }

  function handleApiError(err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    setErrorMsg(msg);
    if (isAuthErrorMessage(msg)) {
      onAuthError?.();
    }
  }

  async function handleTrackDiscovered(item: DiscoveredProduct) {
    setErrorMsg("");
    setInfoMsg("");
    setAddingId(item.platform_item_id);
    try {
      const res = await api.addFromUrl(token, {
        url: item.url,
        category: item.category,
        title: item.title,
        fetch_now: true,
      });
      setTrackedIds((prev) => ({ ...prev, [item.platform_item_id]: true }));
      onAdded(res.item.sku_id, res.fetch_message || `Đã theo dõi "${res.item.title}".`);
    } catch (err) {
      handleApiError(err);
    } finally {
      setAddingId(null);
    }
  }

  async function handleSeedLive() {
    if (!window.confirm("Xác nhận nạp lại ~25 SKU thật từ các sàn và dọn dữ liệu demo (nếu có)?")) {
      return;
    }
    setErrorMsg("");
    setInfoMsg("Đang cào dữ liệu thật từ Tiki, TGDĐ, CellphoneS và FPT Shop (~5–10 giây)...");
    setSeedingLive(true);
    try {
      const res = await api.seedLiveCatalog(token, true);
      onSeedLiveComplete(
        `Đã nạp ${res.skus_saved} SKU thật từ sàn (gỡ ${res.demo_removed} mẫu demo).`
      );
      onClose();
    } catch (err) {
      setInfoMsg("");
      handleApiError(err);
    } finally {
      setSeedingLive(false);
    }
  }

  async function handleAddByUrl(e: FormEvent) {
    e.preventDefault();
    if (!urlInput.trim()) return;
    setErrorMsg("");
    setInfoMsg("");
    setSubmittingUrl(true);
    try {
      const parsedTarget = targetPrice.trim() ? Number(targetPrice.replace(/[^\d]/g, "")) : undefined;
      const res = await api.addFromUrl(token, {
        url: urlInput.trim(),
        category: urlCategory,
        target_price_vnd: parsedTarget && parsedTarget > 0 ? parsedTarget : undefined,
        fetch_now: true,
      });
      onAdded(res.item.sku_id, res.fetch_message || `Đã thêm "${res.item.title}".`);
      onClose();
    } catch (err) {
      handleApiError(err);
    } finally {
      setSubmittingUrl(false);
    }
  }

  const detected = detectUrlPlatform(urlInput);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal modal-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="discover-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <h3 id="discover-modal-title" className="serif" style={{ margin: 0, fontSize: 20 }}>
              Tìm &amp; Lấy Giá Thực Tế Từ Sàn
            </h3>
            <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--ink-muted)" }}>
              Cào giá trực tiếp qua API Tiki hoặc HTML/JSON-LD từ TGDĐ, CellphoneS, FPT Shop
            </p>
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Đóng hộp thoại">
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="discover-tabs" role="tablist" aria-label="Phương thức lấy sản phẩm">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "search"}
            className={`discover-tab ${tab === "search" ? "active" : ""}`}
            onClick={() => {
              setTab("search");
              setErrorMsg("");
            }}
          >
            <Globe size={14} aria-hidden="true" /> Tìm sản phẩm thật (Tiki Live)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "url"}
            className={`discover-tab ${tab === "url" ? "active" : ""}`}
            onClick={() => {
              setTab("url");
              setErrorMsg("");
            }}
          >
            <Link2 size={14} aria-hidden="true" /> Dán link sản phẩm
          </button>
        </div>

        {tab === "search" ? (
          <div>
            <form onSubmit={handleSearchSubmit} className="discover-search-bar">
              <div style={{ position: "relative", flex: "1 1 240px" }}>
                <Search
                  size={15}
                  aria-hidden="true"
                  style={{ position: "absolute", left: 10, top: 11, color: "var(--ink-muted)" }}
                />
                <input
                  className="input"
                  aria-label="Từ khóa tìm sản phẩm trên Tiki"
                  style={{ paddingLeft: 32 }}
                  placeholder="Gõ từ khóa (VD: tai nghe sony, kem chong nang, anker...)"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
              <select
                aria-label="Ngành hàng gán khi thêm"
                value={category}
                onChange={(e) => setCategory(e.target.value as "tech_appliance" | "cosmetics_fmcg")}
                style={{ width: "auto", minWidth: 165 }}
              >
                <option value="tech_appliance">Tech &amp; Gia dụng</option>
                <option value="cosmetics_fmcg">Mỹ phẩm &amp; FMCG</option>
              </select>
              <button type="submit" className="btn btn-primary" disabled={searching}>
                {searching ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Search size={14} aria-hidden="true" />}
                Tìm trên sàn
              </button>
            </form>

            <div className="discover-chips" aria-label="Gợi ý tìm kiếm nhanh">
              {PRESET_CHIPS.map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  className="discover-chip"
                  onClick={() => {
                    setQuery(chip.query);
                    setCategory(chip.category);
                    runSearch(chip.query, chip.category);
                  }}
                >
                  {chip.label}
                </button>
              ))}
            </div>

            <div className="discover-list">
              {searching ? (
                <div style={{ padding: 28, textAlign: "center", color: "var(--ink-muted)", fontSize: 13 }}>
                  Đang truy vấn catalog trực tiếp từ Tiki...
                </div>
              ) : results.length === 0 ? (
                <div style={{ padding: 24, textAlign: "center", color: "var(--ink-muted)", fontSize: 13 }}>
                  Nhập từ khóa hoặc chọn thẻ gợi ý phía trên để tìm sản phẩm theo dõi.
                </div>
              ) : (
                results.map((item) => {
                  const isTracked = item.already_tracked || Boolean(trackedIds[item.platform_item_id]);
                  const isBusy = addingId === item.platform_item_id;
                  return (
                    <div key={item.platform_item_id} className="discover-row">
                      <div style={{ flex: "1 1 280px", minWidth: 0 }}>
                        <div className="ledger-meta">
                          {item.shop_name}
                          {item.is_official_mall ? " (Chính hãng)" : ""}
                          {item.rating_average > 0 ? ` • ★ ${item.rating_average.toFixed(1)}` : ""}
                          {item.quantity_sold > 0 ? ` • Đã bán ${item.quantity_sold.toLocaleString("vi-VN")}` : ""}
                        </div>
                        <div style={{ fontWeight: 600, fontSize: 13.5, marginTop: 2, lineHeight: 1.35 }}>
                          {item.title}
                        </div>
                        <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginTop: 4, flexWrap: "wrap" }}>
                          <span className="mono" style={{ fontWeight: 700, fontSize: 14, color: "var(--audit-real)" }}>
                            {fmtVnd(item.selling_price_vnd)}
                          </span>
                          {item.original_price_vnd > item.selling_price_vnd && (
                            <span className="mono" style={{ fontSize: 12, color: "var(--ink-muted)", textDecoration: "line-through" }}>
                              {fmtVnd(item.original_price_vnd)}
                            </span>
                          )}
                          {item.discount_rate_pct > 0 && (
                            <span className="mono" style={{ fontSize: 12, color: "var(--audit-modest)" }}>
                              -{item.discount_rate_pct}%
                            </span>
                          )}
                        </div>
                      </div>
                      <button
                        type="button"
                        className={`btn btn-sm ${isTracked ? "" : "btn-primary"}`}
                        disabled={isTracked || isBusy}
                        onClick={() => handleTrackDiscovered(item)}
                        style={{ flexShrink: 0 }}
                      >
                        {isBusy ? (
                          <Loader2 size={13} className="spin" aria-hidden="true" />
                        ) : isTracked ? (
                          <Check size={13} aria-hidden="true" />
                        ) : null}
                        {isTracked ? "Đã theo dõi" : "Theo dõi & Cào"}
                      </button>
                    </div>
                  );
                })
              )}
            </div>

            <div className="discover-footer-seed">
              <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                Hoặc làm mới nhanh toàn bộ sổ với danh mục ~25 SKU thật đang bán trên Tiki, TGDĐ, CellphoneS, FPT Shop:
              </div>
              <button type="button" className="btn btn-sm" disabled={seedingLive} onClick={handleSeedLive}>
                {seedingLive ? <Loader2 size={13} className="spin" aria-hidden="true" /> : <Database size={13} aria-hidden="true" />}
                {seedingLive ? "Đang cào 25+ SKU..." : "Nạp bộ ~25 SKU thật đa sàn"}
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleAddByUrl} style={{ display: "grid", gap: 12, marginTop: 12 }}>
            <label style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
              Dán URL trang sản phẩm (hệ thống tự nhận diện sàn và tách ID)
              <input
                className="input"
                aria-label="URL trang sản phẩm cần theo dõi"
                style={{ marginTop: 4 }}
                placeholder="https://tiki.vn/...-p276117054.html hoặc https://cellphones.com.vn/..."
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                required
              />
            </label>

            {detected && (
              <div
                className="mono"
                style={{
                  fontSize: 12,
                  padding: "7px 10px",
                  borderRadius: 2,
                  background: "var(--bg-inset)",
                  border: "1px solid var(--border-hair)",
                  color:
                    detected.mode === "worker"
                      ? "var(--audit-real)"
                      : detected.mode === "ext"
                        ? "var(--audit-amber)"
                        : "var(--audit-fake)",
                }}
              >
                {detected.label}
              </div>
            )}

            <div className="filter-pair">
              <label style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                Ngành hàng
                <select
                  aria-label="Ngành hàng của URL"
                  value={urlCategory}
                  onChange={(e) => setUrlCategory(e.target.value as "tech_appliance" | "cosmetics_fmcg")}
                  style={{ marginTop: 4 }}
                >
                  <option value="tech_appliance">Tech &amp; Gia dụng</option>
                  <option value="cosmetics_fmcg">Mỹ phẩm &amp; FMCG</option>
                </select>
              </label>
              <label style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                Mục tiêu giá báo (₫, tùy chọn)
                <input
                  className="input"
                  aria-label="Mục tiêu giá cảnh báo"
                  style={{ marginTop: 4 }}
                  placeholder="VD: 3500000"
                  value={targetPrice}
                  onChange={(e) => setTargetPrice(e.target.value)}
                />
              </label>
            </div>

            <div style={{ display: "flex", gap: 10 }}>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={submittingUrl || detected?.mode === "unknown"}
              >
                {submittingUrl ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
                {submittingUrl ? "Đang cào giá..." : "Thêm & Cào giá ngay"}
              </button>
              <button type="button" className="btn" onClick={onClose}>
                Đóng
              </button>
            </div>
          </form>
        )}

        {infoMsg && (
          <div style={{ marginTop: 10, fontSize: 12.5, color: "var(--audit-modest)" }}>{infoMsg}</div>
        )}
        {errorMsg && (
          <div style={{ marginTop: 10, fontSize: 12.5, color: "var(--audit-fake)" }}>
            {errorMsg}
          </div>
        )}
      </div>
    </div>
  );
}
