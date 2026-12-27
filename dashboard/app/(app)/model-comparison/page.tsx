import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight, Hourglass } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { InputChips, ModelCard } from "@/components/models/model-parts";
import { AverageChart, ScoreChart } from "@/components/models/score-chart";
import { CompareScores, periodMetric } from "@/components/models/scores";
import { MetricSelect } from "@/components/data/metric-select";
import { InShort, More } from "@/components/news-analysis/ux";
import { AblationRun } from "@/components/news-analysis/value";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getModelCompare, getNewsValue } from "@/lib/data";
import { date, int, pct } from "@/lib/format";
import { compareMetric, DEFAULT_METRIC, fmtMetric, METRICS, metricFromParam, metricParam, metricUnit } from "@/lib/metrics";
import { MODEL_ORDER, MODELS, MODEL_PARAM, type ModelKey } from "@/lib/models";

export const metadata: Metadata = { title: "Model comparison" };

type SearchParams = Record<string, string | string[] | undefined>;

export default function ModelComparisonPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Model comparison"
        description="Which model ranks risk best? Every model ranks the same 15 companies on the same days; only what it learns from changes."
      />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <Comparison searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Comparison({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const [params, compare, value] = await Promise.all([searchParams, getModelCompare(), getNewsValue()]);
  if (!compare.ok) return <RiskUnavailable problem={compare.problem} />;
  const metric = metricFromParam(params.metric);
  const info = METRICS[metric];
  const { periods, daily, features, dates } = compare.data;
  const unseenPeriod = periods.find((p) => p.key === "final_test");
  const devPeriod = periods.find((p) => p.key === "development");
  const unseen = unseenPeriod ? periodMetric(unseenPeriod, metric) : null;
  const dev = devPeriod ? periodMetric(devPeriod, metric) : null;
  const scores = { price: unseen?.price ?? null, sentiment: unseen?.news ?? null, analysis: null, newsOnly: null };
  const best = unseen ? (compareMetric(metric, unseen.price, unseen.news) >= 0 ? "price" : "sentiment") : null;
  const ranker = value.ok ? value.data.ablation.runs.find((r) => r.key === "ridge20") : undefined;
  // The chosen metric, day by day, in the shape the charts take; older runs only have NDCG@3.
  const series = daily.flatMap((d) => {
    const v = d.scores[metric] ?? (metric === "ndcg_3" ? ([d.price, d.news] as const) : null);
    return v ? [{ date: d.date, period: d.period, price: v[0], news: v[1] }] : [];
  });
  const P = MODELS.price.label, S = MODELS.sentiment.label;
  const f = (v: number | null | undefined) => `${fmtMetric(metric, v)}${metricUnit(metric)}`;
  const keep = metricParam(metric);
  const rankingHref = (k: ModelKey) => {
    const q = new URLSearchParams({ ...(MODEL_PARAM[k] ? { model: MODEL_PARAM[k]! } : {}), ...keep }).toString();
    return q ? `/risk-ranking?${q}` : "/risk-ranking";
  };
  const tableRows = series.map((d) => {
    const c = compareMetric(metric, d.price, d.news);
    return [date(d.date), d.period === "final_test" ? "Unseen test" : "Development", fmtMetric(metric, d.price), fmtMetric(metric, d.news), c > 0 ? P : c < 0 ? S : "Same"];
  });

  return (
    <div className="grid gap-6">
      <MetricSelect value={metric} />

      <section aria-labelledby="lineup" className="grid gap-3">
        <h2 id="lineup" className="text-caption font-semibold tracking-wide text-muted-foreground uppercase">The models</h2>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {MODEL_ORDER.map((k) => (
            <ModelCard key={k} model={k} metric={metric} score={scores[k]} best={best === k} href={rankingHref(k)} />
          ))}
        </div>
        <p className="text-caption text-muted-foreground">
          {info.name} on the {unseenPeriod?.dates ?? ""} unseen days{unseen ? <>; a random order scores {f(unseen.random)}</> : null}{info.lowerIsBetter ? ", and lower is better" : ""}. Click a model to see its ranking.
        </p>
      </section>

      {unseen && dev && unseenPeriod && devPeriod && (
        <InShort
          items={[
            <>
              {best === "price" ? "Prices alone rank best" : `Adding news tone ranks best`} on {info.name.toLowerCase()}: {f(unseen.price)} for the {P.toLowerCase()} against {f(unseen.news)} for the {S.toLowerCase()} on {unseenPeriod.dates} unseen days.
            </>,
            <>
              On this measure the {S.toLowerCase()} did better on {pct(unseen.daysBetter, 0)} of unseen days, worse on {pct(unseen.daysWorse, 0)}, and the same on {pct(unseen.daysSame, 0)}
              {" "}(development: {pct(dev.daysBetter, 0)} better, {pct(dev.daysWorse, 0)} worse).
            </>,
            metric === DEFAULT_METRIC ? (
              <>{METRICS[DEFAULT_METRIC].label} is the measure fixed in advance to decide between the models. The two LLM models will be scored the same way once the news events are processed.</>
            ) : (
              <>The decision rule was fixed in advance on {METRICS[DEFAULT_METRIC].label}; {info.label} is shown to check that the answer holds on another measure.</>
            ),
          ]}
        />
      )}

      <ChartPanel
        id="overall-score"
        title={`${info.name}, day after day`}
        description="Each point is the model's average over every day so far. Where each line ends is its final result for that period."
        provenance={compare.provenance}
        table={<DataTable caption={`Daily ${info.name} of both models`} head={["Day", "Period", P, S]} rows={tableRows.map((r) => r.slice(0, 4))} />}
      >
        <AverageChart daily={series} metric={metric} />
      </ChartPanel>

      <ChartPanel
        id="day-by-day"
        title="Day by day: which model ranked better?"
        description={`Each day, both models ranked the same 15 companies. Here is who did better on ${info.name.toLowerCase()}.${unseen && unseen.daysSame > 0.4 ? " On many days the two orders scored the same and tied." : ""}`}
        provenance={compare.provenance}
        table={<DataTable caption={`Daily ${info.name} of both models`} head={["Day", "Period", P, S, "Better that day"]} rows={tableRows} />}
      >
        <ScoreChart daily={series} metric={metric} />
      </ChartPanel>

      <Panel
        id="head-to-head"
        title="Head to head"
        description="The model was chosen on the development days; the unseen days were scored once, afterwards. A difference counts only when its 95% range stays on one side of zero."
        provenance={compare.provenance}
        footnote={`${S} learns from past prices plus ${features.length} measures of news tone: ${features.join(", ").toLowerCase()}. ${int(dates.length)} days in all. Neither model is a trading signal.`}
      >
        <CompareScores periods={periods} metric={metric} />
      </Panel>

      {ranker && (
        <Panel
          id="versions"
          title="Lighter versions we also tried"
          description={`Instead of all six tone measures at once, adding them one by one, scored on ${METRICS[DEFAULT_METRIC].label}. None beat the ${MODELS.price.label.toLowerCase()} by the rule fixed in advance.`}
          provenance={{ kind: "real", note: "Real walk-forward experiments, read from their saved summaries.", sources: ["data/processed/ranking/*/summary.json"] }}
        >
          <More label="Show the versions, M0 to M6">
            <AblationRun run={ranker} />
          </More>
        </Panel>
      )}

      <Panel id="coming" title="Coming next: the LLM models" description="The JAIS news events are loaded. Two more models join this page once they are trained on them; their slots are ready.">
        <div className="grid gap-4 md:grid-cols-2">
          {(["analysis", "newsOnly"] as const).map((k) => (
            <div key={k} className="grid gap-2.5 rounded-lg border border-dashed border-border-strong p-4">
              <div className="flex items-center gap-2 text-dense font-semibold text-foreground"><Hourglass className="size-4 text-muted-foreground" aria-hidden />{MODELS[k].label}</div>
              <InputChips inputs={MODELS[k].inputs} />
              <p className="text-dense text-muted-foreground">{MODELS[k].about}</p>
              <p className="text-caption text-muted-foreground">{k === "analysis" ? "Answers: do news events add what prices miss?" : "Answers: how much does the news know on its own?"}</p>
            </div>
          ))}
        </div>
        <Link href="/news-analysis?view=events" className="mt-4 inline-flex items-center gap-1 text-dense font-medium text-link hover:underline">
          See the events these models will learn from <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </Panel>
    </div>
  );
}
