import { Delta } from "@/components/data/delta";
import { LineKey } from "@/components/charts/chart-parts";
import { SERIES } from "@/components/charts/series";
import type { BacktestResult, Interval, StrategyMetrics } from "@/lib/data/schemas";
import { ciRange, DASH, num, pct, pp } from "@/lib/format";
import { cn } from "@/lib/utils";

type Key = keyof BacktestResult["delta"];

const ROWS: {
  key: Key;
  label: string;
  hint: string;
  value: (v: number | null) => string;
  delta: (v: number) => string;
  ciUnit?: string;
  ciFmt: (v: number) => string;
  /** lower is better */
  invert?: boolean;
  /** not defined for an index */
  benchNa?: boolean;
}[] = [
  { key: "annReturn", label: "Ann. return", hint: "Annualised, before transaction costs", value: (v) => pct(v, 1, true), delta: (v) => pp(v), ciFmt: (v) => num(v * 100, 1, true), ciUnit: "pp" },
  { key: "sharpe", label: "Sharpe", hint: "Annualised, rf = 0", value: (v) => num(v, 2), delta: (v) => num(v, 2, true), ciFmt: (v) => num(v, 2, true) },
  { key: "maxDrawdown", label: "Max drawdown", hint: "Shallower is better", value: (v) => pct(v, 1), delta: (v) => pp(v), ciFmt: (v) => num(v * 100, 1, true), ciUnit: "pp" },
  { key: "rankIc", label: "Rank IC", hint: "Spearman, score vs next return", value: (v) => num(v, 3), delta: (v) => num(v, 3, true), ciFmt: (v) => num(v, 3, true), benchNa: true },
  { key: "ndcg30", label: "NDCG@30", hint: "Ranking quality of the top 30", value: (v) => num(v, 3), delta: (v) => num(v, 3, true), ciFmt: (v) => num(v, 3, true), benchNa: true },
  { key: "turnover", label: "Turnover", hint: "Share of names replaced per rebalance; lower is cheaper", value: (v) => pct(v, 0), delta: (v) => pp(v, 0), ciFmt: (v) => num(v * 100, 0, true), ciUnit: "pp", invert: true, benchNa: true },
];

const excludesZero = (i: Interval) => i.lo > 0 || i.hi < 0;

/** Fixed-order metrics table; the Δ column is the news contribution with its 95% CI. */
export function MetricsTable({ bt }: { bt: BacktestResult }) {
  const m = bt.metrics;
  const cell = (s: StrategyMetrics, key: Key, fmt: (v: number | null) => string, na?: boolean) => {
    if (na) return <span className="text-subtle" title="Not defined for an index">n/a</span>;
    const v = s[key];
    return v == null ? <span aria-label="No data">{DASH}</span> : fmt(v);
  };

  return (
    <div className="relative -mx-1 overflow-x-auto px-1" tabIndex={0} role="region" aria-label="Metrics table, scrollable">
      <table className="w-full min-w-[400px] text-dense">
        <caption className="sr-only">Backtest metrics per strategy, and the news effect (Quant+NLP minus Quant-only) with 95% bootstrap confidence intervals</caption>
        <thead>
          <tr className="border-b border-border text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-2 text-left font-medium">Metric</th>
            {(["egx30", "quant", "news"] as const).map((k) => (
              <th key={k} scope="col" className="py-2 pl-2 text-right font-medium">
                <span className="inline-flex flex-col items-end gap-1">
                  <LineKey series={SERIES[k]} />
                  <span className="whitespace-nowrap">{k === "news" ? "Q+NLP" : SERIES[k].label}</span>
                </span>
              </th>
            ))}
            <th scope="col" className="w-[124px] py-2 pl-3 text-right font-medium text-foreground">
              News effect
            </th>
          </tr>
        </thead>
        <tbody>
          {ROWS.map((r) => {
            const d = bt.delta[r.key];
            const strong = excludesZero(d);
            return (
              <tr key={r.key} className="border-b border-border/60 align-top last:border-0">
                <th scope="row" className="py-2.5 pr-2 text-left font-medium text-text-2">
                  <span title={r.hint} className="whitespace-nowrap">{r.label}</span>
                </th>
                <td className="num py-2.5 pl-2 text-right text-muted-foreground">{cell(m.egx30, r.key, r.value, r.benchNa)}</td>
                <td className="num py-2.5 pl-2 text-right">{cell(m.quant, r.key, r.value)}</td>
                <td className="num py-2.5 pl-2 text-right">{cell(m.news, r.key, r.value)}</td>
                <td className={cn("py-2.5 pl-3 text-right", "bg-surface-2/60")}>
                  <Delta value={d.value} format={r.delta} invert={r.invert} className={cn("justify-end", strong && "font-semibold")} label={`${r.label} news effect`} />
                  <div className="num mt-0.5 text-[11px] leading-4 whitespace-nowrap text-muted-foreground">
                    {ciRange(d.lo, d.hi, r.ciFmt, r.ciUnit)}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
