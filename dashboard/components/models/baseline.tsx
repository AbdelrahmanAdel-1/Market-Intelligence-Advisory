import { More } from "@/components/news-analysis/ux";
import type { Baseline } from "@/lib/data/schemas";
import { date, int, num } from "@/lib/format";
import { fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { MODELS, UNSEEN_NOTE } from "@/lib/models";

type BaselineMetric = Baseline["periods"][number]["metrics"][string];

/** Price model minus baseline on one metric: who ranked better, by the 95% range. */
export function baselineVerdict(m: BaselineMetric, metric: MetricId): string {
  const lower = METRICS[metric].lowerIsBetter;
  const priceBetter = lower ? m.high < 0 : m.low > 0;
  const baselineBetter = lower ? m.low > 0 : m.high < 0;
  if (priceBetter) return `Model ${MODELS.price.letter} (${MODELS.price.label.toLowerCase()}) ranked better`;
  if (baselineBetter) return "The baseline ranked better";
  return "No clear difference";
}

/** Every interval of the sensitivity table, read the same way: does the 95% range exclude zero? */
function side([low, high]: [number, number]): string {
  return low > 0 ? "above zero" : high < 0 ? "below zero" : "includes zero";
}

/**
 * The naive baseline (rank by the last 20 sessions' volatility) against the price model, on the
 * same days and actual ranks, plus the interval sensitivity table in a collapsed section.
 */
export function BaselineSection({ baseline, metric }: { baseline: Baseline; metric: MetricId }) {
  const info = METRICS[metric];
  const P = MODELS.price.label;
  const f = (v: number | null | undefined, sign = false) => `${fmtMetric(metric, v, sign)}${sign ? "" : metricUnit(metric)}`;
  const methods = baseline.methods;
  return (
    <div className="grid gap-5">
      <p className="max-w-[80ch] text-dense text-text-2">
        <span className="font-medium text-foreground">Rule, fixed before testing:</span> {baseline.rule} Highest volatility ranks first. It needs no training, so any model worth using should beat it.
      </p>

      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Price model against the naive baseline">
        <table className="w-full min-w-[640px] border-collapse text-body">
          <caption className="sr-only">{`${info.name} of the naive baseline and the price model, with the difference and its 95% range`}</caption>
          <thead className="border-b border-border text-left text-caption text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">Period</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Baseline</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">{P}</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Random order</th>
              <th scope="col" className="px-3 py-2 font-medium">{P} minus baseline (95% range)</th>
            </tr>
          </thead>
          <tbody>
            {baseline.periods.map((p) => {
              const m = p.metrics[metric];
              if (!m) return null;
              return (
                <tr key={p.key} className="border-b border-border last:border-0">
                  <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">
                    {p.label}
                    <span className="block text-caption font-normal text-muted-foreground">
                      {int(p.dates)} days, {date(p.first)} to {date(p.last)}
                    </span>
                  </th>
                  <td className="num px-3 py-2.5 text-right">{f(m.baseline)}</td>
                  <td className="num px-3 py-2.5 text-right font-semibold text-foreground">{f(m.price)}</td>
                  <td className="num px-3 py-2.5 text-right text-muted-foreground">{f(m.random)}</td>
                  <td className="px-3 py-2.5 text-dense">
                    <span className="font-medium text-foreground">{baselineVerdict(m, metric)}</span>
                    <span className="num block text-caption text-muted-foreground">
                      {f(m.difference, true)}, from {f(m.low, true)} to {f(m.high, true)}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-caption text-muted-foreground">{UNSEEN_NOTE}</p>

      <More label="Show how the intervals change with the bootstrap settings">
        <p className="mb-3 max-w-[80ch] text-dense text-text-2">
          The main method resamples blocks of {baseline.horizonSessions} consecutive days, the length of the target, wrapping from the last day back to the first ({int(baseline.samples)} draws). The same
          differences with 10- and 30-day blocks, and with 20-day blocks that never wrap around, are shown here. Every result is listed; none was picked. Top-3 ranking score (NDCG@3), the measure fixed in
          advance, to three decimals so that a range ending just below zero reads as such.
        </p>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Interval sensitivity table">
          <table className="w-full min-w-[880px] border-collapse text-dense">
            <caption className="sr-only">95% ranges of each NDCG@3 difference under four bootstrap settings</caption>
            <thead className="border-b border-border text-left text-caption text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Comparison</th>
                <th scope="col" className="px-3 py-2 font-medium">Period</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Difference</th>
                {methods.map((m) => (
                  <th key={m.key} scope="col" className="px-3 py-2 font-medium">
                    {m.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {baseline.sensitivity.map((r) => (
                <tr key={`${r.comparison}-${r.period}`} className="border-b border-border last:border-0">
                  <th scope="row" className="px-3 py-2 text-left font-medium text-foreground">{r.label}</th>
                  <td className="px-3 py-2 text-muted-foreground">
                    {r.periodLabel}, {int(r.days)} days
                  </td>
                  <td className="num px-3 py-2 text-right font-semibold text-foreground">{num(r.mean, 3, true)}</td>
                  {methods.map((m) => {
                    const ci = r.intervals[m.key];
                    return (
                      <td key={m.key} className="num px-3 py-2">
                        {ci ? (
                          <>
                            {num(ci[0], 3, true)} to {num(ci[1], 3, true)}
                            <span className="block text-caption text-muted-foreground">{side(ci)}</span>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-caption text-muted-foreground">
          Differences are the first model minus the second, per day, then averaged. {UNSEEN_NOTE}
        </p>
      </More>
    </div>
  );
}

/** The news models whose NDCG@3 difference against the price model is below zero on the unseen days under every bootstrap setting. */
export function lowerUnderEveryMethod(baseline: Baseline | null): string[] {
  if (!baseline) return [];
  return baseline.sensitivity
    .filter((r) => r.period === "final_test" && r.comparison.endsWith("_vs_price"))
    .filter((r) => baseline.methods.every((m) => (r.intervals[m.key]?.[1] ?? 0) < 0))
    .map((r) => r.comparison.replace("_vs_price", ""));
}
