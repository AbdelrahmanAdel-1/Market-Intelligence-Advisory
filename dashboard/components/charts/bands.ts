import type { BacktestResult } from "@/lib/data/schemas";
import type { Band } from "@/components/model-comparison/performance-charts";

/** Fold bands for the time charts: alternate shading, labelled. */
export function bandsOf(bt: BacktestResult): Band[] {
  const end = bt.curve.at(-1)?.date ?? bt.rebalances.at(-1)?.date ?? "";
  if (bt.period === "train") return [{ from: bt.rebalances[0].date, to: end, label: "Training (in-sample)", shaded: false }];
  const folds = [...new Set(bt.rebalances.map((r) => r.fold))];
  return folds.map((f, i) => {
    const first = bt.rebalances.find((r) => r.fold === f)!.date;
    const next = bt.rebalances.find((r) => r.fold === folds[i + 1])?.date ?? end;
    return { from: first, to: next, label: `Fold ${f}`, shaded: i % 2 === 1 };
  });
}
