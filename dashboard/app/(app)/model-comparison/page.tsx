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
import { CompareScores } from "@/components/models/scores";
import { GLOSSARY, InShort, More, Term } from "@/components/news-analysis/ux";
import { AblationRun } from "@/components/news-analysis/value";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getModelCompare, getNewsValue } from "@/lib/data";
import { date, int, num, pct } from "@/lib/format";
import { MODEL_ORDER, MODELS, MODEL_PARAM } from "@/lib/models";

export const metadata: Metadata = { title: "Model comparison" };

export default function ModelComparisonPage() {
  return (
    <>
      <PageHeader
        title="Model comparison"
        description="Which model ranks risk best? Every model ranks the same 15 companies on the same days; only what it learns from changes."
      />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <Comparison />
      </Suspense>
    </>
  );
}

async function Comparison() {
  const [compare, value] = await Promise.all([getModelCompare(), getNewsValue()]);
  if (!compare.ok) return <RiskUnavailable problem={compare.problem} />;
  const { periods, daily, features, dates } = compare.data;
  const unseen = periods.find((p) => p.key === "final_test");
  const dev = periods.find((p) => p.key === "development");
  const scores = { price: unseen?.priceScore ?? null, sentiment: unseen?.newsScore ?? null, analysis: null, newsOnly: null };
  const best = scores.price != null && scores.sentiment != null ? (scores.price >= scores.sentiment ? "price" : "sentiment") : null;
  const ranker = value.ok ? value.data.ablation.runs.find((r) => r.key === "ridge20") : undefined;
  const random = unseen?.randomScore ?? 0.35;

  return (
    <div className="grid gap-6">
      <section aria-labelledby="lineup" className="grid gap-3">
        <h2 id="lineup" className="text-caption font-semibold tracking-wide text-muted-foreground uppercase">The models</h2>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {MODEL_ORDER.map((k) => (
            <ModelCard key={k} model={k} score={scores[k]} best={best === k} href={`/risk-ranking${MODEL_PARAM[k] ? `?model=${MODEL_PARAM[k]}` : ""}`} />
          ))}
        </div>
        <p className="text-caption text-muted-foreground">
          <Term define={GLOSSARY.ndcg}>Score</Term>: does the model put the truly riskiest 3 companies on top? 1.00 is perfect, a random order scores about {num(random, 2)}. Click a model to see its ranking.
        </p>
      </section>

      {unseen && dev && (
        <InShort
          items={[
            <>Prices alone rank best so far: {num(unseen.priceScore, 2)} against {num(unseen.newsScore, 2)} on {unseen.dates} unseen days.</>,
            <>Adding news tone changed the top 3 on {pct(dev.top3Changed, 0)} of development days, but the change helped on only {pct(unseen.daysBetter, 0)} of unseen days and hurt on {pct(unseen.daysWorse, 0)}.</>,
            <>The two LLM models will be scored the same way once the news events are processed.</>,
          ]}
        />
      )}

      <ChartPanel
        id="overall-score"
        title="The overall score, day after day"
        description="Each point is the model's average score over every day so far. Where each line ends is its final score for that period."
        provenance={compare.provenance}
        table={<DataTable caption="Daily score of both models" head={["Day", "Period", "Price model", "Price + sentiment"]} rows={daily.map((d) => [date(d.date), d.period === "final_test" ? "Unseen test" : "Development", num(d.price, 2), num(d.news, 2)])} />}
      >
        <AverageChart daily={daily} />
      </ChartPanel>

      <ChartPanel
        id="day-by-day"
        title="Day by day: which model picked better?"
        description="Each day, both models chose their 3 riskiest companies. Here is who scored higher. On most days they chose the same 3 and tied."
        provenance={compare.provenance}
        table={<DataTable caption="Daily score of both models" head={["Day", "Period", "Price model", "Price + sentiment", "Better that day"]} rows={daily.map((d) => [date(d.date), d.period === "final_test" ? "Unseen test" : "Development", num(d.price, 2), num(d.news, 2), d.price > d.news + 1e-9 ? "Price model" : d.news > d.price + 1e-9 ? "Price + sentiment" : "Same"])} />}
      >
        <ScoreChart daily={daily} />
      </ChartPanel>

      <Panel
        id="head-to-head"
        title="Head to head"
        description="The model was chosen on the development days; the unseen days were scored once, afterwards."
        provenance={compare.provenance}
        footnote={`Price + sentiment learns from past prices plus ${features.length} measures of news tone: ${features.join(", ").toLowerCase()}. ${int(dates.length)} days in all. Neither model is a trading signal.`}
      >
        <CompareScores periods={periods} />
      </Panel>

      {ranker && (
        <Panel
          id="versions"
          title="Lighter versions we also tried"
          description="Instead of all six tone measures at once, adding them one by one. None beat the price model by the rule fixed in advance."
          provenance={{ kind: "real", note: "Real walk-forward experiments, read from their saved summaries.", sources: ["data/processed/ranking/*/summary.json"] }}
        >
          <More label="Show the versions, M0 to M6">
            <AblationRun run={ranker} />
          </More>
        </Panel>
      )}

      <Panel id="coming" title="Coming next: the LLM models" description="Two more models join this page once the LLM has processed the news. Their slots are ready.">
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
          Preview the events these models will learn from <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </Panel>
    </div>
  );
}
