import { lazy, Suspense, useEffect, useState } from "react";
import { AlertTriangle, ArrowLeft, CheckCircle2, ExternalLink, Info, RefreshCw, Share2, Trash2, Upload } from "lucide-react";
import { api, fmtVnd } from "../api";
import type { SkuDeepDive } from "../types";
import { formatPlatformName, translateConfidence, translateTrapCode } from "../utils/browser";
import { AuditReceipt } from "./AuditReceipt";
import { VerdictStamp } from "./VerdictStamp";

const LazyPriceChart = lazy(() => import("./PriceChart"));

interface Props {
  detail: SkuDeepDive | null;
  token: string;
  onRefresh: (skuToLoad?: number | null) => void;
  onBackMobile?: () => void;
  onAuthError?: () => void;
  isOpsMode?: boolean;
  loading?: boolean;
  errorMsg?: string;
  onRetry?: () => void;
}

function isAuthErr(msg: string): boolean {
  const low = msg.toLowerCase();
  return low.includes("bearer") || low.includes("401") || low.includes("token");
}

export function DeepDiveView({
  detail,
  token,
  onRefresh,
  onBackMobile,
  onAuthError,
  isOpsMode = false,
  loading = false,
  errorMsg = "",
  onRetry,
}: Props) {
  const [showBackfill, setShowBackfill] = useState(false);
  const [csvText, setCsvText] = useState(
    "date,price,original_price_vnd\n2026-10-15T00:00:00Z,500000,650000\n2026-11-18T00:00:00Z,500000,650000"
  );
  const [bfMsg, setBfMsg] = useState("");
  const [polling, setPolling] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [actionMsg, setActionMsg] = useState("");

  useEffect(() => {
    setShowBackfill(false);
    setBfMsg("");
    setActionMsg("");
  }, [detail?.sku_info.sku_id]);

  if (!detail && loading) {
    return (
      <section className="sheet sheet-pad dossier-pane" style={{ color: "var(--ink-muted)", textAlign: "center", padding: "48px 24px" }}>
        Đang tải hồ sơ kiểm toán 3 lớp giá...
      </section>
    );
  }

  if (!detail && errorMsg) {
    return (
      <section className="sheet sheet-pad dossier-pane" style={{ textAlign: "center", padding: "40px 24px" }}>
        {onBackMobile && (
          <div style={{ textAlign: "left", marginBottom: 14 }}>
            <button type="button" className="btn btn-sm mobile-back-btn" onClick={onBackMobile}>
              <ArrowLeft size={14} aria-hidden="true" /> Quay lại danh sách
            </button>
          </div>
        )}
        <div style={{ color: "var(--audit-fake)", marginBottom: 12 }}>{errorMsg}</div>
        {onRetry && (
          <button type="button" className="btn btn-sm" onClick={onRetry}>
            Thử lại
          </button>
        )}
      </section>
    );
  }

  if (!detail) {
    return (
      <section className="sheet sheet-pad dossier-pane" style={{ color: "var(--ink-muted)", textAlign: "center", padding: "48px 24px" }}>
        Hãy chọn một sản phẩm từ danh sách bên trái để xem hồ sơ 3 lớp giá và lịch sử biến động.
      </section>
    );
  }

  const { sku_info, analysis, series, cross_shop_quotes } = detail;
  const bd = analysis?.current_breakdown ?? null;
  const confidenceLabel = analysis?.confidence ?? "LOW";
  const hasMatureHistory =
    analysis !== null &&
    analysis.verdict !== "INSUFFICIENT_HISTORY" &&
    (analysis.baseline?.clean_observed_days ?? 0) >= 7;
  const summaryText =
    analysis?.summary_vi ??
    (isOpsMode
      ? "Chưa có dữ liệu quan sát giá cho SKU này. Hãy nhập Cold-Start Backfill CSV hoặc chụp snapshot qua Extension/Worker."
      : "Đang chờ hệ thống ghi nhận dữ liệu quan sát giá đầu tiên cho sản phẩm này.");

  async function handleBackfillSubmit() {
    if (!detail) return;
    setBfMsg("Đang nhập dữ liệu lịch sử...");
    try {
      const res = await api.importBackfill(token, detail.sku_info.sku_id, { csv_text: csvText });
      const actualConf = res.analysis?.confidence ?? "LOW";
      setBfMsg(`Đã nhập thành công ${res.imported_count} mốc lịch sử (${actualConf}).`);
      onRefresh();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (isAuthErr(msg)) {
        setBfMsg("Lỗi: Chưa nhập đúng Bearer Token quản trị.");
        onAuthError?.();
      } else {
        setBfMsg(`Lỗi: ${msg}`);
      }
    }
  }

  async function handlePollNow() {
    if (!detail) return;
    setPolling(true);
    setActionMsg("Đang cào giá mới nhất từ sàn...");
    try {
      const res = await api.pollSkuNow(token, detail.sku_info.sku_id);
      setActionMsg(`${res.message} Giá thực trả: ${fmtVnd(res.effective_public_price_vnd)}.`);
      onRefresh();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (isAuthErr(msg)) {
        setActionMsg("Lỗi cào giá: Chưa nhập đúng Bearer Token quản trị.");
        onAuthError?.();
      } else {
        setActionMsg(`Lỗi cào giá: ${msg}`);
      }
    } finally {
      setPolling(false);
    }
  }

  async function handleDelete() {
    if (!detail) return;
    if (!window.confirm(`Bạn chắc chắn muốn bỏ theo dõi "${detail.sku_info.title}" khỏi danh sách?`)) {
      return;
    }
    setDeleting(true);
    setActionMsg("");
    try {
      await api.deleteSku(token, detail.sku_info.sku_id);
      onRefresh(null);
      if (onBackMobile) onBackMobile();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (isAuthErr(msg)) {
        setActionMsg("Lỗi gỡ SKU: Chưa nhập đúng Bearer Token quản trị.");
        onAuthError?.();
      } else {
        setActionMsg(`Lỗi gỡ SKU: ${msg}`);
      }
    } finally {
      setDeleting(false);
    }
  }

  const shopOrPlatformLabel =
    sku_info.shop_name && sku_info.shop_name.toLowerCase() !== sku_info.platform.toLowerCase()
      ? `${formatPlatformName(sku_info.platform)} • ${sku_info.shop_name}`
      : formatPlatformName(sku_info.platform);

  return (
    <section className="dossier-sticky dossier-pane" aria-label="Hồ sơ kiểm toán sản phẩm">
      {onBackMobile && (
        <div>
          <button type="button" className="btn btn-sm mobile-back-btn" onClick={onBackMobile}>
            <ArrowLeft size={14} aria-hidden="true" /> Quay lại Sổ Deal
          </button>
        </div>
      )}

      {loading && (
        <div className="status-strip" role="status">
          Đang cập nhật hồ sơ sản phẩm...
        </div>
      )}

      {errorMsg && (
        <div className="status-strip" style={{ borderLeftColor: "var(--audit-fake)", color: "var(--audit-fake)" }} role="alert">
          <span>{errorMsg}</span>
          {onRetry && (
            <button type="button" className="btn btn-sm" onClick={onRetry}>
              Thử lại
            </button>
          )}
        </div>
      )}

      <div className="sheet">
        <div className="dossier-head">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
            <div style={{ flex: "1 1 320px" }}>
              <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <VerdictStamp
                  verdict={analysis?.verdict ?? "INSUFFICIENT_HISTORY"}
                  size="lg"
                  deltaPct={analysis?.delta_vs_old_pct}
                />
                <span className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                  {shopOrPlatformLabel} • {isOpsMode ? `Tin cậy: ${confidenceLabel}` : translateConfidence(confidenceLabel)}
                </span>
              </div>
              <h2 className="dossier-title">{sku_info.title}</h2>
              <p className="dossier-summary">{summaryText}</p>
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {isOpsMode && sku_info.poll_mode === "worker_24x7" && (
                <button type="button" className="btn btn-primary btn-sm" disabled={polling} onClick={handlePollNow}>
                  <RefreshCw size={13} className={polling ? "spin" : ""} aria-hidden="true" />
                  {polling ? "Đang quét..." : "Quét giá ngay"}
                </button>
              )}
              {isOpsMode && (
                <button type="button" className="btn btn-sm" onClick={() => setShowBackfill((v) => !v)}>
                  <Upload size={14} aria-hidden="true" /> Nhập Cold-Start Backfill
                </button>
              )}
              <a
                href={sku_info.affiliate_url || sku_info.url}
                target="_blank"
                rel="nofollow sponsored noreferrer"
                className="btn btn-primary btn-sm"
                style={{ textDecoration: "none" }}
              >
                Xem tại {sku_info.shop_name} <ExternalLink size={13} aria-hidden="true" />
              </a>
              <a
                href={`/deal/${sku_info.sku_id}`}
                target="_blank"
                rel="noopener noreferrer"
                className="btn btn-sm"
                style={{ textDecoration: "none" }}
              >
                <Share2 size={13} aria-hidden="true" /> Hồ sơ chia sẻ
              </a>
              {isOpsMode && (
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={deleting}
                  onClick={handleDelete}
                  aria-label="Bỏ theo dõi sản phẩm này"
                  style={{ color: "var(--audit-fake)" }}
                >
                  <Trash2 size={13} aria-hidden="true" /> Bỏ theo dõi
                </button>
              )}
            </div>
          </div>

          {actionMsg && (
            <div
              className="mono"
              style={{
                marginTop: 10,
                fontSize: 12,
                color: actionMsg.startsWith("Lỗi") ? "var(--audit-fake)" : "var(--audit-real)",
              }}
            >
              {actionMsg}
            </div>
          )}

          {isOpsMode && showBackfill && (
            <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px dashed var(--border-hair)" }}>
              <div className="section-heading" style={{ marginBottom: 6 }}>
                Nhập lịch sử giá 60–90 ngày (CSV / Step-Series)
              </div>
              <textarea
                rows={4}
                aria-label="Dữ liệu CSV lịch sử giá"
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}
              />
              <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 10, marginTop: 8 }}>
                <button type="button" className="btn btn-primary btn-sm" onClick={handleBackfillSubmit}>
                  Import &amp; Tính lại Baseline
                </button>
                {bfMsg && (
                  <span style={{ fontSize: 12.5, color: bfMsg.startsWith("Lỗi") ? "var(--audit-fake)" : "var(--audit-real)" }}>
                    {bfMsg}
                  </span>
                )}
              </div>
            </div>
          )}
        </div>

        {analysis && bd ? (
          <>
            <AuditReceipt analysis={analysis} />
            <div className="chart-section">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 8 }}>
                <h3 className="section-heading" style={{ margin: 0 }}>
                  Biểu đồ Chuỗi Thời gian 3 Tầng Giá
                </h3>
                {series.length >= 2 && (
                  <span className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                    {isOpsMode ? `Nền: ${analysis.baseline?.window_mode ?? "—"} • ` : ""}Vùng đỏ: Bơm giá • Vùng xanh: Ngày đôi
                  </span>
                )}
              </div>
              <Suspense fallback={<div className="chart-skeleton">Đang tải biểu đồ chuỗi thời gian...</div>}>
                <LazyPriceChart
                  series={series}
                  oldNormalVnd={analysis.baseline?.old_normal_price_vnd ?? null}
                  min90Vnd={analysis.baseline?.min_90d_price_vnd ?? null}
                />
              </Suspense>
            </div>
          </>
        ) : (
          <div className="sheet-pad" style={{ color: "var(--ink-secondary)", fontSize: 13 }}>
            <h3 className="section-heading" style={{ color: "var(--ink-primary)" }}>
              Chưa có dữ liệu chuỗi giá lịch sử
            </h3>
            <p style={{ margin: 0 }}>
              {isOpsMode
                ? 'SKU này chưa có mốc giá nào trong cơ sở dữ liệu. Bấm "Nhập Cold-Start Backfill" ở góc trên để nạp lịch sử giá CSV hoặc chờ Extension/Worker ghi nhận snapshot đầu tiên.'
                : "Sản phẩm vừa được thêm vào danh sách và đang chờ hệ thống ghi nhận dữ liệu giá đầu tiên."}
            </p>
          </div>
        )}
      </div>

      <div className="dossier-subgrid">
        {analysis && (
          <div className="sheet sheet-pad">
            <h3 className="section-heading">Chẩn đoán 5 Bẫy &amp; Giải thích Chi tiết</h3>
            {analysis.traps.length > 0 ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 12 }}>
                {analysis.traps.map((t, idx) => (
                  <div key={`${t.code}-${idx}`} className="trap-card">
                    <div
                      style={{
                        fontWeight: 700,
                        color: "var(--audit-fake)",
                        display: "flex",
                        alignItems: "center",
                        gap: 6,
                        fontSize: 12.5,
                      }}
                    >
                      <AlertTriangle size={14} aria-hidden="true" />
                      {translateTrapCode(t.code)}
                    </div>
                    <div style={{ marginTop: 3, color: "var(--ink-primary)" }}>{t.message}</div>
                  </div>
                ))}
              </div>
            ) : hasMatureHistory ? (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 7,
                  color: "var(--audit-real)",
                  fontSize: 13,
                  fontWeight: 600,
                  marginBottom: 10,
                }}
              >
                <CheckCircle2 size={16} aria-hidden="true" />
                Không phát hiện dấu hiệu bơm giá, tráo voucher hay cắt quà.
              </div>
            ) : (
              <div
                style={{
                  display: "flex",
                  alignItems: "flex-start",
                  gap: 7,
                  color: "var(--ink-secondary)",
                  fontSize: 13,
                  marginBottom: 10,
                }}
              >
                <Info size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <span>Đang tích lũy tối thiểu 7 ngày lịch sử giá để kiểm chứng đầy đủ 5 bẫy giảm giá ảo.</span>
              </div>
            )}
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: "var(--ink-secondary)", lineHeight: 1.65 }}>
              {analysis.details_vi.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="sheet sheet-pad" style={!analysis ? { gridColumn: "1 / -1" } : undefined}>
          <h3 className="section-heading">So sánh chéo Cùng Mã ({cross_shop_quotes.length} đối chiếu)</h3>
          {cross_shop_quotes.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>
              Chưa liên kết với gian hàng/chuỗi bán lẻ khác cùng mã sản phẩm.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {cross_shop_quotes.map((q, idx) => (
                <a
                  key={idx}
                  href={q.url}
                  target="_blank"
                  rel="nofollow sponsored noreferrer"
                  className="peer-row"
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{q.shop_name}</div>
                    <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                      {formatPlatformName(q.platform)}
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <span className="mono" style={{ fontWeight: 700, color: "var(--audit-modest)" }}>
                      {fmtVnd(q.effective_public_price_vnd)}
                    </span>
                    <ExternalLink size={13} aria-hidden="true" style={{ color: "var(--ink-muted)" }} />
                  </div>
                </a>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
