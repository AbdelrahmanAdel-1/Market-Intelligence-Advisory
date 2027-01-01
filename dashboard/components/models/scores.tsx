import type { ComparePeriod } from "@/lib/data/schemas";
import { date, pct } from "@/lib/format";
import { fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { MODELS, type ChallengerKey } from "@/lib/models";
import { cn } from "@/lib/utils";

export type PeriodMetric = NonNullable<ComparePeriod["metrics"][MetricId]>;

/** One period on one metric; NDCG@3 also has the fields every older run stored. */
export function periodMetric(p: ComparePeriod, m: MetricId): PeriodMetric | null {
  const v = p.metrics[m];
  if (v) return v;
  if (m !== "ndcg_3") return null;
  return { price: p.priceScore, news: p.newsScore, random: p.randomScore, difference: p.difference, low: p.low, high: p.high,
    daysBetter: p.daysBetter, daysSame: p.daysSame, daysWorse: p.daysWorse };
}

/**
 * Plain-language verdict for one period, from the 95% interval of the daily difference
 * (compared model minus price). For rank error a positive difference means worse.
 */
export function verdict(v: PeriodMetric, m: MetricId, challenger: ChallengerKey = "sentiment"): { text: string; better: "price" | "challenger" | null } {
  const challengerBetter = METRICS[m].lowerIsBetter ? v.high < 0 : v.low > 0;
  const priceBetter = METRICS[m].lowerIsBetter ? v.low > 0 : v.high < 0;
  if (priceBetter) return { text: `Model ${MODELS.price.letter} (${MODELS.price.label.toLowerCase()}) ranked better`, better: "price" };
  if (challengerBetter) return { text: `Model ${MODELS[challenger].letter} (${MODELS[challenger].label.toLowerCase()}) ranked better`, better: "challenger" };
  return { text: "No clear difference", better: null };
}

export function CompareScores({ periods, metric, challenger = "sentiment" }: { periods: ComparePeriod[]; metric: MetricId; challenger?: ChallengerKey }) {
  return (
    <div className="grid gap-4 main-md:grid-cols-2">
      {periods.map((p) => {
        const v = periodMetric(p, metric);
        if (!v) return null;
        const out = verdict(v, metric, challenger);
        return (
          <div key={p.key} className="grid gap-3 rounded-lg border border-border p-4">
            <div>
              <h3 className="text-dense font-semibold text-foreground">{p.label}</h3>
              <p className="text-caption text-muted-foreground">{date(p.first)} to {date(p.last)} · {p.dates} days</p>
            </div>
            <p className="text-[15px] font-semibold text-foreground">{out.text}</p>
            <dl className="grid grid-cols-2 gap-2">
              {(["price", "challenger"] as const).map((k) => (
                <div key={k} className={cn("rounded-md px-3 py-2", out.better === k ? "bg-surface-2 ring-1 ring-[var(--series-news)]" : "bg-surface-2")}>
                  <dt className="text-caption text-muted-foreground">{MODELS[k === "price" ? "price" : challenger].label}</dt>
                  <dd className="num text-[18px] font-semibold text-foreground">{fmtMetric(metric, k === "price" ? v.price : v.news)}<span className="text-caption font-normal text-muted-foreground">{metricUnit(metric)}</span></dd>
                </div>
              ))}
            </dl>
            <p className="text-caption text-muted-foreground">
              Difference {fmtMetric(metric, v.difference, true)}, 95% range {fmtMetric(metric, v.low, true)} to {fmtMetric(metric, v.high, true)}.
              A random order scores {fmtMetric(metric, v.random)}{metricUnit(metric)}.
            </p>
            <DayBar better={v.daysBetter} same={v.daysSame} worse={v.daysWorse} label={MODELS[challenger].label} />
          </div>
        );
      })}
    </div>
  );
}

function DayBar({ better, same, worse, label }: { better: number; same: number; worse: number; label: string }) {
  const s = label.toLowerCase();
  const parts = [
    { key: "better", label: `${s} better`, value: better, color: "var(--series-news)" },
    { key: "same", label: "same", value: same, color: "var(--surface-3)" },
    { key: "worse", label: `${s} worse`, value: worse, color: "var(--series-bench)" },
  ];
  return (
    <div className="grid gap-1.5">
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={parts.map((x) => `${pct(x.value, 0)} of days ${x.label}`).join(", ")}>
        {parts.map((x) => x.value > 0 && <div key={x.key} style={{ width: `${x.value * 100}%`, background: x.color }} />)}
      </div>
      <p className="flex flex-wrap gap-x-3 text-caption text-muted-foreground">
        {parts.map((x) => (
          <span key={x.key} className="inline-flex items-center gap-1">
            <span aria-hidden className="inline-block size-2 rounded-[2px]" style={{ background: x.color }} />
            {pct(x.value, 0)} of days {x.label}
          </span>
        ))}
      </p>
    </div>
  );
}
