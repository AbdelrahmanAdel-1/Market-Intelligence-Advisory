import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Segmented } from "@/components/data/segmented";
import { PanelSkeleton } from "@/components/data/states";
import { ModelIcon, PendingModel } from "@/components/models/model-parts";
import { CompareTable } from "@/components/risk-ranking/compare";
import { DateControls, pickDate } from "@/components/risk-ranking/date-controls";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskTable } from "@/components/risk-ranking/risk-table";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getModelCompare, getModelCompareDay, getNewsContext, getRiskDay, getRiskSummary, listCompanies } from "@/lib/data";
import type { RiskLight, RiskSummary } from "@/lib/data";
import { date, num, pct, session } from "@/lib/format";
import { MODEL_ORDER, MODEL_PARAM, MODELS, modelFromParam, type ModelKey } from "@/lib/models";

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
  const keepDate: Record<string, string> = typeof params.date === "string" ? { date: params.date } : {};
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
            label: MODELS[k].short,
            hint: MODELS[k].hint,
            href: href(k),
            icon: <ModelIcon model={k} />,
            badge: MODELS[k].status === "waiting" ? "Soon" : undefined,
          }))}
        />
        <Link href="/model-comparison" className="inline-flex items-center gap-1 justify-self-end text-dense font-medium text-link hover:underline">
          Which model ranks best? <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </div>
      {model === "sentiment" ? <SentimentModel params={params} /> : model === "price" ? <PriceModel params={params} /> : <PendingModel model={model} />}
    </>
  );
}

async function PriceModel({ params }: { params: SearchParams }) {
  const summary = await getRiskSummary();
  if (!summary.ok) return <RiskUnavailable problem={summary.problem} />;

  const { dates, horizonSessions } = summary.data;
  const { wanted, index, current } = pickDate(params.date, dates);
  const [day, companies, news] = await Promise.all([
    getRiskDay(current),
    listCompanies().then((e) => e.data, () => []),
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
        actions={<DateControls path="/risk-ranking" dates={dates} index={index} />}
        footnote="Daily volatility: how much the price typically moves in a day over the last 20 sessions. Actual rank and largest fall were known only 20 sessions later; the model never saw them. The news column is context only and does not change the ranking; events marked * are illustrative until the LLM output is loaded."
      >
        <RiskTable date={current} rows={rows} names={names} outcomeKnown={rows.some((r) => r.actualRank != null)} horizon={horizonSessions} news={news} />
      </Panel>
      <Reliability summary={summary.data} />
    </div>
  );
}

async function SentimentModel({ params }: { params: SearchParams }) {
  const compare = await getModelCompare();
  if (!compare.ok) return <RiskUnavailable problem={compare.problem} />;
  const { dates, periods, features } = compare.data;
  const { wanted, index, current } = pickDate(params.date, dates);
  const [day, companies, news] = await Promise.all([
    getModelCompareDay(current),
    listCompanies().then((e) => e.data, () => []),
    getNewsContext(current).then((r) => (r.ok ? r.data.companies : null), () => null),
  ]);
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;
  const names = Object.fromEntries(companies.map((c) => [c.ticker, c.nameEn ?? null]));
  const moved = day.data.rows.filter((r) => r.rank !== r.priceRank).length;
  const period = periods.find((p) => p.key === day.data.rows[0]?.period);

  return (
    <Panel
      id="sentiment-model-day"
      title={session(current)}
      description={
        wanted && wanted !== current
          ? `${date(wanted)} is not one of the ${dates.length} test days, so the nearest one is shown.`
          : moved
            ? `Adding the news tone moved ${moved} of 15 companies on this day.`
            : "Adding the news tone changed nothing on this day: same order as the price model."
      }
      provenance={compare.provenance}
      actions={<DateControls path="/risk-ranking" dates={dates} index={index} keep={{ model: "sentiment" }} />}
      footnote={`Tested on ${dates.length} days whose outcome is known (${period ? period.label.toLowerCase() : "test"} period shown). Learns from past prices plus ${features.length} measures of news tone: ${features.join(", ").toLowerCase()}.`}
    >
      <CompareTable day={day.data} names={names} news={news} />
    </Panel>
  );
}

function Reliability({ summary }: { summary: RiskSummary }) {
  const { finalTest, development, largeFall } = summary;
  const periods = [
    { name: "Unseen test", ...finalTest },
    { name: "Development", ...development },
  ];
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
              <th scope="col" className="px-3 py-2 text-right font-medium">Ranking score (NDCG@3)</th>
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
                  <span className="text-[15px] font-semibold text-foreground">{num(p.ndcgAt3)}</span>
                  <span className="block text-caption text-muted-foreground">random {num(p.randomNdcgAt3)}, perfect 1.00</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
