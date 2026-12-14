/**
 * Series roles (design-spec §0 and §5): indigo = news, amber = price, dashed grey = market.
 * Colors are CSS variables, so light/dark come from the validated tokens in globals.css.
 */
import { STRATEGY_LABEL } from "@/lib/labels";

export type StrategyKey = "egx30" | "quant" | "news";

export interface SeriesStyle {
  key: StrategyKey;
  label: string;
  color: string;
  dash?: string;
}

export const SERIES: Record<StrategyKey, SeriesStyle> = {
  news: { key: "news", label: STRATEGY_LABEL.news, color: "var(--series-news)" },
  quant: { key: "quant", label: STRATEGY_LABEL.quant, color: "var(--series-price)" },
  egx30: { key: "egx30", label: STRATEGY_LABEL.egx30, color: "var(--series-bench)", dash: "4 3" },
};

/** Legend / tooltip order: the story first (news), then the baseline, then the market. */
export const SERIES_ORDER: StrategyKey[] = ["news", "quant", "egx30"];

export const AXIS = {
  stroke: "var(--grid)",
  tick: { fill: "var(--axis)", fontSize: 12 },
} as const;

/** Round axis ticks covering [min, max] (always includes 0 when in range). */
export function niceTicks(min: number, max: number, target = 5): number[] {
  const span = max - min || Math.abs(max) || 1;
  const raw = span / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Math.round(t / step) * step);
  return ticks;
}

/** "2023-06-04" → UTC ms (numeric time axis). */
export const toTime = (iso: string) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
export const fromTime = (t: number) => new Date(t).toISOString().slice(0, 10);
