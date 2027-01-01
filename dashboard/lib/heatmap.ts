/**
 * Weekly values for the volatility heatmap (15 companies x EGX week).
 *
 * - actual: standard deviation of the company's daily returns that week (from the API; the same for every model).
 * - predicted: the model's average rank over its prediction days in that week (1 = expected most volatile).
 * - error: the average distance between the model's rank and the actual rank, over the days in that week
 *   whose outcome is known (20 sessions later). Weeks without such days stay empty.
 */
import type { ModelHistory, WeeklyVolatility } from "@/lib/data/schemas";
import { bi } from "@/lib/bi";

export type HeatView = "actual" | "predicted" | "error";
export type HeatUnit = "pct" | "rank" | "places";

export function formatHeat(unit: HeatUnit, v: number): string {
  if (unit === "pct") return bi(`${(v * 100).toFixed(1)}%`, `\u2066${(v * 100).toFixed(1)}%\u2069`);
  if (unit === "rank") return v.toFixed(1);
  return bi(`${v.toFixed(1)} places`, `${v.toFixed(1)} مركز`);
}

export type HeatGrid = {
  tickers: string[];
  weeks: { start: string; end: string }[];
  /** [ticker][week] */
  values: (number | null)[][];
  /** [week] the model's last prediction day in that week, or null */
  lastDay: (string | null)[];
};

const DAY = 86_400_000;
export function weekEnd(start: string): string {
  return new Date(Date.parse(`${start}T00:00:00Z`) + 6 * DAY).toISOString().slice(0, 10);
}

function weekIndex(weeks: { start: string }[], date: string): number {
  for (let i = weeks.length - 1; i >= 0; i--) if (weeks[i].start <= date) return date <= weekEnd(weeks[i].start) ? i : -1;
  return -1;
}

export function actualGrid(weekly: WeeklyVolatility): HeatGrid {
  return {
    tickers: weekly.tickers,
    weeks: weekly.weeks.map((w) => ({ start: w.start, end: w.end })),
    values: weekly.tickers.map((_, t) => weekly.weeks.map((_, w) => weekly.values[w][t])),
    lastDay: weekly.weeks.map(() => null),
  };
}

/** Average of the model's per-day values in each week, for each company. */
function modelGrid(history: ModelHistory, weekly: WeeklyVolatility, pick: (day: ModelHistory["days"][number], i: number) => number | null): HeatGrid {
  const weeks = weekly.weeks.map((w) => ({ start: w.start, end: w.end }));
  const tickers = weekly.tickers;
  const col = new Map(history.tickers.map((t, i) => [t, i]));
  const sum = tickers.map(() => weeks.map(() => 0));
  const n = tickers.map(() => weeks.map(() => 0));
  const lastDay: (string | null)[] = weeks.map(() => null);
  for (const day of history.days) {
    const w = weekIndex(weeks, day.date);
    if (w < 0) continue;
    lastDay[w] = day.date;
    tickers.forEach((t, r) => {
      const i = col.get(t);
      if (i == null) return;
      const v = pick(day, i);
      if (v == null) return;
      sum[r][w] += v;
      n[r][w] += 1;
    });
  }
  return { tickers, weeks, lastDay, values: sum.map((row, r) => row.map((s, w) => (n[r][w] ? s / n[r][w] : null))) };
}

export function predictedGrid(history: ModelHistory, weekly: WeeklyVolatility): HeatGrid {
  return modelGrid(history, weekly, (d, i) => d.ranks[i]);
}

export function errorGrid(history: ModelHistory, weekly: WeeklyVolatility): HeatGrid {
  return modelGrid(history, weekly, (d, i) => (d.actual[i] == null ? null : Math.abs(d.ranks[i] - d.actual[i]!)));
}

/**
 * Five steps by quintile of the values shown (each colour holds about a fifth of the cells), so a few very
 * volatile weeks do not push every other cell into the lightest colour. Edges: min, 4 cut points, max.
 */
export function steps(values: (number | null)[][], count = 5): number[] {
  const all = values.flat().filter((v): v is number => v != null).sort((a, b) => a - b);
  if (!all.length) return [];
  const at = (q: number) => {
    const i = (all.length - 1) * q;
    const lo = Math.floor(i);
    return all[lo] + (all[Math.ceil(i)] - all[lo]) * (i - lo);
  };
  return Array.from({ length: count + 1 }, (_, i) => at(i / count));
}

/** Step 0..count-1 of a value (higher value, darker step). */
export function stepOf(v: number, edges: number[]): number {
  if (edges.length < 2) return 0;
  for (let i = 1; i < edges.length - 1; i++) if (v < edges[i]) return i - 1;
  return edges.length - 2;
}
