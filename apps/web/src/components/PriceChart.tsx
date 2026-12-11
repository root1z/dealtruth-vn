import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useTheme } from "../theme";
import type { SeriesPoint } from "../types";

echarts.use([
  LineChart,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  CanvasRenderer,
]);

interface Props {
  series: SeriesPoint[];
  oldNormalVnd: number | null;
  min90Vnd: number | null;
}

export function PriceChart({ series, oldNormalVnd, min90Vnd }: Props) {
  const elRef = useRef<HTMLDivElement | null>(null);
  const { chartColors } = useTheme();

  useEffect(() => {
    if (series.length < 2 || !elRef.current) return;
    const chart = echarts.init(elRef.current);

    const origData: Array<[number, number]> = [];
    const sellData: Array<[number, number]> = [];
    const effData: Array<[number, number]> = [];
    const markAreas: Array<[{ xAxis: number; itemStyle: { color: string } }, { xAxis: number }]> = [];

    series.forEach((pt) => {
      const tStart = new Date(pt.timestamp).getTime();
      const tEnd = new Date(pt.valid_to).getTime();

      origData.push([tStart, pt.original_price_vnd]);
      sellData.push([tStart, pt.selling_price_vnd]);
      effData.push([tStart, pt.effective_public_price_vnd]);

      const endSpan = Math.max(tEnd, tStart + 12 * 3600 * 1000);
      if (oldNormalVnd && pt.effective_public_price_vnd >= oldNormalVnd * 1.1) {
        markAreas.push([
          { xAxis: tStart, itemStyle: { color: chartColors.pumpArea } },
          { xAxis: endSpan },
        ]);
      } else if (pt.is_campaign_day) {
        markAreas.push([
          { xAxis: tStart, itemStyle: { color: chartColors.campaignArea } },
          { xAxis: endSpan },
        ]);
      }
    });

    const last = series[series.length - 1];
    const lastStart = new Date(last.timestamp).getTime();
    const lastEnd = new Date(last.valid_to).getTime();
    if (lastEnd - lastStart > 60 * 1000) {
      origData.push([lastEnd, last.original_price_vnd]);
      sellData.push([lastEnd, last.selling_price_vnd]);
      effData.push([lastEnd, last.effective_public_price_vnd]);
    }

    const sameOrCloseLines =
      oldNormalVnd !== null &&
      min90Vnd !== null &&
      (oldNormalVnd === min90Vnd || Math.abs(oldNormalVnd - min90Vnd) / Math.max(oldNormalVnd, 1) < 0.03);

    const markLines: Array<Record<string, unknown>> = [];

    if (oldNormalVnd) {
      markLines.push({
        yAxis: oldNormalVnd,
        name: "Giá thường ngày",
        lineStyle: { color: chartColors.baselineLine, type: "dashed", width: 1.5 },
        label: {
          position: "insideEndTop",
          color: chartColors.baselineLabel,
          backgroundColor: chartColors.sheetBg,
          padding: [2, 6],
          fontFamily: "IBM Plex Mono, monospace",
          fontSize: 12,
          formatter: `Giá thường ngày: ${oldNormalVnd.toLocaleString("vi-VN")} ₫`,
        },
      });
    }
    if (min90Vnd) {
      markLines.push({
        yAxis: min90Vnd,
        name: "Đáy 90 ngày",
        lineStyle: { color: chartColors.min90Line, type: "dotted", width: 1.5 },
        label: {
          position: sameOrCloseLines ? "insideStartBottom" : "insideEndBottom",
          color: chartColors.min90Label,
          backgroundColor: chartColors.sheetBg,
          padding: [2, 6],
          fontFamily: "IBM Plex Mono, monospace",
          fontSize: 12,
          formatter: `Đáy 90 ngày: ${min90Vnd.toLocaleString("vi-VN")} ₫`,
        },
      });
    }

    const isNarrow = elRef.current.clientWidth < 500;
    chart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: chartColors.sheetBg,
        borderColor: chartColors.axisLine,
        borderWidth: 1,
        textStyle: { color: chartColors.inkPrimary, fontSize: 12, fontFamily: "IBM Plex Mono, monospace" },
        valueFormatter: (val: unknown) =>
          typeof val === "number" ? `${val.toLocaleString("vi-VN")} ₫` : String(val ?? "—"),
      },
      legend: {
        data: ["Giá niêm yết", "Giá bán hiển thị", "Thực trả phổ thông"],
        textStyle: { color: chartColors.inkSecondary, fontSize: 12, fontFamily: "Be Vietnam Pro, sans-serif" },
        top: 0,
      },
      grid: { left: 60, right: 20, top: isNarrow ? 58 : 42, bottom: 28 },
      xAxis: {
        type: "time",
        axisLine: { lineStyle: { color: chartColors.axisLine } },
        axisLabel: {
          color: chartColors.inkMuted,
          fontFamily: "IBM Plex Mono, monospace",
          fontSize: 12,
          hideOverlap: true,
        },
      },
      yAxis: {
        type: "value",
        scale: true,
        min: (value: { min: number; max: number }) =>
          Math.max(0, Math.floor(value.min - Math.max((value.max - value.min) * 0.12, value.min * 0.02))),
        splitLine: { lineStyle: { color: chartColors.gridLine } },
        axisLabel: {
          color: chartColors.inkMuted,
          fontFamily: "IBM Plex Mono, monospace",
          fontSize: 12,
          formatter: (v: number) => `${(v / 1000).toLocaleString("vi-VN")}k`,
        },
      },
      series: [
        {
          name: "Giá niêm yết",
          type: "line",
          step: "end",
          data: origData,
          lineStyle: { color: chartColors.origLine, width: 1.5, type: "dashed" },
          itemStyle: { color: chartColors.origLine },
          showSymbol: series.length <= 2,
          symbolSize: 7,
        },
        {
          name: "Giá bán hiển thị",
          type: "line",
          step: "end",
          data: sellData,
          lineStyle: { color: chartColors.sellLine, width: 2 },
          itemStyle: { color: chartColors.sellLine },
          showSymbol: series.length <= 2,
          symbolSize: 7,
        },
        {
          name: "Thực trả phổ thông",
          type: "line",
          step: "end",
          data: effData,
          lineStyle: { color: chartColors.effLine, width: 2.8 },
          itemStyle: { color: chartColors.effLine },
          areaStyle: { color: chartColors.effArea },
          showSymbol: series.length <= 2,
          symbolSize: 8,
          markLine: { silent: true, data: markLines },
          markArea: { data: markAreas },
        },
      ],
    });

    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [series, oldNormalVnd, min90Vnd, chartColors]);

  if (series.length < 2) {
    const latest = series[series.length - 1];
    return (
      <div className="cold-chart-box" aria-label="Trạng thái tích lũy biểu đồ giá">
        <div style={{ fontWeight: 600, color: "var(--ink-primary)", marginBottom: 4 }}>
          Đang tích lũy chuỗi giá ({series.length} mốc quan sát)
        </div>
        <div style={{ fontSize: 13, color: "var(--ink-secondary)" }}>
          Biểu đồ biến động 3 tầng giá sẽ hiển thị đầy đủ ngay khi sản phẩm có từ 2 mốc cập nhật trở lên.
        </div>
        {latest && (
          <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 8 }}>
            Mốc hiện tại: Niêm yết {latest.original_price_vnd.toLocaleString("vi-VN")} ₫ • Bán{" "}
            {latest.selling_price_vnd.toLocaleString("vi-VN")} ₫ • Thực trả{" "}
            {latest.effective_public_price_vnd.toLocaleString("vi-VN")} ₫
          </div>
        )}
      </div>
    );
  }

  return <div ref={elRef} style={{ width: "100%", height: 340 }} aria-label="Biểu đồ biến động giá 3 tầng" />;
}

export default PriceChart;
