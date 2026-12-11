import { fmtVnd } from "../api";
import type { DealAnalysis } from "../types";

interface Props {
  analysis: DealAnalysis;
}

export function AuditReceipt({ analysis }: Props) {
  const bd = analysis.current_breakdown;
  const baseline = analysis.baseline;
  const claimedPct =
    bd.original_price_vnd > bd.selling_price_vnd && bd.original_price_vnd > 0
      ? Math.round(((bd.original_price_vnd - bd.selling_price_vnd) / bd.original_price_vnd) * 100)
      : 0;
  const totalVouchers = bd.shop_voucher_vnd + bd.platform_public_voucher_vnd + bd.freeship_voucher_vnd;
  const deltaVnd = analysis.delta_vs_old_vnd;
  const deltaPct = analysis.delta_vs_old_pct;
  const isSaving = deltaVnd !== null && deltaVnd < 0;
  const isOver = deltaVnd !== null && deltaVnd > 0;
  const hasPumpPeak =
    analysis.pre_sale_peak_vnd !== null &&
    analysis.traps.some((t) => t.code === "T2_PUMP_AND_DROP");

  const deltaColor = isSaving
    ? "var(--audit-real)"
    : isOver
      ? "var(--audit-fake)"
      : "var(--ink-primary)";

  return (
    <div className="receipt-grid" aria-label="Phiếu đối chứng hai cột">
      {/* Left Column: Platform Claims */}
      <div className="receipt-col claimed">
        <div className="receipt-kicker">Sàn quảng cáo</div>
        <div className="receipt-row">
          <span style={{ color: "var(--ink-muted)" }}>Giá gạch ngang (Lớp 0)</span>
          <span className="mono" style={{ textDecoration: "line-through", color: "var(--ink-muted)" }}>
            {fmtVnd(bd.original_price_vnd)}
          </span>
        </div>
        <div className="receipt-row">
          <span style={{ color: "var(--ink-secondary)" }}>Giá bán hiển thị (Lớp 1)</span>
          <span className="mono" style={{ fontWeight: 600 }}>
            {fmtVnd(bd.selling_price_vnd)}
          </span>
        </div>
        <div className="receipt-row">
          <span style={{ color: "var(--ink-muted)" }}>Nhãn % giảm của sàn</span>
          <span className="mono" style={{ color: "var(--ink-secondary)" }}>
            {claimedPct > 0 ? `-${claimedPct}%` : "0%"}
          </span>
        </div>
        {hasPumpPeak && analysis.pre_sale_peak_vnd !== null && (
          <div className="receipt-row">
            <span style={{ color: "var(--audit-fake)" }}>Đỉnh bơm giá T-14</span>
            <span className="mono" style={{ color: "var(--audit-fake)", fontWeight: 600 }}>
              {fmtVnd(analysis.pre_sale_peak_vnd)}
            </span>
          </div>
        )}
        <div className="receipt-row total">
          <span>Ghi nhận ban đầu</span>
          <span className="mono">{fmtVnd(bd.selling_price_vnd)}</span>
        </div>
      </div>

      {/* Right Column: Audited Reality */}
      <div className="receipt-col verified">
        <div className="receipt-kicker">Thực tế kiểm toán</div>
        <div className="receipt-row">
          <span style={{ color: "var(--ink-muted)" }}>Giá thường ngày (30–90 ngày)</span>
          <span className="mono" style={{ fontWeight: 600 }}>
            {fmtVnd(baseline?.old_normal_price_vnd)}
          </span>
        </div>
        <div className="receipt-row">
          <span style={{ color: "var(--ink-muted)" }}>Voucher công khai áp được</span>
          <span className="mono" style={{ color: "var(--audit-real)" }}>
            {totalVouchers > 0 ? `-${fmtVnd(totalVouchers)}` : "0 ₫"}
          </span>
        </div>
        <div className="receipt-row">
          <span style={{ color: "var(--ink-muted)" }}>Đáy 30d / 90d</span>
          <span className="mono">
            {fmtVnd(baseline?.min_30d_price_vnd)} / {fmtVnd(baseline?.min_90d_price_vnd)}
          </span>
        </div>
        {bd.personal_extra_discount_vnd > 0 && (
          <div className="receipt-row">
            <span style={{ color: "var(--audit-amber)" }}>
              Lớp 3 ({bd.applied_conditional_offer || "Thẻ/Live"})
            </span>
            <span className="mono" style={{ color: "var(--audit-amber)", fontWeight: 600 }}>
              {fmtVnd(bd.conditional_promo_price_vnd)}
            </span>
          </div>
        )}
        <div className="receipt-row total">
          <span>Thực trả (Lớp 2)</span>
          <span className="mono" style={{ color: deltaColor, whiteSpace: "nowrap" }}>
            {fmtVnd(bd.effective_public_price_vnd)}
            {deltaPct !== null ? ` (${deltaPct > 0 ? "+" : ""}${deltaPct.toFixed(1)}%)` : ""}
          </span>
        </div>
      </div>
    </div>
  );
}
