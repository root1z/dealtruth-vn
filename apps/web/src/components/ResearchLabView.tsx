import { lazy, Suspense } from "react";
import { fmtVnd } from "../api";
import type { AffiliateViabilityReport, BenchmarkReport } from "../types";

const LazyConfusionHeatmap = lazy(() => import("./ConfusionHeatmap"));

interface Props {
  report: BenchmarkReport | null;
  viability?: AffiliateViabilityReport | null;
  loading?: boolean;
  errorMsg?: string;
  onRetry?: () => void;
}

export function ResearchLabView({ report, viability, loading = false, errorMsg = "", onRetry }: Props) {
  if (errorMsg && !report) {
    return (
      <div className="sheet sheet-pad" style={{ textAlign: "center", padding: 36 }}>
        <div style={{ color: "var(--audit-fake)", marginBottom: 12 }}>{errorMsg}</div>
        {onRetry && (
          <button type="button" className="btn btn-sm" onClick={onRetry}>
            Thử lại
          </button>
        )}
      </div>
    );
  }

  if (loading && !report) {
    return (
      <div className="sheet sheet-pad" style={{ textAlign: "center", color: "var(--ink-muted)", padding: 40 }}>
        Đang tải kết quả Benchmark Nghiên cứu...
      </div>
    );
  }

  if (!report) {
    return (
      <div className="sheet sheet-pad" style={{ textAlign: "center", color: "var(--ink-muted)", padding: 40 }}>
        Chưa có dữ liệu Benchmark Nghiên cứu.
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="metrics-rail" style={{ marginBottom: 0 }}>
        <div className="metric-cell">
          <span className="metric-label">Macro-F1 (60 kịch bản)</span>
          <span className="metric-val" style={{ color: "var(--audit-real)" }}>
            {report.macro_f1.toFixed(4)}
          </span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Recall Bẫy Bơm giá (T2)</span>
          <span className="metric-val" style={{ color: "var(--audit-modest)" }}>
            {(report.t2_pump_and_drop_recall * 100).toFixed(1)}%
          </span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">MAPE Giá cũ (&ge; 21 ngày)</span>
          <span className="metric-val">{report.mape_full_history_pct.toFixed(3)}%</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">MAPE Cold-Start (12 ngày)</span>
          <span className="metric-val">{report.mape_cold_start_pct.toFixed(3)}%</span>
        </div>
      </div>

      <div className="dossier-subgrid">
        <div className="sheet sheet-pad">
          <h3 className="section-heading">Confusion Matrix Phân loại Verdict</h3>
          <Suspense
            fallback={
              <div className="chart-skeleton" style={{ height: 300 }}>
                Đang tải ma trận nhầm lẫn...
              </div>
            }
          >
            <LazyConfusionHeatmap matrix={report.confusion_matrix} />
          </Suspense>
        </div>

        <div className="sheet sheet-pad">
          <h3 className="section-heading">Hiệu năng Phát hiện 5 Bẫy Giảm giá Ảo</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Mã bẫy</th>
                  <th>TP / FP / FN</th>
                  <th>Precision</th>
                  <th>Recall</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(report.trap_metrics).map(([code, m]) => (
                  <tr key={code}>
                    <td className="mono" style={{ fontSize: 12 }}>{code}</td>
                    <td className="mono">{m.tp} / {m.fp} / {m.fn}</td>
                    <td className="mono">{m.precision.toFixed(3)}</td>
                    <td className="mono">{m.recall.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="sheet sheet-pad">
        <h3 className="section-heading">
          Phạm vi Tập mẫu Thực nghiệm (seed_watchlist.yaml: {report.seed_watchlist.total_listings} Listing / {report.seed_watchlist.groups} Canonical Groups)
        </h3>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 18, fontSize: 13, color: "var(--ink-secondary)" }}>
          <div>
            Ngành hàng:{" "}
            <span className="mono" style={{ color: "var(--ink-primary)", fontWeight: 600 }}>
              Tech & Gia dụng ({report.seed_watchlist.by_category.tech_appliance ?? 0}) • Mỹ phẩm & FMCG ({report.seed_watchlist.by_category.cosmetics_fmcg ?? 0})
            </span>
          </div>
          <div>
            Phân bổ sàn:{" "}
            <span className="mono" style={{ color: "var(--ink-primary)" }}>
              {Object.entries(report.seed_watchlist.by_platform)
                .map(([k, v]) => `${k}:${v}`)
                .join(" | ")}
            </span>
          </div>
        </div>
      </div>

      {viability && (
        <>
          <div className="sheet sheet-pad">
            <h3 className="section-heading">
              Nghiên Cứu Khả Thi Kinh Doanh Affiliate (Phase 0–1): Khoảng Trống Thị Phần vs Thực Trạng
            </h3>
            <div className="metrics-rail" style={{ marginBottom: 12 }}>
              <div className="metric-cell">
                <span className="metric-label">Shopee + TikTok (GMV VN)</span>
                <span className="metric-val" style={{ color: "var(--audit-amber)" }}>
                  ~97.0%
                </span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Listing Shopee/TikTok trong DB</span>
                <span
                  className="metric-val"
                  style={{
                    color:
                      viability.live_audit.shopee_tiktok_tracked_share_pct > 20
                        ? "var(--audit-real)"
                        : "var(--audit-fake)",
                  }}
                >
                  {viability.live_audit.shopee_tiktok_tracked_share_pct.toFixed(1)}%
                </span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Sàn TMĐT Đã Duyệt Chiến Dịch</span>
                <span
                  className="metric-val"
                  style={{ color: "var(--audit-modest)" }}
                  title={viability.live_audit.approved_platforms.join(", ")}
                >
                  {viability.live_audit.approved_platforms.length} sàn
                </span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Thất Thoát Trần 35k Shopee (Đơn 3tr @2.5%)</span>
                <span className="metric-val" style={{ color: "var(--audit-fake)" }}>
                  -{viability.economics.cap_impact.commission_loss_pct.toFixed(1)}%
                </span>
              </div>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 16, fontSize: 12.5, color: "var(--ink-secondary)" }}>
              <div>
                Listing hiện có:{" "}
                <span className="mono" style={{ color: "var(--ink-primary)" }}>
                  {Object.entries(viability.live_audit.listings_by_platform)
                    .map(([k, v]) => `${k}:${v}`)
                    .join(" | ") || "chưa có"}
                </span>
              </div>
              <div>
                Voucher hiệu lực:{" "}
                <span className="mono" style={{ color: "var(--ink-primary)" }}>
                  {Object.entries(viability.live_audit.active_vouchers_by_platform)
                    .map(([k, v]) => `${k}:${v}`)
                    .join(" | ") || "chưa có"}
                </span>
              </div>
              <div>
                Thiếu chiến dịch:{" "}
                <span className="mono" style={{ color: "var(--audit-fake)" }}>
                  {viability.live_audit.missing_major_platforms.join(", ") || "Đủ"}
                </span>
              </div>
            </div>
          </div>

          <div className="sheet sheet-pad">
            <h3 className="section-heading">
              Mô Phỏng Đơn Vị Kinh Tế 4 Ngách (Bear / Base / Bull — Sau Thuế TNCN {viability.economics.assumptions.pit_tax_rate_pct}%)
            </h3>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Ngách</th>
                    <th>Kịch Bản</th>
                    <th>AOV</th>
                    <th>HH/Đơn</th>
                    <th>CVR Hiệu Dụng</th>
                    <th>EPC Ròng</th>
                    <th>Click/Ngày @10tr</th>
                    <th>Lãi Ròng @300 Click/Ngày</th>
                  </tr>
                </thead>
                <tbody>
                  {viability.economics.niches.flatMap((niche) =>
                    (["bear", "base", "bull"] as const).map((scKey) => {
                      const sc = niche.scenarios[scKey];
                      if (!sc) return null;
                      return (
                        <tr key={`${niche.niche_id}-${scKey}`}>
                          <td>{scKey === "bear" ? niche.niche_label_vi : ""}</td>
                          <td className="mono" style={{ fontWeight: scKey === "base" ? 700 : 400 }}>
                            {scKey.toUpperCase()}
                          </td>
                          <td className="mono">{sc.aov_vnd > 0 ? fmtVnd(sc.aov_vnd) : "CPA"}</td>
                          <td className="mono">{fmtVnd(sc.gross_comm_per_order_vnd)}</td>
                          <td className="mono">{sc.effective_cvr_pct.toFixed(2)}%</td>
                          <td
                            className="mono"
                            style={{
                              fontWeight: 700,
                              color: sc.net_epc_vnd >= 400 ? "var(--audit-real)" : "var(--audit-amber)",
                            }}
                          >
                            {sc.net_epc_vnd.toFixed(1)}đ
                          </td>
                          <td className="mono">{sc.clicks_daily_10m ?? "—"}</td>
                          <td className="mono">{fmtVnd(sc.net_profit_at_300_clicks_day_vnd)}</td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="dossier-subgrid">
            <div className="sheet sheet-pad">
              <h3 className="section-heading">6 Giả Thuyết Nghiên Cứu (H1–H6)</h3>
              <div style={{ display: "grid", gap: 10 }}>
                {viability.hypotheses.map((h) => (
                  <div
                    key={h.id}
                    style={{
                      padding: "8px 10px",
                      border: "1px solid var(--border-hair)",
                      borderRadius: 2,
                      background: "var(--bg-inset)",
                    }}
                  >
                    <div style={{ fontWeight: 700, fontSize: 13 }}>
                      <span className="mono">{h.id}</span> — {h.title}
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", marginTop: 3 }}>
                      {h.hypothesis}
                    </div>
                    <div className="mono" style={{ fontSize: 12, color: "var(--audit-fake)", marginTop: 4 }}>
                      Bác bỏ nếu: {h.falsification}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="sheet sheet-pad">
              <h3 className="section-heading">Đối Chiếu 5 Mô Hình Đối Thủ Tại VN</h3>
              <div style={{ display: "grid", gap: 10 }}>
                {viability.competitors.map((comp) => (
                  <div
                    key={comp.id}
                    style={{
                      padding: "8px 10px",
                      border: "1px solid var(--border-hair)",
                      borderRadius: 2,
                      background: "var(--bg-inset)",
                    }}
                  >
                    <div style={{ fontWeight: 700, fontSize: 13 }}>{comp.name}</div>
                    <div style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 2 }}>
                      {comp.model_type} • {comp.primary_traffic}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--audit-real)", marginTop: 4 }}>
                      Lợi thế DealTruth: {comp.dealtruth_differentiation}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
