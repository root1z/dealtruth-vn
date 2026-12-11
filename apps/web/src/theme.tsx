import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { safeGetStorage, safeSetStorage } from "./utils/browser";

export type EditorialTheme = "paper" | "night";

export interface ChartPalette {
  sheetBg: string;
  insetBg: string;
  inkPrimary: string;
  inkSecondary: string;
  inkMuted: string;
  gridLine: string;
  axisLine: string;
  origLine: string;
  sellLine: string;
  effLine: string;
  effArea: string;
  baselineLine: string;
  baselineLabel: string;
  min90Line: string;
  min90Label: string;
  pumpArea: string;
  campaignArea: string;
  heatmapRamp: [string, string, string];
  heatmapText: string;
}

const PAPER_CHART: ChartPalette = {
  sheetBg: "#FCFBF8",
  insetBg: "#EFEAE0",
  inkPrimary: "#171412",
  inkSecondary: "#433D35",
  inkMuted: "#5C544B",
  gridLine: "#E6DFD2",
  axisLine: "#C8BEB0",
  origLine: "#7D7469",
  sellLine: "#225470",
  effLine: "#165E41",
  effArea: "rgba(22, 94, 65, 0.09)",
  baselineLine: "#165E41",
  baselineLabel: "#145339",
  min90Line: "#82510A",
  min90Label: "#754708",
  pumpArea: "rgba(179, 48, 29, 0.14)",
  campaignArea: "rgba(34, 84, 112, 0.10)",
  heatmapRamp: ["#F6F2EA", "#96C4AF", "#165E41"],
  heatmapText: "#171412",
};

const NIGHT_CHART: ChartPalette = {
  sheetBg: "#1D1A17",
  insetBg: "#26221E",
  inkPrimary: "#F2ECE2",
  inkSecondary: "#C8BFAF",
  inkMuted: "#A39A8D",
  gridLine: "#2E2924",
  axisLine: "#474038",
  origLine: "#8F8578",
  sellLine: "#6BA9CC",
  effLine: "#4EAD7F",
  effArea: "rgba(78, 173, 127, 0.11)",
  baselineLine: "#4EAD7F",
  baselineLabel: "#6BC599",
  min90Line: "#DFA044",
  min90Label: "#EBB767",
  pumpArea: "rgba(232, 104, 85, 0.17)",
  campaignArea: "rgba(107, 169, 204, 0.12)",
  heatmapRamp: ["#221E1A", "#2C5E47", "#4EAD7F"],
  heatmapText: "#F2ECE2",
};

interface ThemeContextValue {
  theme: EditorialTheme;
  toggleTheme: () => void;
  chartColors: ChartPalette;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<EditorialTheme>(() => {
    const saved = safeGetStorage("dealtruth_theme");
    if (saved === "night" || saved === "paper") {
      return saved;
    }
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches) {
      return "night";
    }
    return "paper";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    safeSetStorage("dealtruth_theme", theme);
  }, [theme]);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      toggleTheme: () => setTheme((prev) => (prev === "paper" ? "night" : "paper")),
      chartColors: theme === "night" ? NIGHT_CHART : PAPER_CHART,
    }),
    [theme]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used inside ThemeProvider");
  }
  return ctx;
}
