import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bell,
  BellRing,
  CheckCircle2,
  ChevronDown,
  Clock,
  ExternalLink,
  GitCompare,
  ShieldCheck,
  X,
} from "lucide-react";
import type { SkuDeepDive, WatchlistItem } from "../types";
import { formatPlatformName, translateTrapCode } from "../utils/browser";
import {
  buildSimulatedOverlayForItem,
  computeListDiscountPct,
  computePaymentTips,
  formatPriceVnd,
  inferProductKind,
  plainVerdict,
} from "./previewData";
import { StepPriceChart } from "./StepPriceChart";

interface Props {
  item: WatchlistItem | null;
  detail: SkuDeepDive | null;
  loading: boolean;
  errorMsg: string;
  simMode: boolean;
  alertEnabled: boolean;
  onToggleAlert: (item: WatchlistItem) => void;
  onCompareLive: (query: string) => void;
  onClose: () => void;
}

export function PreviewDetailDrawer({
  item,
  detail,
  loading,
  errorMsg,
  simMode,
  alertEnabled,
  onToggleAlert,
  onCompareLive,
  onClose,
}: Props) {
  const [drawerImgFailed, setDrawerImgFailed] = useState(false);
  const [descExpanded, setDescExpanded] = useState(false);
  const [specsExpanded, setSpecsExpanded] = useState(false);
  const drawerThumb = (detail?.sku_info?.thumbnail_url || item?.thumbnail_url || "").trim();

  useEffect(() => {
    setDrawerImgFailed(false);
  }, [item?.sku_id, drawerThumb]);

  useEffect(() => {
    setDescExpanded(false);
    setSpecsExpanded(false);
  }, [item?.sku_id]);

  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [item, onClose]);

  if (!item) return null;

  const simPatch = simMode ? buildSimulatedOverlayForItem(item) : null;
  const realSeries = detail?.series ?? [];
  const activeSeries = simPatch ? simPatch.series : realSeries;
  const rawDays =
    detail?.analysis?.baseline?.clean_observed_days ??
    item.clean_observed_days ??
    Math.max(1, realSeries.length);
  const cleanDays = simPatch ? 90 : Math.max(1, Math.round(rawDays));
  const effPrice = detail?.analysis?.current_breakdown?.effective_public_price_vnd ?? item.effective_public_price_vnd;
  const origPrice = detail?.analysis?.current_breakdown?.original_price_vnd ?? item.original_price_vnd;
  const oldNormal = simPatch ? simPatch.oldNormal : (detail?.analysis?.baseline?.old_normal_price_vnd ?? item.old_normal_price_vnd);
  const min90 = simPatch ? simPatch.min90 : (detail?.analysis?.baseline?.min_90d_price_vnd ?? item.min_90d_price_vnd);

  const mergedForVerdict = {
    verdict: simPatch ? simPatch.verdict : (detail?.analysis?.verdict ?? item.verdict),
    delta_vs_old_vnd:
      effPrice !== null && oldNormal !== null ? effPrice - oldNormal : (detail?.analysis?.delta_vs_old_vnd ?? item.delta_vs_old_vnd),
    delta_vs_old_pct:
      effPrice !== null && oldNormal !== null && oldNormal > 0
        ? ((effPrice - oldNormal) / oldNormal) * 100
        : (detail?.analysis?.delta_vs_old_pct ?? item.delta_vs_old_pct),
    effective_public_price_vnd: effPrice,
    old_normal_price_vnd: oldNormal,
    min_90d_price_vnd: min90,
    original_price_vnd: origPrice,
  };

  const verdict = plainVerdict(mergedForVerdict, cleanDays);
  const listPct = verdict.showListDiscountPct ? computeListDiscountPct(mergedForVerdict) : null;
  const kind = inferProductKind(item.title, item.category);
  const buyUrl = item.affiliate_url || item.url;
  const storeLabel = formatPlatformName(item.platform);
  const quotes = simPatch && simPatch.peers.length > 0 ? simPatch.peers : (detail?.cross_shop_quotes ?? []);
  const sortedQuotes = [...quotes].sort((a, b) => a.effective_public_price_vnd - b.effective_public_price_vnd);
  const cheapestQuote =
    sortedQuotes.length > 0 && effPrice !== null && sortedQuotes[0].effective_public_price_vnd < effPrice
      ? sortedQuotes[0]
      : null;
  const paymentTips = computePaymentTips(effPrice);
  const traps = simPatch ? simPatch.traps : (detail?.analysis?.traps ?? []);
  const hasRealChart = activeSeries.length >= 2;
  const hasValidDrawerThumb = /^https?:\/\//i.test(drawerThumb) && !drawerImgFailed;
  const productDescription = (detail?.sku_info?.description || "").trim();
  const productSpecs = detail?.sku_info?.specs ?? [];
  const descLines = productDescription
    ? productDescription
        .split(/\n+/)
        .map((line) => line.trim())
        .filter(Boolean)
    : [];
  const hasLongDesc = productDescription.length > 260 || descLines.length > 4;
  const visibleSpecs = specsExpanded ? productSpecs : productSpecs.slice(0, 6);

  const verdictBannerStyle =
    verdict.tone === "good"
      ? { bg: "var(--dtp-good-bg)", color: "var(--dtp-good)", border: "var(--dtp-border)" }
      : verdict.tone === "bad"
        ? { bg: "var(--dtp-bad-bg)", color: "var(--dtp-bad)", border: "var(--dtp-border)" }
        : verdict.tone === "info"
          ? { bg: "var(--dtp-info-bg)", color: "var(--dtp-info)", border: "var(--dtp-border)" }
          : { bg: "var(--dtp-subtle)", color: "var(--dtp-ink)", border: "var(--dtp-border)" };

  return (
    <div className="dtp-drawer-backdrop" onClick={onClose}>
      <aside
        className="dtp-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="dtp-drawer-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="dtp-drawer-top">
          <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
            <span className="dtp-store-meta">
              {item.is_official_mall && <ShieldCheck size={15} color="#096b62" aria-hidden="true" />}
              {storeLabel}
              {item.is_official_mall ? " • Chính hãng" : ""}
            </span>
            <span style={{ color: "var(--dtp-border)" }}>/</span>
            <span style={{ fontSize: 12, fontWeight: 700, color: "var(--dtp-muted)" }}>{kind.groupLabel}</span>
          </div>
          <button type="button" className="dtp-btn-secondary" style={{ minHeight: 36, padding: "6px 12px" }} onClick={onClose}>
            <X size={15} aria-hidden="true" /> Đóng
          </button>
        </div>

        {/* Section 1: Title, Instant Verdict, Big Price & Single Dominant CTA */}
        <div className="dtp-drawer-section">
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            {hasValidDrawerThumb && (
              <span className="dtp-drawer-thumb">
                <img
                  src={drawerThumb}
                  alt={item.title}
                  loading="lazy"
                  referrerPolicy="no-referrer"
                  onError={() => setDrawerImgFailed(true)}
                />
              </span>
            )}
            <h1 id="dtp-drawer-title" className="dtp-drawer-h1" style={{ margin: 0, flex: 1, minWidth: 0 }}>
              {item.title}
            </h1>
          </div>

          <div
            style={{
              marginTop: 12,
              padding: "12px 14px",
              borderRadius: 14,
              background: verdictBannerStyle.bg,
              border: `3px solid ${verdictBannerStyle.border}`,
              boxShadow: "4px 4px 0 #17140d",
              display: "flex",
              alignItems: "flex-start",
              gap: 10,
            }}
          >
            {verdict.tone === "good" ? (
              <CheckCircle2 size={18} color="#096b62" style={{ marginTop: 2, flexShrink: 0 }} aria-hidden="true" />
            ) : verdict.tone === "bad" ? (
              <AlertTriangle size={18} color="#7a1210" style={{ marginTop: 2, flexShrink: 0 }} aria-hidden="true" />
            ) : (
              <Clock size={18} color="#4b3bc9" style={{ marginTop: 2, flexShrink: 0 }} aria-hidden="true" />
            )}
            <div>
              <div style={{ fontSize: 14, fontWeight: 700, color: verdictBannerStyle.color }}>{verdict.headline}</div>
              <div style={{ fontSize: 13, color: "var(--dtp-ink-2)", marginTop: 2 }}>{verdict.subline}</div>
            </div>
          </div>

          <div
            style={{
              marginTop: 16,
              display: "flex",
              flexWrap: "wrap",
              alignItems: "baseline",
              gap: 12,
            }}
          >
            <span
              className="dtp-drawer-price dtp-num"
              style={{ color: verdict.tone === "bad" ? "var(--dtp-bad)" : verdict.tone === "good" ? "var(--dtp-good)" : "var(--dtp-ink)" }}
            >
              {formatPriceVnd(effPrice)}
            </span>
            {origPrice !== null && effPrice !== null && origPrice > effPrice && (
              <span className="dtp-price-strike dtp-num" style={{ marginLeft: 0, fontSize: 15 }}>
                {formatPriceVnd(origPrice)}
              </span>
            )}
            {listPct !== null && (
              <span className="dtp-pct-tag dtp-num">-{listPct}% so với niêm yết</span>
            )}
          </div>

          {oldNormal !== null && (
            <div style={{ marginTop: 6, fontSize: 13, color: "var(--dtp-muted)" }} className="dtp-num">
              Giá bình thường 90 ngày: <strong style={{ color: "var(--dtp-ink)" }}>{formatPriceVnd(oldNormal)}</strong>
              {min90 !== null && (
                <span>
                  {" "}
                  • Thấp nhất 90 ngày: <strong style={{ color: "var(--dtp-good)" }}>{formatPriceVnd(min90)}</strong>
                </span>
              )}
            </div>
          )}

          <div style={{ marginTop: 16, display: "flex", flexWrap: "wrap", gap: 10 }}>
            {verdict.tone === "bad" ? (
              cheapestQuote ? (
                <a href={cheapestQuote.url} target="_blank" rel="noopener noreferrer" className="dtp-btn-cta">
                  Mua rẻ nhất tại {cheapestQuote.shop_name || formatPlatformName(cheapestQuote.platform)} (
                  {formatPriceVnd(cheapestQuote.effective_public_price_vnd)}) <ExternalLink size={15} aria-hidden="true" />
                </a>
              ) : (
                <button
                  type="button"
                  className="dtp-btn-cta"
                  onClick={() => onCompareLive(item.title.split("|")[0].trim())}
                >
                  <GitCompare size={15} aria-hidden="true" /> Tìm nơi bán rẻ hơn
                </button>
              )
            ) : (
              <a href={buyUrl} target="_blank" rel="noopener noreferrer" className="dtp-btn-cta">
                Đến {storeLabel} mua ngay <ExternalLink size={15} aria-hidden="true" />
              </a>
            )}
            <button
              type="button"
              className={`dtp-btn-secondary ${alertEnabled ? "active-alert" : ""}`}
              onClick={() => onToggleAlert(item)}
            >
              {alertEnabled ? <BellRing size={15} aria-hidden="true" /> : <Bell size={15} aria-hidden="true" />}
              {alertEnabled ? "Chờ giá giảm" : "Nhận báo khi giảm giá"}
            </button>
            {verdict.tone === "bad" ? (
              <a href={buyUrl} target="_blank" rel="noopener noreferrer" className="dtp-btn-secondary">
                Xem trang {storeLabel} <ExternalLink size={14} aria-hidden="true" />
              </a>
            ) : (
              <button
                type="button"
                className="dtp-btn-secondary"
                onClick={() => onCompareLive(item.title.split("|")[0].trim())}
              >
                <GitCompare size={15} aria-hidden="true" /> Tìm nơi bán khác
              </button>
            )}
          </div>
        </div>

        {/* Section 2: Step Price History OR Friendly Cold-Start Status */}
        <div className="dtp-drawer-section">
          <h2 className="dtp-section-h2">Lịch sử giá thực tế</h2>
          {loading && !detail ? (
            <div style={{ padding: "20px 0", color: "var(--dtp-muted)", fontSize: 13 }}>Đang tải dữ liệu giá chi tiết...</div>
          ) : errorMsg && !detail ? (
            <div style={{ color: "var(--dtp-bad)", fontSize: 13 }}>{errorMsg}</div>
          ) : hasRealChart ? (
            <>
              <StepPriceChart
                series={activeSeries}
                oldNormalVnd={oldNormal}
                min90Vnd={min90}
                tone={verdict.tone}
                isDemoOverlay={Boolean(simPatch)}
              />
              {!simPatch && cleanDays < 7 && (
                <div className="dtp-chart-progress-note dtp-num">
                  <span>
                    Đang tích lũy lịch sử ({cleanDays}/7 ngày tối thiểu) • Hiển thị {activeSeries.length} mốc giá thực đã ghi nhận
                  </span>
                </div>
              )}
            </>
          ) : (
            <div
              style={{
                padding: "14px 16px",
                borderRadius: 14,
                background: "var(--dtp-info-bg)",
                border: "3px solid var(--dtp-border)",
                boxShadow: "4px 4px 0 #17140d",
                display: "flex",
                flexDirection: "column",
                gap: 10,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                <span style={{ fontSize: 13.5, fontWeight: 700, color: "var(--dtp-info)" }}>
                  Mới theo dõi {cleanDays} / 7 ngày để dựng biểu đồ 90 ngày
                </span>
                <span className="dtp-num" style={{ fontSize: 12.5, fontWeight: 700, color: "var(--dtp-info)" }}>
                  {Math.min(100, Math.round((cleanDays / 7) * 100))}%
                </span>
              </div>
              <div style={{ height: 10, borderRadius: 999, background: "#ffffff", border: "2px solid #17140d", overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    width: `${Math.min(100, Math.max(14, Math.round((cleanDays / 7) * 100)))}%`,
                    background: "var(--dtp-violet)",
                    borderRadius: 999,
                  }}
                />
              </div>
              <div style={{ fontSize: 13, color: "var(--dtp-ink-2)" }}>
                Hệ thống ghi nhận giá tự động mỗi ngày. Khi đủ 7 ngày dữ liệu sẽ hiển thị biểu đồ bậc thang và phát hiện tăng giá trước sale.
              </div>
            </div>
          )}
        </div>

        {/* Section 3: Cross-Shop Comparison */}
        <div className="dtp-drawer-section">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8, marginBottom: 10 }}>
            <h2 className="dtp-section-h2" style={{ marginBottom: 0 }}>
              So sánh nơi bán khác
            </h2>
            {simPatch && <span style={{ fontSize: 12, color: "var(--dtp-muted)" }}>Dữ liệu đối chiếu minh họa</span>}
          </div>
          {sortedQuotes.length > 0 ? (
            <div className="dtp-row-list">
              {sortedQuotes.map((q, idx) => {
                const isBest = idx === 0;
                return (
                  <div key={`${q.platform}-${idx}`} className={`dtp-row-item dtp-stack-mobile ${isBest ? "winner" : ""}`}>
                    <div>
                      <div style={{ fontSize: 14, fontWeight: 700, color: "var(--dtp-ink)" }}>
                        {q.shop_name || formatPlatformName(q.platform)}
                        {isBest && (
                          <span style={{ marginLeft: 8, fontSize: 12, fontWeight: 700, color: "var(--dtp-good)" }}>
                            • Rẻ nhất
                          </span>
                        )}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--dtp-muted)" }}>
                        {formatPlatformName(q.platform)}
                        {q.is_official_mall ? " • Gian hàng chính hãng" : ""}
                      </div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                      <span
                        className="dtp-num"
                        style={{ fontSize: 15, fontWeight: 700, color: isBest ? "var(--dtp-good)" : "var(--dtp-ink)" }}
                      >
                        {formatPriceVnd(q.effective_public_price_vnd)}
                      </span>
                      <a
                        href={q.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="dtp-btn-secondary"
                        style={{ minHeight: 36, padding: "5px 10px", fontSize: 12 }}
                      >
                        Xem giá <ExternalLink size={12} aria-hidden="true" />
                      </a>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <span style={{ fontSize: 13, color: "var(--dtp-muted)" }}>
                Chưa có bảng ghép sẵn cho SKU này; bạn có thể quét giá trực tiếp trên Shopee, Lazada, Tiki, FPT Shop ngay lúc này.
              </span>
              <button
                type="button"
                className="dtp-btn-secondary"
                style={{ minHeight: 36, padding: "6px 12px", fontSize: 13 }}
                onClick={() => onCompareLive(item.title.split("|")[0].trim())}
              >
                Quét giá đa sàn ngay →
              </button>
            </div>
          )}
        </div>

        {/* Section 4: Product Description & Specs */}
        {(descLines.length > 0 || productSpecs.length > 0) && (
          <div className="dtp-drawer-section">
            <h2 className="dtp-section-h2">Mô tả &amp; thông số sản phẩm</h2>
            {descLines.length > 0 && (
              <div className="dtp-desc-box">
                <div className={`dtp-desc-text ${hasLongDesc && !descExpanded ? "dtp-desc-clamped" : ""}`}>
                  {descLines.join("\n")}
                </div>
                {hasLongDesc && (
                  <button
                    type="button"
                    className="dtp-inline-toggle"
                    onClick={() => setDescExpanded((prev) => !prev)}
                  >
                    {descExpanded ? "Thu gọn mô tả" : "Xem thêm mô tả"}
                  </button>
                )}
              </div>
            )}
            {productSpecs.length > 0 && (
              <>
                <div className="dtp-spec-list">
                  {visibleSpecs.map((spec) => (
                    <div key={spec.label} className="dtp-spec-row">
                      <span className="dtp-spec-label">{spec.label}</span>
                      <span className="dtp-spec-value">{spec.value}</span>
                    </div>
                  ))}
                </div>
                {productSpecs.length > 6 && (
                  <button
                    type="button"
                    className="dtp-inline-toggle"
                    style={{ marginTop: 10 }}
                    onClick={() => setSpecsExpanded((prev) => !prev)}
                  >
                    {specsExpanded ? "Thu gọn thông số" : `Xem đủ ${productSpecs.length} thông số`}
                  </button>
                )}
              </>
            )}
            <div className="dtp-desc-source">
              Nguồn: {storeLabel} •{" "}
              <a href={buyUrl} target="_blank" rel="noopener noreferrer">
                Xem mô tả gốc
              </a>
            </div>
          </div>
        )}

        {/* Section 5: Payment Options Breakdown */}
        {paymentTips.length > 0 && (
          <div className="dtp-drawer-section">
            <h2 className="dtp-section-h2">Ước tính theo cách thanh toán</h2>
            <div className="dtp-row-list">
              {paymentTips.map((tip) => (
                <div key={tip.label} className="dtp-row-item">
                  <div>
                    <div style={{ fontSize: 14, fontWeight: 600, color: "var(--dtp-ink)" }}>{tip.label}</div>
                    <div style={{ fontSize: 12, color: "var(--dtp-muted)" }}>{tip.detail}</div>
                  </div>
                  <div className="dtp-num" style={{ fontSize: 15, fontWeight: 700, color: "var(--dtp-ink)", whiteSpace: "nowrap" }}>
                    {formatPriceVnd(tip.netPriceVnd)}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Section 5: Progressive Disclosure Accordion */}
        <div className="dtp-drawer-section" style={{ borderBottom: "none" }}>
          <details className="dtp-details">
            <summary>
              <span>
                Xem chi tiết kiểm tra 5 bẫy giảm giá ảo
                {traps.length > 0 ? ` (${traps.length} cảnh báo)` : " (Không phát hiện bẫy)"}
              </span>
              <ChevronDown size={16} aria-hidden="true" />
            </summary>
            <div className="dtp-details-body">
              {traps.length > 0 ? (
                <ul style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 6 }}>
                  {traps.map((tr, i) => (
                    <li key={`${tr.code}-${i}`}>
                      <strong>{translateTrapCode(tr.code)}:</strong> {tr.message}
                    </li>
                  ))}
                </ul>
              ) : (
                <div>Không phát hiện tăng giá trước đợt sale, bẫy thu cũ bắt buộc, hay đổi quy cách đóng gói trên SKU này.</div>
              )}
              {detail?.analysis?.details_vi && detail.analysis.details_vi.length > 0 && (
                <ul style={{ margin: "10px 0 0", paddingLeft: 18, display: "flex", flexDirection: "column", gap: 4, color: "var(--dtp-muted)" }}>
                  {detail.analysis.details_vi.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              )}
            </div>
          </details>
        </div>

        {/* Sticky Bottom CTA on Mobile */}
        <div className="dtp-drawer-mobile-bar">
          <button
            type="button"
            aria-label="Nhận báo khi giảm giá"
            className={`dtp-btn-secondary ${alertEnabled ? "active-alert" : ""}`}
            style={{ padding: "0 14px" }}
            onClick={() => onToggleAlert(item)}
          >
            {alertEnabled ? <BellRing size={18} aria-hidden="true" /> : <Bell size={18} aria-hidden="true" />}
          </button>
          {verdict.tone === "bad" ? (
            cheapestQuote ? (
              <a href={cheapestQuote.url} target="_blank" rel="noopener noreferrer" className="dtp-btn-cta" style={{ flex: 1 }}>
                Rẻ nhất {cheapestQuote.shop_name || formatPlatformName(cheapestQuote.platform)} •{" "}
                {formatPriceVnd(cheapestQuote.effective_public_price_vnd)}
              </a>
            ) : (
              <button
                type="button"
                className="dtp-btn-cta"
                style={{ flex: 1 }}
                onClick={() => onCompareLive(item.title.split("|")[0].trim())}
              >
                Tìm nơi bán rẻ hơn
              </button>
            )
          ) : (
            <a href={buyUrl} target="_blank" rel="noopener noreferrer" className="dtp-btn-cta" style={{ flex: 1 }}>
              Đến {storeLabel} • {formatPriceVnd(effPrice)}
            </a>
          )}
        </div>
      </aside>
    </div>
  );
}
