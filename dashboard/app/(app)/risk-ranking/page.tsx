import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight } from "lucide-react";
import { ContextBar } from "@/components/context/context-bar";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { MetricSelect } from "@/components/data/metric-select";
import { DayScore } from "@/components/models/day-score";
import { RankingsTabs } from "@/components/replay/rankings-tabs";
import { Replay, type ReplaySeries } from "@/components/replay/replay";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskTable } from "@/components/risk-ranking/risk-table";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getModelHistory, getNewsContext, getRiskDay, getRiskScorecard, getRiskSummary, listPocCompanies } from "@/lib/data";
import type { RiskDay, RiskLight, RiskScorecard, RiskSummary } from "@/lib/data";
import { one } from "@/lib/context";
import { fmtMetric, METRICS, metricFromParam, metricUnit, type MetricId } from "@/lib/metrics";
import { DASH, date as fmtDate, pct, session } from "@/lib/format";
import { MODEL_ORDER, MODELS, modelFromParam, unseenNote, type ModelKey } from "@/lib/models";
import { resolveContext, type SearchParams } from "@/lib/model-context";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("rankings.title") };
}

const ORDER: RiskLight[] = ["red", "yellow", "green"];

export default async function RankingsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("rankings.title")}
        description={tp("rankings.description")}
      />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

function medianOf(day: RiskDay) {
  const v = day.rows.flatMap((r) => (r.dailyMove20 == null ? [] : [r.dailyMove20])).sort((a, b) => a - b);
  if (!v.length) return null;
  const mid = Math.floor(v.length / 2);
  return v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2;
}

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const ctx = await resolveContext(params);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const { model, date } = ctx;
  const metric = metricFromParam(params.metric);
  const viewParam = one(params.view);
  const view = viewParam === "outcome" || viewParam === "side" ? viewParam : "ranking";
  const other = modelFromParam(params.vs);

  const [histories, companies, day, news, summary, card] = await Promise.all([
    Promise.all(MODEL_ORDER.map((k) => getModelHistory(k))),
    listPocCompanies(),
    getRiskDay(date, model),
    getNewsContext(date).then((r) => (r.ok ? r.data.companies : null), () => null),
    getRiskSummary(model),
    getRiskScorecard(model),
  ]);
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;
  const own = histories[MODEL_ORDER.indexOf(model)];
  if (!own.ok) return <RiskUnavailable problem={own.problem} />;
  const tickers = own.data.tickers;
  // Only what the replay needs (ranks and outcomes), in one ticker order for every model.
  const series = Object.fromEntries(
    MODEL_ORDER.map((k, i) => {
      const h = histories[i];
      if (!h.ok) return [k, null];
      const col = tickers.map((t) => h.data.tickers.indexOf(t));
      const s: ReplaySeries = {
        dates: h.data.days.map((d) => d.date),
        periods: h.data.days.map((d) => d.period),
        ranks: h.data.days.map((d) => col.map((c) => d.ranks[c])),
        actual: h.data.days.map((d) => col.map((c) => d.actual[c])),
      };
      return [k, s];
    }),
  ) as Record<ModelKey, ReplaySeries | null>;
  const names: Record<string, string> = companies.ok ? Object.fromEntries(companies.data.map((c) => [c.ticker, c.nameEn])) : {};
  const median = medianOf(day.data);
  const scorecard = card.ok ? card.data : null;
  const m = MODELS[model];

  return (
    <>
      <RankingsTabs current="replay" params={params} />
      <ContextBar ctx={ctx} path="/risk-ranking" params={params} showDate={false}>
        <MetricSelect value={metric} />
      </ContextBar>
      <div className="grid gap-6">
        <Replay key={model} model={model} series={series} tickers={tickers} names={names} initialDate={date} initialView={view} initialOther={other} company={ctx.company} />

        <Panel
          id="risk-day"
          title={`Details for ${session(date)}`}
          description={`Model ${m.letter}'s reasons for each place, the typical daily move, and what happened next once ${ctx.catalogue.horizonSessions} sessions had passed.`}
          provenance={day.provenance}
          footnote="Daily volatility: how much the price typically moved in a day over the last 20 sessions. Actual rank and largest fall were known only 20 sessions later; the model never saw them. The news column is context only and does not change the ranking."
        >
          <div className="mb-4 grid gap-3 main-sm:grid-cols-[auto_1fr] main-sm:items-start">
            <div className="rounded-lg bg-surface-2 px-4 py-3">
              <p className="text-caption text-muted-foreground">Typical daily volatility</p>
              <p className="num text-[22px] leading-7 font-semibold text-foreground">{median == null ? DASH : `±${pct(median)}`}</p>
              <p className="text-caption text-muted-foreground">Median of the 15 companies, last 20 sessions</p>
            </div>
            <DayScore scorecard={scorecard} date={date} metric={metric} />
          </div>
          <RiskTable date={date} rows={day.data.rows} names={names} outcomeKnown={day.data.rows.some((r) => r.actualRank != null)} horizon={ctx.catalogue.horizonSessions} news={news} model={model} />
        </Panel>

        {summary.ok && <Reliability model={model} summary={summary.data} scorecard={scorecard} metric={metric} />}
        <Link href="/model-comparison" className="inline-flex items-center gap-1 justify-self-start text-dense font-medium text-link hover:underline">
          Which model ranks best? <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </div>
    </>
  );
}

function Reliability({ model, summary, scorecard, metric }: { model: ModelKey; summary: RiskSummary; scorecard: RiskScorecard | null; metric: MetricId }) {
  const { finalTest, development, largeFall } = summary;
  const m = METRICS[metric];
  const card = (key: "final_test" | "development") => scorecard?.periods.find((p) => p.key === key);
  const score = (key: "final_test" | "development", stored: number, random: number) => {
    const c = card(key);
    return { value: c?.scores[metric] ?? (metric === "ndcg_3" ? stored : null), random: c?.random[metric] ?? (metric === "ndcg_3" ? random : null) };
  };
  const periods = [
    { name: "Unseen test", ...finalTest, score: score("final_test", finalTest.ndcgAt3, finalTest.randomNdcgAt3) },
    { name: "Development", ...development, score: score("development", development.ndcgAt3, development.randomNdcgAt3) },
  ];
  const perfect = m.lowerIsBetter ? "perfect 0" : m.group === "hits" ? "perfect 100%" : m.id === "rank_ic" ? "perfect +1.00" : "perfect 1.00";
  return (
    <Panel
      id="risk-reliability"
      title={`How reliable is model ${MODELS[model].letter}?`}
      description={`What happened next: how often companies in each group fell more than ${pct(largeFall, 0)} from a peak within the next ${summary.horizonSessions} sessions, and the ranking score.`}
      footnote={`${unseenNote()} The unseen test fell in a falling market. A low place does not mean safe, and it does not mean a higher return.`}
    >
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Reliability table">
        <table className="w-full min-w-[620px] border-collapse text-body">
          <thead className="border-b border-border text-left text-caption text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">Period</th>
              {ORDER.map((l) => (
                <th key={l} scope="col" className="px-3 py-2 font-medium" title={LIGHTS[l].meaning}><RiskLightTag light={l} /></th>
              ))}
              <th scope="col" className="px-3 py-2 text-right font-medium">{m.name} ({m.label})</th>
            </tr>
          </thead>
          <tbody>
            {periods.map((p) => (
              <tr key={p.name} className="border-b border-border last:border-0">
                <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">
                  {p.name}
                  <span className="block text-caption font-normal text-muted-foreground">{fmtDate(p.first)} to {fmtDate(p.last)}, {p.dates} days</span>
                </th>
                {ORDER.map((l) => (
                  <td key={l} className="num px-3 py-2.5 text-[15px] font-semibold text-foreground">{pct(p.largeFallRate[l], 0)}</td>
                ))}
                <td className="num px-3 py-2.5 text-right">
                  <span className="text-[15px] font-semibold text-foreground">{fmtMetric(metric, p.score.value)}{metricUnit(metric)}</span>
                  <span className="block text-caption text-muted-foreground">random {fmtMetric(metric, p.score.random)}, {perfect}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
