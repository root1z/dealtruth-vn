import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { HeatmapChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useTheme } from "../theme";

echarts.use([HeatmapChart, GridComponent, TooltipComponent, VisualMapComponent, CanvasRenderer]);

interface Props {
  matrix: Record<string, Record<string, number>>;
}

const SHORT_LABEL: Record<string, string> = {
  GENUINE_DEEP_DEAL: "Deep Deal",
  GENUINE_MODEST_DEAL: "Modest Deal",
  NO_REAL_DISCOUNT: "No Discount",
  FAKE_DISCOUNT_PUMP_AND_DROP: "Fake Pump",
  OVERPRICED_VS_HISTORY: "Overpriced",
  INSUFFICIENT_HISTORY: "Insufficient",
};

export function ConfusionHeatmap({ matrix }: Props) {
  const elRef = useRef<HTMLDivElement | null>(null);
  const { theme, chartColors } = useTheme();

  useEffect(() => {
    if (!elRef.current) return;
    const chart = echarts.init(elRef.current);
    const labels = Object.keys(matrix);
    const shortLabels = labels.map((l) => SHORT_LABEL[l] || l);
    let maxVal = 1;

    labels.forEach((trueLbl) => {
      labels.forEach((predLbl) => {
        const v = matrix[trueLbl]?.[predLbl] ?? 0;
        if (v > maxVal) maxVal = v;
      });
    });

    const isNight = theme === "night";
    const data = labels.flatMap((trueLbl, yIdx) =>
      labels.map((predLbl, xIdx) => {
        const v = matrix[trueLbl]?.[predLbl] ?? 0;
        const highCell = v >= maxVal * 0.45;
        return {
          value: [xIdx, yIdx, v],
          label: {
            color: highCell ? (isNight ? "#151311" : "#FCFBF8") : chartColors.inkPrimary,
          },
        };
      })
    );

    chart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        position: "top",
        backgroundColor: chartColors.sheetBg,
        borderColor: chartColors.axisLine,
        textStyle: { color: chartColors.inkPrimary, fontFamily: "IBM Plex Mono, monospace", fontSize: 12 },
      },
      grid: { left: 108, right: 20, top: 18, bottom: 58 },
      xAxis: {
        type: "category",
        data: shortLabels,
        axisLine: { lineStyle: { color: chartColors.axisLine } },
        axisLabel: {
          color: chartColors.inkSecondary,
          rotate: 20,
          fontSize: 12,
          fontFamily: "IBM Plex Mono, monospace",
        },
      },
      yAxis: {
        type: "category",
        data: shortLabels,
        axisLine: { lineStyle: { color: chartColors.axisLine } },
        axisLabel: {
          color: chartColors.inkSecondary,
          fontSize: 12,
          fontFamily: "IBM Plex Mono, monospace",
        },
      },
      visualMap: {
        min: 0,
        max: maxVal,
        show: false,
        inRange: { color: chartColors.heatmapRamp },
      },
      series: [
        {
          name: "Confusion Matrix",
          type: "heatmap",
          data,
          label: {
            show: true,
            fontWeight: "bold",
            fontSize: 12,
            fontFamily: "IBM Plex Mono, monospace",
          },
          itemStyle: {
            borderColor: chartColors.gridLine,
            borderWidth: 1,
          },
        },
      ],
    });

    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [matrix, chartColors, theme]);

  return <div ref={elRef} style={{ width: "100%", height: 300 }} aria-label="Ma trận nhầm lẫn Confusion Matrix" />;
}

export default ConfusionHeatmap;
