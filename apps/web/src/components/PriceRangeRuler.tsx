interface Props {
  effective: number | null;
  oldNormal: number | null;
  min90: number | null;
  originalOrPeak: number | null;
  verdict: string;
}

function fmtCompactVnd(val: number): string {
  if (val >= 1_000_000) {
    const tr = val / 1_000_000;
    return `${Number.isInteger(tr) ? tr : tr.toFixed(2).replace(/0+$/, "").replace(/\.$/, "")}tr`;
  }
  if (val >= 1000) {
    return `${Math.round(val / 1000)}k`;
  }
  return `${val}đ`;
}

export function PriceRangeRuler({
  effective,
  oldNormal,
  min90,
  originalOrPeak,
  verdict,
}: Props) {
  if (effective === null) {
    return null;
  }

  // Without historical baseline or 90d low, avoid drawing a misleading historical ruler
  if (oldNormal === null && min90 === null) {
    if (originalOrPeak !== null && originalOrPeak > effective) {
      return (
        <div className="ruler-labels" style={{ paddingTop: 2 }}>
          <span>
            Niêm yết {fmtCompactVnd(originalOrPeak)} → Hiện tại {fmtCompactVnd(effective)} (đang tích lũy 30–90 ngày)
          </span>
        </div>
      );
    }
    return null;
  }

  const points = [effective, oldNormal, min90, originalOrPeak].filter(
    (v): v is number => v !== null && v > 0
  );
  if (points.length < 2) {
    return null;
  }

  const lo = Math.min(...points);
  const hi = Math.max(...points);
  const span = hi - lo;
  if (span <= 0) {
    return null;
  }

  const pct = (v: number) => {
    const raw = ((v - lo) / span) * 90 + 5;
    return `${Math.max(4, Math.min(96, raw)).toFixed(1)}%`;
  };

  const curColor =
    verdict === "GENUINE_DEEP_DEAL"
      ? "var(--audit-real)"
      : verdict === "GENUINE_MODEST_DEAL"
        ? "var(--audit-modest)"
        : verdict === "FAKE_DISCOUNT_PUMP_AND_DROP"
          ? "var(--audit-fake)"
          : verdict === "OVERPRICED_VS_HISTORY"
            ? "var(--audit-amber)"
            : "var(--ink-primary)";

  const minLeft = min90 !== null ? ((min90 - lo) / span) * 90 + 5 : 5;
  const normRight = oldNormal !== null ? ((oldNormal - lo) / span) * 90 + 5 : minLeft;
  const bandLeft = Math.min(minLeft, normRight);
  const bandWidth = Math.max(0, Math.abs(normRight - minLeft));

  const isNewLow = min90 !== null && effective < min90;
  const leftAnchorLabel = isNewLow
    ? `Đáy mới ${fmtCompactVnd(effective)}`
    : `Đáy ${fmtCompactVnd(min90 ?? lo)}`;

  const ariaLabel = `Biên độ 90 ngày từ ${fmtCompactVnd(lo)} đến ${fmtCompactVnd(hi)}, thực trả ${fmtCompactVnd(effective)}${
    oldNormal ? `, giá thường ngày ${fmtCompactVnd(oldNormal)}` : ""
  }`;

  return (
    <div className="ruler-wrap" aria-label={ariaLabel}>
      <div className="ruler-track">
        {bandWidth > 0 && (
          <span
            className="ruler-band"
            style={{ left: `${bandLeft.toFixed(1)}%`, width: `${bandWidth.toFixed(1)}%` }}
          />
        )}
        {oldNormal !== null && (
          <span
            className="ruler-tick normal"
            style={{ left: pct(oldNormal) }}
            title={`Giá thường ngày: ${oldNormal.toLocaleString("vi-VN")} ₫`}
          />
        )}
        {originalOrPeak !== null && originalOrPeak > (oldNormal ?? 0) && (
          <span
            className="ruler-tick peak"
            style={{ left: pct(originalOrPeak) }}
            title={`Giá niêm yết / đỉnh: ${originalOrPeak.toLocaleString("vi-VN")} ₫`}
          />
        )}
        <span
          className="ruler-current"
          style={{ left: pct(effective), backgroundColor: curColor }}
          title={`Thực trả hôm nay: ${effective.toLocaleString("vi-VN")} ₫`}
        />
      </div>
      <div className="ruler-labels">
        <span>{leftAnchorLabel}</span>
        <span>{oldNormal ? `Thường ngày ${fmtCompactVnd(oldNormal)}` : "Đang tích lũy"}</span>
        <span>Đỉnh {fmtCompactVnd(hi)}</span>
      </div>
    </div>
  );
}
