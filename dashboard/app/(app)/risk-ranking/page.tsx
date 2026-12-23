import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { DateControls, pickDate } from "@/components/risk-ranking/date-controls";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskTable } from "@/components/risk-ranking/risk-table";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getRiskDay, getRiskSummary, listCompanies } from "@/lib/data";
import type { RiskLight, RiskSummary } from "@/lib/data";
import { date, num, pct, session } from "@/lib/format";

export const metadata: Metadata = { title: "Risk ranking" };

type SearchParams = Record<string, string | string[] | undefined>;
const ORDER: RiskLight[] = ["red", "yellow", "green"];

export default function RiskRankingPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Risk ranking"
        description="Which of the 15 POC companies are likely to be the most volatile over the next 20 sessions, from the riskiest to the calmest. It uses past prices only. A high rank means large moves up or down, not a forecast of losses. This page has its own date; the controls in the top bar do not change it."
      />
      <Suspense fallback={<PanelSkeleton height={620} />}>
        <RiskRanking searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function RiskRanking({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const summary = await getRiskSummary();
  if (!summary.ok) return <RiskUnavailable problem={summary.problem} />;

  const { dates, horizonSessions } = summary.data;
  const { wanted, index, current } = pickDate(params.date, dates);
  const [day, companies] = await Promise.all([getRiskDay(current), listCompanies().then((e) => e.data, () => [])]);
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
        footnote="Daily volatility: how much the price typically moves in a day, up or down, over the last 20 sessions. Peer median: the middle value of the 15 companies that day. Actual rank and largest fall were known only 20 sessions later; the model never saw them."
      >
        <RiskTable date={current} rows={rows} names={names} outcomeKnown={rows.some((r) => r.actualRank != null)} horizon={horizonSessions} />
      </Panel>
      <Reliability summary={summary.data} />
    </div>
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
