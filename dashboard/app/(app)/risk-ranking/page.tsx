import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Segmented } from "@/components/data/segmented";
import { PanelSkeleton } from "@/components/data/states";
import { ModelIcon } from "@/components/models/model-parts";
import { CompareTable } from "@/components/risk-ranking/compare";
import { DateControls, pickDate } from "@/components/risk-ranking/date-controls";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskTable } from "@/components/risk-ranking/risk-table";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { MetricSelect } from "@/components/data/metric-select";
import { DayScore } from "@/components/models/day-score";
import { getModelCompare, getModelCompareDay, getNewsContext, getRiskDay, getRiskScorecard, getRiskSummary, listPocCompanies } from "@/lib/data";
import type { RiskLight, RiskScorecard, RiskSummary } from "@/lib/data";
import { fmtMetric, METRICS, metricFromParam, metricParam, metricUnit, type MetricId } from "@/lib/metrics";
import { date, pct, session } from "@/lib/format";
import { MODEL_ORDER, MODEL_PARAM, MODELS, modelFromParam, type ChallengerKey, type ModelKey } from "@/lib/models";

export const metadata: Metadata = { title: "Risk ranking" };

type SearchParams = Record<string, string | string[] | undefined>;
const ORDER: RiskLight[] = ["red", "yellow", "green"];

export default function RiskRankingPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Risk ranking"
        description="Which of the 15 companies are likely to move the most over the next 20 sessions, riskiest first. A high rank means big moves up or down, not a forecast of losses."
      />
      <Suspense fallback={<PanelSkeleton height={620} />}>
        <Switchable searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Switchable({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const model = modelFromParam(params.model);
  const metric = metricFromParam(params.metric);
  const keepDate: Record<string, string> = { ...(typeof params.date === "string" ? { date: params.date } : {}), ...metricParam(metric) };
  const href = (m: ModelKey) => {
    const p = MODEL_PARAM[m];
    const q = new URLSearchParams(p ? { ...keepDate, model: p } : keepDate).toString();
    return q ? `/risk-ranking?${q}` : "/risk-ranking";
  };
  return (
    <>
      <div className="mb-6 grid gap-2">
        <Segmented
          label="Choose a model"
          value={model}
          className="grid grid-cols-1 sm:grid-cols-2 sm:w-full xl:grid-cols-4"
          options={MODEL_ORDER.map((k) => ({
            value: k,
            label: MODELS[k].label,
            hint: MODELS[k].hint,
            href: href(k),
            icon: <ModelIcon model={k} />,
          }))}
        />
        <div className="mt-2 flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <MetricSelect value={metric} />
          <Link href={`/model-comparison${metricParam(metric).metric ? `?metric=${metricParam(metric).metric}` : ""}`} className="inline-flex items-center gap-1 text-dense font-medium text-link hover:underline">
            Which model ranks best? <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        </div>
      </div>
      {model === "price" ? <PriceModel params={params} metric={metric} /> : <TestedModel model={model} params={params} metric={metric} />}
    </>
  );
}

async function PriceModel({ params, metric }: { params: SearchParams; metric: MetricId }) {
  const [summary, card] = await Promise.all([getRiskSummary(), getRiskScorecard("price")]);
  const scorecard = card.ok ? card.data : null;
  if (!summary.ok) return <RiskUnavailable problem={summary.problem} />;

  const { dates, horizonSessions } = summary.data;
  const { wanted, index, current } = pickDate(params.date, dates);
  const [day, companies, news] = await Promise.all([
    getRiskDay(current),
    listPocCompanies().then((r) => (r.ok ? r.data : []), () => []),
    getNewsContext(current).then((r) => (r.ok ? r.data.companies : null), () => null),
  ]);
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;
  const names = Object.fromEntries(companies.map((c) => [c.ticker, c.nameEn ?? null]));
  const { rows } = day.data;

  return (
    <div className="grid gap-6">
      <Panel
        id="risk-day"
        title={session(current)}
        description={wanted && wanted !== current ? `${date(wanted)} has no ranking, so the nearest session is shown.` : `Ranked after the close, for the ${horizonSessions} sessions that follow.`}
        provenance={day.provenance}
        actions={<DateControls path="/risk-ranking" dates={dates} index={index} keep={metricParam(metric)} />}
        footnote="Daily volatility: how much the price typically moves in a day over the last 20 sessions. Actual rank and largest fall were known only 20 sessions later; the model never saw them. The news column is context only and does not change the ranking; its events come from the JAIS LLM, counting only articles the Evaluation Layer approved."
      >
        <div className="mb-4"><DayScore scorecard={scorecard} date={current} metric={metric} /></div>
        <RiskTable date={current} rows={rows} names={names} outcomeKnown={rows.some((r) => r.actualRank != null)} horizon={horizonSessions} news={news} />
      </Panel>
      <Reliability summary={summary.data} scorecard={scorecard} metric={metric} />
    </div>
  );
}

/** A tested model's ranking of one day, beside the price model's: the same view for every tested model. */
async function TestedModel({ model, params, metric }: { model: ChallengerKey; params: SearchParams; metric: MetricId }) {
  const m = MODELS[model];
  const [compare, card] = await Promise.all([getModelCompare(model), getRiskScorecard(model)]);
  const scorecard = card.ok ? card.data : null;
  if (!compare.ok) return <RiskUnavailable problem={compare.problem} />;
  const { dates, periods, features } = compare.data;
  const { wanted, index, current } = pickDate(params.date, dates);
  const [day, companies, news] = await Promise.all([
    getModelCompareDay(current, model),
    listPocCompanies().then((r) => (r.ok ? r.data : []), () => []),
    getNewsContext(current).then((r) => (r.ok ? r.data.companies : null), () => null),
  ]);
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;
  const names = Object.fromEntries(companies.map((c) => [c.ticker, c.nameEn ?? null]));
  const moved = day.data.rows.filter((r) => r.rank !== r.priceRank).length;
  const period = periods.find((p) => p.key === day.data.rows[0]?.period);

  return (
    <Panel
      id={`${MODEL_PARAM[model]}-model-day`}
      title={session(current)}
      description={
        wanted && wanted !== current
          ? `${date(wanted)} is not one of the ${dates.length} test days, so the nearest one is shown.`
          : model === "newsOnly"
            ? `Ranked from the news alone. ${15 - moved} of 15 companies are in the same place as in the price model.`
            : moved
              ? `Adding ${m.adds} moved ${moved} of 15 companies on this day.`
              : `Adding ${m.adds} changed nothing on this day: same order as the price model.`
      }
      provenance={compare.provenance}
      actions={<DateControls path="/risk-ranking" dates={dates} index={index} keep={{ model: MODEL_PARAM[model]!, ...metricParam(metric) }} />}
      footnote={`Tested on ${dates.length} days whose outcome is known (${period ? period.label.toLowerCase() : "test"} period shown). ${model === "newsOnly" ? "Learns from news only, no prices" : "Learns from past prices plus"} ${features.length} news measures: ${features.join(", ").toLowerCase()}.${model === "newsOnly" ? " On a day when no company has news it has nothing to go on, so its order that day carries no information." : ""}`}
    >
      <div className="mb-4"><DayScore scorecard={scorecard} date={current} metric={metric} /></div>
      <CompareTable day={day.data} names={names} news={news} label={m.label} />
    </Panel>
  );
}

function Reliability({ summary, scorecard, metric }: { summary: RiskSummary; scorecard: RiskScorecard | null; metric: MetricId }) {
  const { finalTest, development, largeFall } = summary;
  const m = METRICS[metric];
  const card = (key: "final_test" | "development") => scorecard?.periods.find((p) => p.key === key);
  // NDCG@3 is also stored with the run, so it shows even when the scorecard cannot be read.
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
      title="How reliable is it?"
      description={`How often companies in each group fell more than ${pct(largeFall, 0)} from a peak within the next ${summary.horizonSessions} sessions.`}
      footnote={`The unseen test covers only ${finalTest.dates} dates, about two separate 20-session periods, in a falling market. Low risk does not mean safe, and it does not mean a higher return.`}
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
                  <span className="block text-caption font-normal text-muted-foreground">{date(p.first)} to {date(p.last)}</span>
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
