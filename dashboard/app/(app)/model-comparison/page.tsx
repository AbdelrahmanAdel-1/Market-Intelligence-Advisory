import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Segmented } from "@/components/data/segmented";
import { PanelSkeleton } from "@/components/data/states";
import { InputChips, ModelCard, ModelIcon } from "@/components/models/model-parts";
import { BaselineSection, baselineVerdict, lowerUnderEveryMethod } from "@/components/models/baseline";
import { AverageChart, ScoreChart } from "@/components/models/score-chart";
import { CompareScores, periodMetric, verdict, type PeriodMetric } from "@/components/models/scores";
import { MetricSelect } from "@/components/data/metric-select";
import { InShort, More } from "@/components/news-analysis/ux";
import { Limits } from "@/components/models/limits";
import { AblationRun } from "@/components/news-analysis/value";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getBaseline, getModelCompare, getNewsValue } from "@/lib/data";
import type { ModelCompare } from "@/lib/data";
import { date, int, pct } from "@/lib/format";
import { compareMetric, DEFAULT_METRIC, fmtMetric, METRICS, metricFromParam, metricParam, metricUnit, type MetricId } from "@/lib/metrics";
import { CHALLENGERS, challengerFromParam, MODEL_ORDER, MODELS, MODEL_PARAM, noEvidence, unseenNote, type ChallengerKey, type ModelKey } from "@/lib/models";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("comparison.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;

export default async function ModelComparisonPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("comparison.title")}
        description={tp("comparison.description")}
      />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <Comparison searchParams={searchParams} />
      </Suspense>
    </>
  );
}

/** Each tested model's scores against the price model on one period and metric. */
function scoresOf(c: ModelCompare | null, key: "final_test" | "development", metric: MetricId): PeriodMetric | null {
  const p = c?.periods.find((x) => x.key === key);
  return p ? periodMetric(p, metric) : null;
}

async function Comparison({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const [results, value, baselineResult] = await Promise.all([Promise.all(CHALLENGERS.map((k) => getModelCompare(k))), getNewsValue(), getBaseline()]);
  const baseline = baselineResult.ok ? baselineResult.data : null;
  const all = Object.fromEntries(CHALLENGERS.map((k, i) => [k, results[i].ok ? results[i].data : null])) as Record<ChallengerKey, ModelCompare | null>;
  const vs = challengerFromParam(params.vs);
  const chosen = results[CHALLENGERS.indexOf(vs)];
  if (!chosen.ok) return <RiskUnavailable problem={chosen.problem} />;

  const metric = metricFromParam(params.metric);
  const info = METRICS[metric];
  const { periods, daily, features, dates } = chosen.data;
  const unseenPeriod = periods.find((p) => p.key === "final_test");
  const devPeriod = periods.find((p) => p.key === "development");
  const unseen = scoresOf(chosen.data, "final_test", metric);
  const dev = scoresOf(chosen.data, "development", metric);

  // The line-up: every model's unseen score. The price model's comes with any comparison (same rows).
  const unseenOf = Object.fromEntries(CHALLENGERS.map((k) => [k, scoresOf(all[k], "final_test", metric)])) as Record<ChallengerKey, PeriodMetric | null>;
  const priceUnseen = unseen?.price ?? null;
  const scores: Record<ModelKey, number | null> = { price: priceUnseen, sentiment: unseenOf.sentiment?.news ?? null, analysis: unseenOf.analysis?.news ?? null, newsOnly: unseenOf.newsOnly?.news ?? null };
  const known = MODEL_ORDER.filter((k) => scores[k] != null);
  const best = known.length ? known.reduce((a, b) => (compareMetric(metric, scores[a]!, scores[b]!) >= 0 ? a : b)) : null;
  const beatPrice = CHALLENGERS.filter((k) => unseenOf[k] && verdict(unseenOf[k]!, metric, k).better === "challenger");
  // Stated as lower only when every bootstrap setting agrees (NDCG@3, the measure fixed in advance).
  const lowerEverywhere = lowerUnderEveryMethod(baseline).filter((k): k is ChallengerKey => (CHALLENGERS as readonly string[]).includes(k));
  const baselineOf = (key: "development" | "final_test") => baseline?.periods.find((p) => p.key === key)?.metrics[metric] ?? null;

  const ranker = value.ok ? value.data.ablation.runs.find((r) => r.key === "ridge20") : undefined;
  // The chosen metric, day by day, in the shape the charts take; older runs only have NDCG@3.
  const series = daily.flatMap((d) => {
    const v = d.scores[metric] ?? (metric === "ndcg_3" ? ([d.price, d.news] as const) : null);
    return v ? [{ date: d.date, period: d.period, price: v[0], news: v[1] }] : [];
  });
  // Full names ("model A (price)") in sentences; `cap` for a sentence start.
  const P = MODELS.price.name, S = MODELS[vs].name;
  const cap = (x: string) => x.charAt(0).toUpperCase() + x.slice(1);
  const lower = (x: string) => x.charAt(0).toLowerCase() + x.slice(1);
  const f = (v: number | null | undefined) => `${fmtMetric(metric, v)}${metricUnit(metric)}`;
  const keep = metricParam(metric);
  const rankingHref = (k: ModelKey) => {
    const q = new URLSearchParams({ ...(MODEL_PARAM[k] ? { model: MODEL_PARAM[k]! } : {}), ...keep }).toString();
    return q ? `/risk-ranking?${q}` : "/risk-ranking";
  };
  const vsHref = (k: ChallengerKey) => {
    const q = new URLSearchParams({ ...(k === "sentiment" ? {} : { vs: MODEL_PARAM[k]! }), ...keep }).toString();
    return q ? `/model-comparison?${q}#compare` : "/model-comparison#compare";
  };
  const tableRows = series.map((d) => {
    const c = compareMetric(metric, d.price, d.news);
    return [date(d.date), d.period === "final_test" ? "Unseen test" : "Development", fmtMetric(metric, d.price), fmtMetric(metric, d.news), c > 0 ? cap(P) : c < 0 ? cap(S) : "Same"];
  });
  const names = (ks: ChallengerKey[]) => {
    const n = ks.map((k) => `${MODELS[k].name}`);
    return n.length > 1 ? `${n.slice(0, -1).join(", ")} and ${n.at(-1)}` : (n[0] ?? "");
  };

  return (
    <div className="grid gap-6">
      <MetricSelect value={metric} />

      <section aria-labelledby="lineup" className="grid gap-3">
        <h2 id="lineup" className="text-[15px] leading-6 font-semibold text-foreground">The models</h2>
        <div className="grid gap-4 main-sm:grid-cols-2 main-xl:grid-cols-4">
          {MODEL_ORDER.map((k) => (
            <ModelCard key={k} model={k} metric={metric} score={scores[k]} best={best === k} href={rankingHref(k)} />
          ))}
        </div>
        <p className="text-caption text-muted-foreground">
          {info.name} on the {unseenPeriod?.dates ?? ""} unseen days{unseen ? <>; a random order scores {f(unseen.random)}</> : null}{info.lowerIsBetter ? ", and lower is better" : ""}. Click a model to see its ranking.
        </p>
      </section>

      {unseen && unseenPeriod && (
        <InShort
          items={[
            <>
              {best === "price" ? "Prices alone rank best" : `${cap(MODELS[best ?? "price"].name)} ranks best`} on {info.name.toLowerCase()}: {P} scores {f(priceUnseen)} on {unseenPeriod.dates} unseen days.
            </>,
            beatPrice.length ? (
              <>{names(beatPrice)} beat{beatPrice.length === 1 ? "s" : ""} {P} by more than chance on these days.</>
            ) : (
              <>
                Adding news: {noEvidence()}. No news model scores above {P} on the unseen days
                {metric === DEFAULT_METRIC && lowerEverywhere.length ? <>; {names(lowerEverywhere)} {lowerEverywhere.length === 1 ? "scores" : "score"} lower under every bootstrap setting in the interval check below</> : null}.
              </>
            ),
            metric === DEFAULT_METRIC ? (
              <>{METRICS[DEFAULT_METRIC].label} is the measure fixed in advance to decide between the models. A news model is adopted only if its 95% range of the daily gain stays above zero.</>
            ) : (
              <>The decision rule was fixed in advance on {METRICS[DEFAULT_METRIC].label}; {info.label} is shown to check that the answer holds on another measure.</>
            ),
            ...(baselineOf("final_test")
              ? [<>{cap(P)} scores {f(baselineOf("final_test")!.price)} against {f(baselineOf("final_test")!.baseline)} for a naive rule that ranks by the last 20 sessions&apos; volatility: {lower(baselineVerdict(baselineOf("final_test")!, metric))}.</>]
              : []),
          ]}
          note={unseenNote()}
        />
      )}

      <Panel
        id="all-models"
        title="All four models at a glance"
        description={`Each news model against ${P}, on the same days and the same ${info.name}. A difference counts only when its 95% range stays on one side of zero.`}
        provenance={{ kind: "real", note: "Real walk-forward results for all four models, scored the same way on the same days.", sources: ["PostgreSQL: model_runs, predictions"] }}
        footnote={`The simple rule ranks companies by how much they moved recently; it is a reference, not a model. ${unseenNote()}`}
      >
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="All four models at a glance">
          <table className="w-full min-w-[760px] border-collapse text-body">
            <caption className="sr-only">{`${info.name} of every model on the development and unseen days, with the verdict against the price model`}</caption>
            <thead className="border-b border-border text-left text-caption text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Model</th>
                <th scope="col" className="px-3 py-2 font-medium">Learns from</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Development</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Unseen test</th>
                <th scope="col" className="px-3 py-2 font-medium">Against model {MODELS.price.letter} (unseen)</th>
              </tr>
            </thead>
            <tbody>
              {MODEL_ORDER.map((k) => {
                const c = k === "price" ? null : all[k];
                const d = k === "price" ? dev?.price : scoresOf(c, "development", metric)?.news;
                const u = k === "price" ? priceUnseen : unseenOf[k]?.news;
                const v = k === "price" ? null : unseenOf[k];
                return (
                  <tr key={k} className="border-b border-border last:border-0">
                    <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">
                      <span className="inline-flex items-center gap-2"><ModelIcon model={k} />{MODELS[k].label}</span>
                      <span className="block text-caption font-normal text-muted-foreground">{MODELS[k].question}</span>
                    </th>
                    <td className="px-3 py-2.5"><InputChips inputs={MODELS[k].inputs} /></td>
                    <td className="num px-3 py-2.5 text-right">{f(d)}</td>
                    <td className="num px-3 py-2.5 text-right font-semibold text-foreground">{f(u)}</td>
                    <td className="px-3 py-2.5 text-dense">
                      {k === "price" ? <span className="text-muted-foreground">The reference, in use</span> : v ? (
                        <>
                          <span className="font-medium text-foreground">{verdict(v, metric, k).text}</span>
                          <span className="block text-caption text-muted-foreground">Difference {fmtMetric(metric, v.difference, true)}, 95% range {fmtMetric(metric, v.low, true)} to {fmtMetric(metric, v.high, true)}</span>
                        </>
                      ) : <span className="text-muted-foreground">Not loaded</span>}
                    </td>
                  </tr>
                );
              })}
              {baseline && (
                <tr className="border-t-2 border-border">
                  <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">
                    Simple rule
                    <span className="block text-caption font-normal text-muted-foreground">A reference rule, not a model: recent volatility persists</span>
                  </th>
                  <td className="px-3 py-2.5 text-dense text-muted-foreground">Last 20 sessions&apos; volatility only</td>
                  <td className="num px-3 py-2.5 text-right">{f(baselineOf("development")?.baseline)}</td>
                  <td className="num px-3 py-2.5 text-right font-semibold text-foreground">{f(baselineOf("final_test")?.baseline)}</td>
                  <td className="px-3 py-2.5 text-dense">
                    {baselineOf("final_test") ? (
                      <>
                        <span className="font-medium text-foreground">{baselineVerdict(baselineOf("final_test")!, metric)}</span>
                        <span className="block text-caption text-muted-foreground">{cap(P)} minus baseline {fmtMetric(metric, baselineOf("final_test")!.difference, true)}, 95% range {fmtMetric(metric, baselineOf("final_test")!.low, true)} to {fmtMetric(metric, baselineOf("final_test")!.high, true)}</span>
                      </>
                    ) : <span className="text-muted-foreground">Not loaded</span>}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>

      {baseline ? (
        <Panel
          id="baseline"
          title="Against a simple rule"
          description={`Does ${P} beat simply assuming that recent volatility persists? Same 15 companies, same days, same actual ranks.`}
          provenance={baselineResult.ok ? baselineResult.provenance : undefined}
        >
          <BaselineSection baseline={baseline} metric={metric} />
        </Panel>
      ) : null}

      <section id="compare" aria-labelledby="compare-title" className="grid scroll-mt-20 gap-3">
        <h2 id="compare-title" className="text-[15px] leading-6 font-semibold text-foreground">Compare {P} with</h2>
        <Segmented
          label="Choose the model to compare with model A (price)"
          value={vs}
          className="grid grid-cols-1 main-sm:w-full main-sm:grid-cols-3"
          options={CHALLENGERS.map((k) => ({ value: k, label: MODELS[k].label, hint: MODELS[k].question, href: vsHref(k), icon: <ModelIcon model={k} /> }))}
        />
        {unseen && dev && (
          <p className="text-dense text-text-2">
            On this measure {S} did better on {pct(unseen.daysBetter, 0)} of unseen days, worse on {pct(unseen.daysWorse, 0)}, and the same on {pct(unseen.daysSame, 0)}
            {" "}(development: {pct(dev.daysBetter, 0)} better, {pct(dev.daysWorse, 0)} worse).
          </p>
        )}
      </section>

      <ChartPanel
        id="overall-score"
        title={`${info.name}, day after day`}
        description="Each point is the model's average over every day so far. Where each line ends is its final result for that period."
        provenance={chosen.provenance}
        table={<DataTable caption={`Daily ${info.name} of both models`} head={["Day", "Period", cap(P), cap(S)]} rows={tableRows.map((r) => r.slice(0, 4))} />}
      >
        <AverageChart daily={series} metric={metric} label={cap(S)} />
      </ChartPanel>

      <ChartPanel
        id="day-by-day"
        title="Day by day: which model ranked better?"
        description={`Each day, both models ranked the same 15 companies. Here is who did better on ${info.name.toLowerCase()}.${unseen && unseen.daysSame > 0.4 ? " On many days the two orders scored the same and tied." : ""}`}
        provenance={chosen.provenance}
        table={<DataTable caption={`Daily ${info.name} of both models`} head={["Day", "Period", cap(P), cap(S), "Better that day"]} rows={tableRows} />}
      >
        <ScoreChart daily={series} metric={metric} label={cap(S)} />
      </ChartPanel>

      <Panel
        id="head-to-head"
        title="Head to head"
        description="The design was fixed on the development days; the unseen days were scored once, afterwards. A difference counts only when its 95% range stays on one side of zero."
        provenance={chosen.provenance}
        footnote={`${unseenNote()} ${cap(S)} ${vs === "newsOnly" ? "learns from news only, no prices," : "learns from past prices plus"} ${features.length} news measures: ${features.join(", ").toLowerCase()}. ${int(dates.length)} days in all. No model is a trading signal.`}
      >
        <CompareScores periods={periods} metric={metric} challenger={vs} />
        {devPeriod && unseenPeriod && (
          <p className="mt-3 text-caption text-muted-foreground">
            Development {date(devPeriod.first)} to {date(devPeriod.last)}; unseen test {date(unseenPeriod.first)} to {date(unseenPeriod.last)}.
          </p>
        )}
      </Panel>

      {ranker && (
        <Panel
          id="versions"
          title="Lighter versions we also tried"
          description={`Instead of all six tone measures at once, adding them one by one, scored on ${METRICS[DEFAULT_METRIC].label}. None beat ${MODELS.price.name} by the rule fixed in advance.`}
          provenance={{ kind: "real", note: "Real walk-forward experiments, read from their saved summaries.", sources: ["data/processed/ranking/*/summary.json"] }}
        >
          <More label="Show the versions, M0 to M6">
            <AblationRun run={ranker} />
          </More>
        </Panel>
      )}

      <Limits />
    </div>
  );
}
