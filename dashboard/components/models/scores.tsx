import type { ComparePeriod } from "@/lib/data/schemas";
import { date, pct } from "@/lib/format";
import { fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { MODELS, PERIOD_LABEL, type ChallengerKey } from "@/lib/models";
import { bi } from "@/lib/bi";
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
  const won = (k: "price" | ChallengerKey) => bi(`Model ${MODELS[k].letter} (${MODELS[k].label.toLowerCase()}) ranked better`, `رتّب النموذج ${MODELS[k].letter} (${MODELS[k].label}) أفضل`);
  if (priceBetter) return { text: won("price"), better: "price" };
  if (challengerBetter) return { text: won(challenger), better: "challenger" };
  return { text: bi("No clear difference", "لا فرق واضح"), better: null };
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
              <h3 className="text-dense font-semibold text-foreground">{p.key in PERIOD_LABEL ? PERIOD_LABEL[p.key as keyof typeof PERIOD_LABEL] : p.label}</h3>
              <p className="text-caption text-muted-foreground">{bi(`${date(p.first)} to ${date(p.last)} · ${p.dates} days`, `${date(p.first)} إلى ${date(p.last)} · ${p.dates} يوم`)}</p>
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
              {bi(
                `Difference ${fmtMetric(metric, v.difference, true)}, 95% range ${fmtMetric(metric, v.low, true)} to ${fmtMetric(metric, v.high, true)}. A random order scores ${fmtMetric(metric, v.random)}${metricUnit(metric)}.`,
                `الفرق ${fmtMetric(metric, v.difference, true)}، والنطاق المرجّح (95%) من ${fmtMetric(metric, v.low, true)} إلى ${fmtMetric(metric, v.high, true)}. الترتيب العشوائي يحصل على ${fmtMetric(metric, v.random)}${metricUnit(metric)}.`,
              )}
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
    { key: "better", label: bi(`${s} better`, `${label} أفضل`), value: better, color: "var(--series-news)" },
    { key: "same", label: bi("same", "متساويان"), value: same, color: "var(--surface-3)" },
    { key: "worse", label: bi(`${s} worse`, `${label} أسوأ`), value: worse, color: "var(--series-bench)" },
  ];
  const ofDays = (v: number, l: string) => bi(`${pct(v, 0)} of days ${l}`, `${pct(v, 0)} من الأيام: ${l}`);
  return (
    <div className="grid gap-1.5">
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={parts.map((x) => ofDays(x.value, x.label)).join(bi(", ", "، "))}>
        {parts.map((x) => x.value > 0 && <div key={x.key} style={{ width: `${x.value * 100}%`, background: x.color }} />)}
      </div>
      <p className="flex flex-wrap gap-x-3 text-caption text-muted-foreground">
        {parts.map((x) => (
          <span key={x.key} className="inline-flex items-center gap-1">
            <span aria-hidden className="inline-block size-2 rounded-[2px]" style={{ background: x.color }} />
            {ofDays(x.value, x.label)}
          </span>
        ))}
      </p>
    </div>
  );
}
