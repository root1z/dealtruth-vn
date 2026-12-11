import {
  AlertOctagon,
  ArrowUpCircle,
  BadgeCheck,
  Clock,
  MinusCircle,
  TrendingDown,
} from "lucide-react";
import type { VerdictType } from "../types";

interface Props {
  verdict: VerdictType | string;
  size?: "sm" | "lg";
  deltaPct?: number | null;
}

const STAMP_MAP: Record<
  string,
  { label: string; tone: string; Icon: typeof BadgeCheck }
> = {
  GENUINE_DEEP_DEAL: { label: "SALE THẬT SÂU", tone: "tone-deep", Icon: BadgeCheck },
  GENUINE_MODEST_DEAL: { label: "SALE THẬT NHẸ", tone: "tone-modest", Icon: TrendingDown },
  FAKE_DISCOUNT_PUMP_AND_DROP: { label: "BƠM GIÁ ẢO", tone: "tone-fake", Icon: AlertOctagon },
  OVERPRICED_VS_HISTORY: { label: "ĐẮT HƠN THƯỜNG", tone: "tone-over", Icon: ArrowUpCircle },
  NO_REAL_DISCOUNT: { label: "BÌNH ỔN", tone: "tone-flat", Icon: MinusCircle },
  INSUFFICIENT_HISTORY: { label: "ĐANG TÍCH LŨY", tone: "tone-cold", Icon: Clock },
};

export function VerdictStamp({ verdict, size = "sm", deltaPct }: Props) {
  const meta = STAMP_MAP[verdict] ?? STAMP_MAP.INSUFFICIENT_HISTORY;
  const { Icon } = meta;
  const pctSuffix =
    deltaPct !== undefined &&
    deltaPct !== null &&
    (verdict === "GENUINE_DEEP_DEAL" || verdict === "GENUINE_MODEST_DEAL")
      ? ` ${deltaPct.toFixed(1)}%`
      : "";

  return (
    <span className={`press-stamp ${size} ${meta.tone}`}>
      <Icon size={size === "lg" ? 13 : 11} strokeWidth={1.75} aria-hidden="true" />
      <span>
        {meta.label}
        {pctSuffix}
      </span>
    </span>
  );
}
