import { useMemo, useState } from "react";
import type { SeriesPoint } from "../types";
import { formatPriceVnd, formatVndCompact, type VerdictTone } from "./previewData";

interface Props {
  series: SeriesPoint[];
  oldNormalVnd: number | null;
  min90Vnd: number | null;
  tone: VerdictTone;
  isDemoOverlay?: boolean;
}

function fmtDateShort(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function fmtDateFull(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" });
}

export function StepPriceChart({ series, oldNormalVnd, min90Vnd, tone, isDemoOverlay = false }: Props) {
  const [windowDays, setWindowDays] = useState<30 | 90>(90);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);

  const visiblePoints = useMemo(() => {
    if (series.length === 0) return [];
    const sorted = [...series].sort(
      (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
    );
    const cutoff = Date.now() - windowDays * 86_400_000;
    const filtered = sorted.filter((pt) => new Date(pt.timestamp).getTime() >= cutoff);
    return filtered.length >= 2 ? filtered : sorted;
  }, [series, windowDays]);

  const W = 640;
  const H = 224;
  const padL = 58;
  const padR = 16;
  const padT = 18;
  const padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const computed = useMemo(() => {
    if (visiblePoints.length < 2) return null;

    const times = visiblePoints.map((pt) => new Date(pt.timestamp).getTime());
    const lastPt = visiblePoints[visiblePoints.length - 1];
    const lastValidTo = new Date(lastPt.valid_to).getTime();
    const minT = Math.min(...times);
    const maxT = Math.max(...times, Number.isFinite(lastValidTo) ? lastValidTo : minT + 86_400_000);
    const spanT = Math.max(86_400_000, maxT - minT);

    const vals = visiblePoints.map((pt) => pt.effective_public_price_vnd);
    if (oldNormalVnd) vals.push(oldNormalVnd);
    if (min90Vnd) vals.push(min90Vnd);

    const rawMin = Math.min(...vals);
    const rawMax = Math.max(...vals);
    const margin = Math.max(50_000, Math.round((rawMax - rawMin) * 0.18));
    const minP = Math.max(0, rawMin - margin);
    const maxP = rawMax + margin;
    const spanP = Math.max(10_000, maxP - minP);

    const xOf = (ms: number) => Math.round((padL + ((ms - minT) / spanT) * plotW) * 10) / 10;
    const yOf = (vnd: number) => Math.round((padT + plotH - ((vnd - minP) / spanP) * plotH) * 10) / 10;

    const nodes = visiblePoints.map((pt, idx) => {
      const tMs = new Date(pt.timestamp).getTime();
      const endMsRaw = new Date(pt.valid_to).getTime();
      const nextMs = idx < visiblePoints.length - 1 ? new Date(visiblePoints[idx + 1].timestamp).getTime() : maxT;
      const endMs = Math.max(tMs, Math.min(nextMs, Number.isFinite(endMsRaw) ? endMsRaw : nextMs));
      const isPump = Boolean(oldNormalVnd && pt.effective_public_price_vnd >= oldNormalVnd * 1.08);
      return {
        idx,
        pt,
        x: xOf(tMs),
        endX: xOf(nextMs),
        pumpEndX: xOf(endMs),
        y: yOf(pt.effective_public_price_vnd),
        isPump,
      };
    });

    // Build SVG Step-After path: move to node 0, hold horizontally to next node X, drop/rise vertically to next node Y
    let lineD = `M ${nodes[0].x} ${nodes[0].y}`;
    for (let i = 0; i < nodes.length - 1; i++) {
      lineD += ` H ${nodes[i + 1].x} V ${nodes[i + 1].y}`;
    }
    const tailX = Math.max(nodes[nodes.length - 1].x, xOf(maxT));
    lineD += ` H ${tailX}`;

    const baseBottom = padT + plotH;
    const areaD = `${lineD} V ${baseBottom} H ${nodes[0].x} Z`;

    const yTicks = [0, 0.5, 1].map((frac) => {
      const val = Math.round(minP + spanP * frac);
      return { y: yOf(val), label: formatVndCompact(val) };
    });

    const xMidIdx = Math.floor(nodes.length / 2);
    const xTicks = [
      { x: nodes[0].x, label: fmtDateShort(nodes[0].pt.timestamp), anchor: "start" as const },
      ...(nodes.length >= 3
        ? [{ x: nodes[xMidIdx].x, label: fmtDateShort(nodes[xMidIdx].pt.timestamp), anchor: "middle" as const }]
        : []),
      { x: tailX, label: "Hôm nay", anchor: "end" as const },
    ];

    return {
      nodes,
      lineD,
      areaD,
      yTicks,
      xTicks,
      baseBottom,
      baselineY: oldNormalVnd ? yOf(oldNormalVnd) : null,
      floorY: min90Vnd ? yOf(min90Vnd) : null,
    };
  }, [visiblePoints, oldNormalVnd, min90Vnd, plotW, plotH]);

  if (!computed) return null;

  const activeIdx =
    selectedIndex !== null && computed.nodes[selectedIndex] ? selectedIndex : computed.nodes.length - 1;
  const activeNode = computed.nodes[activeIdx];
  const strokeColor = tone === "bad" ? "#ff5b57" : tone === "good" ? "#12b3a4" : "#17140d";
  const labelColor = tone === "bad" ? "#7a1210" : tone === "good" ? "#096b62" : "#17140d";
  const areaColor =
    tone === "bad"
      ? "rgba(255, 91, 87, 0.14)"
      : tone === "good"
        ? "rgba(18, 179, 164, 0.14)"
        : "rgba(23, 20, 13, 0.07)";

  return (
    <div>
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 10,
          marginBottom: 10,
        }}
      >
        <div>
          <div style={{ fontSize: 13, fontWeight: 700, color: "var(--dtp-ink)" }} className="dtp-num">
            {fmtDateFull(activeNode.pt.timestamp)}: {formatPriceVnd(activeNode.pt.effective_public_price_vnd)}
            {activeNode.isPump && (
              <span style={{ color: "var(--dtp-bad)", marginLeft: 8 }}>• Tăng giá trước sale</span>
            )}
            {!activeNode.isPump && activeNode.pt.is_campaign_day && (
              <span style={{ color: "var(--dtp-good)", marginLeft: 8 }}>• Ngày sale</span>
            )}
          </div>
          <div style={{ fontSize: 12, color: "var(--dtp-muted)" }}>
            Niêm yết: <span className="dtp-num">{formatPriceVnd(activeNode.pt.original_price_vnd)}</span>
            {isDemoOverlay && <span style={{ marginLeft: 8 }}>• Chuỗi minh họa 90 ngày</span>}
          </div>
        </div>

        <div className="dtp-mode-switch" role="group" aria-label="Khung thời gian biểu đồ">
          <button
            type="button"
            className={`dtp-mode-opt ${windowDays === 30 ? "active" : ""}`}
            onClick={() => {
              setWindowDays(30);
              setSelectedIndex(null);
            }}
          >
            30 ngày
          </button>
          <button
            type="button"
            className={`dtp-mode-opt ${windowDays === 90 ? "active" : ""}`}
            onClick={() => {
              setWindowDays(90);
              setSelectedIndex(null);
            }}
          >
            90 ngày
          </button>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        style={{ width: "100%", height: "auto", display: "block" }}
        role="img"
        aria-label={`Biểu đồ bậc thang lịch sử giá ${windowDays} ngày, hiện tại ${formatPriceVnd(activeNode.pt.effective_public_price_vnd)}`}
      >
        {/* Horizontal Y gridlines & labels */}
        {computed.yTicks.map((tk, i) => (
          <g key={i}>
            <line x1={padL} y1={tk.y} x2={W - padR} y2={tk.y} stroke="#ebe3d3" strokeWidth="1.5" />
            <text x={padL - 8} y={tk.y + 4} textAnchor="end" fontSize="11.5" fontWeight="600" fill="#453f35" fontFamily="inherit">
              {tk.label}
            </text>
          </g>
        ))}

        {/* Shaded pump-and-drop intervals */}
        {computed.nodes.map((n) =>
          n.isPump ? (
            <rect
              key={`pump-${n.idx}`}
              x={n.x}
              y={padT}
              width={Math.max(10, n.endX - n.x)}
              height={plotH}
              fill="rgba(255, 91, 87, 0.16)"
            />
          ) : null
        )}

        {/* Dashed average baseline */}
        {computed.baselineY !== null && oldNormalVnd && (
          <g>
            <line
              x1={padL}
              y1={computed.baselineY}
              x2={W - padR}
              y2={computed.baselineY}
              stroke="#5c5549"
              strokeWidth="1.6"
              strokeDasharray="5 4"
            />
            <text
              x={W - padR}
              y={Math.max(padT + 10, computed.baselineY - 6)}
              textAnchor="end"
              fontSize="11"
              fontWeight="700"
              fill="#453f35"
              stroke="#ffffff"
              strokeWidth="4"
              paintOrder="stroke"
              strokeLinejoin="round"
              fontFamily="inherit"
            >
              TB 90 ngày: {formatVndCompact(oldNormalVnd)}
            </text>
          </g>
        )}

        {/* Dotted 90d floor */}
        {computed.floorY !== null && min90Vnd && min90Vnd !== oldNormalVnd && (
          <g>
            <line
              x1={padL}
              y1={computed.floorY}
              x2={W - padR}
              y2={computed.floorY}
              stroke="#096b62"
              strokeWidth="1.6"
              strokeDasharray="3 4"
            />
            <text
              x={padL + 6}
              y={Math.min(computed.baseBottom - 5, computed.floorY + 13)}
              textAnchor="start"
              fontSize="11"
              fontWeight="700"
              fill="#096b62"
              stroke="#ffffff"
              strokeWidth="4"
              paintOrder="stroke"
              strokeLinejoin="round"
              fontFamily="inherit"
            >
              Đáy: {formatVndCompact(min90Vnd)}
            </text>
          </g>
        )}

        {/* Step area & step line */}
        <path d={computed.areaD} fill={areaColor} />
        <path d={computed.lineD} fill="none" stroke={strokeColor} strokeWidth="3" strokeLinejoin="miter" />

        {/* Interactive nodes */}
        {computed.nodes.map((n) => {
          const isSel = n.idx === activeIdx;
          const dotColor = n.isPump ? "#ff5b57" : strokeColor;
          return (
            <g
              key={n.idx}
              style={{ cursor: "pointer" }}
              onMouseEnter={() => setSelectedIndex(n.idx)}
              onClick={() => setSelectedIndex(n.idx)}
            >
              <circle cx={n.x} cy={n.y} r={14} fill="transparent" />
              <circle
                cx={n.x}
                cy={n.y}
                r={isSel ? 6 : 4}
                fill={isSel ? dotColor : "#ffffff"}
                stroke="#17140d"
                strokeWidth="2.4"
              />
            </g>
          );
        })}

        {/* Bottom X-axis labels with comfortable bottom margin */}
        {computed.xTicks.map((xt, i) => (
          <text
            key={i}
            x={xt.x}
            y={H - 8}
            textAnchor={xt.anchor}
            fontSize="11.5"
            fontWeight={i === computed.xTicks.length - 1 ? "700" : "600"}
            fill={i === computed.xTicks.length - 1 ? labelColor : "#453f35"}
            fontFamily="inherit"
          >
            {xt.label}
          </text>
        ))}
      </svg>
    </div>
  );
}
