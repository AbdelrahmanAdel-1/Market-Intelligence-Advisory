import Link from "next/link";
import { ArrowDown, ArrowUp } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { DateControls, pickDate } from "@/components/risk-ranking/date-controls";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getRiskDay, getRiskExplanation, getRiskSummary } from "@/lib/data";
import type { RiskDay, RiskLight, RiskRow } from "@/lib/data";
import { DASH, date, num, pct, session } from "@/lib/format";
import { UNSEEN_NOTE } from "@/lib/models";
import { KpiTile, Meter } from "./kpi";

const ORDER: RiskLight[] = ["red", "yellow", "green"];
/** "What changed" compares with the ranking one trading week earlier. */
const WEEK = 5;

function medianVolatility(day: RiskDay) {
  const v = day.rows.flatMap((r) => (r.dailyMove20 == null ? [] : [r.dailyMove20])).sort((a, b) => a - b);
  if (!v.length) return null;
  const mid = Math.floor(v.length / 2);
  return v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2;
}

/** The real price model on one page: who is risky, what changed, why, and how far to trust it. */
export async function RiskOverview({ date: wantedDate }: { date?: string }) {
  const summary = await getRiskSummary();
  if (!summary.ok) return <RiskUnavailable problem={summary.problem} />;
  const { dates, finalTest, horizonSessions, largeFall } = summary.data;
  const { index, current } = pickDate(wantedDate, dates);
  const earlier = index >= WEEK ? dates[index - WEEK] : null;
  const [day, explanation, before] = await Promise.all([getRiskDay(current), getRiskExplanation(current), earlier ? getRiskDay(earlier) : null]);
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;
  if (!explanation.ok) return <RiskUnavailable problem={explanation.problem} />;
  if (before && !before.ok) return <RiskUnavailable problem={before.problem} />;

  const { rows } = day.data;
  const real = day.provenance;
  const top = rows[0];
  const median = medianVolatility(day.data);
  const medianBefore = before ? medianVolatility(before.data) : null;
  const testPeriod = `${date(finalTest.first)} to ${date(finalTest.last)}`;

  return (
    <div className="grid grid-cols-12 gap-6">
      <div className="col-span-12 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className="text-body text-text-2">
          Risk after the close of <span className="font-semibold text-foreground">{session(current)}</span>, for the next {horizonSessions} sessions.
        </p>
        <DateControls path="/" dates={dates} index={index} />
      </div>

      <div className="col-span-12 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile label="Riskiest company" provenance={real} value={top.ticker} sub={<>{top.reason}. {top.evidence}</>} />
        <KpiTile
          label="Typical daily volatility"
          provenance={real}
          value={median == null ? DASH : `±${pct(median)}`}
          sub={
            <>
              Peer median of the {rows.length} companies over 20 sessions.
              {medianBefore != null && earlier && <> It was ±{pct(medianBefore)} on {date(earlier)}.</>}
            </>
          }
        />
        <KpiTile
          label="Large falls in the High risk group"
          provenance={real}
          value={pct(finalTest.largeFallRate.red, 0)}
          sub={`fell more than ${pct(largeFall, 0)} from a peak within ${horizonSessions} sessions, against ${pct(finalTest.largeFallRate.green, 0)} in the Low group. Unseen test, ${testPeriod}.`}
        />
        <KpiTile
          label="Ranking score (NDCG@3)"
          provenance={real}
          value={num(finalTest.ndcgAt3)}
          sub={`How well the top 3 was ranked on ${finalTest.dates} unseen dates. Random order scores ${num(finalTest.randomNdcgAt3)}; perfect is 1.00.`}
          trend={<Meter value={finalTest.ndcgAt3} label={`Ranking score ${num(finalTest.ndcgAt3)} out of 1.00`} />}
        />
        <p className="col-span-full text-caption text-muted-foreground">{UNSEEN_NOTE}</p>
      </div>

      <Panel
        id="risk-map"
        className="col-span-12 xl:col-span-8"
        title="Where the risk is"
        description="Companies by expected volatility, riskiest first. Choose one to see why."
        provenance={real}
        footnote={
          <>
            High risk means large moves up or down, not a forecast of losses. This is not investment advice.{" "}
            <Link href={`/risk-ranking?date=${current}`} className="font-medium text-link hover:underline">See the full ranking</Link>
          </>
        }
      >
        <div className="grid gap-x-6 gap-y-5 md:grid-cols-3">
          {ORDER.map((light) => (
            <section key={light} aria-label={`${LIGHTS[light].label} risk`}>
              <RiskLightTag light={light} />
              <ol className="mt-2">
                {rows.filter((r) => r.light === light).map((r) => (
                  <li key={r.ticker} className="flex gap-3 border-b border-border py-2.5 last:border-0">
                    <span className="num w-5 shrink-0 text-right text-body text-muted-foreground">{r.rank}</span>
                    <div className="min-w-0">
                      <Link href={`/explainability?date=${current}&ticker=${r.ticker}#why`} className="text-body font-semibold text-link hover:underline">
                        {r.ticker}
                      </Link>
                      <p className="text-caption text-muted-foreground">{r.reason}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          ))}
        </div>
      </Panel>

      <Panel
        id="risk-changes"
        className="col-span-12 xl:col-span-4"
        title="What changed in a week"
        description={earlier ? `Biggest rank moves since ${date(earlier)} (${WEEK} sessions).` : undefined}
        provenance={real}
      >
        {before ? <Changes now={rows} before={before.data.rows} /> : <p className="text-body text-muted-foreground">There is no ranking {WEEK} sessions before this date.</p>}
      </Panel>

      <Panel
        id="risk-falls"
        className="col-span-12 lg:col-span-6"
        title="Did the groups mean anything?"
        description={`Share of companies in each group that later fell more than ${pct(largeFall, 0)} from a peak, on dates the model had never seen.`}
        provenance={real}
        footnote={`${testPeriod}: ${UNSEEN_NOTE} The period fell in a falling market. The Low group stood out clearly; High and Medium were close.`}
      >
        <ul className="grid gap-4">
          {ORDER.map((light) => (
            <li key={light} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3">
              <RiskLightTag light={light} />
              <Meter value={finalTest.largeFallRate[light]} label={`${LIGHTS[light].label} risk: ${pct(finalTest.largeFallRate[light], 0)} had a large fall`} />
              <span className="num text-right text-body font-semibold text-foreground">{pct(finalTest.largeFallRate[light], 0)}</span>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel
        id="risk-drivers"
        className="col-span-12 lg:col-span-6"
        title="What drives the ranking"
        description="How much each factor counts in the model, over all dates."
        provenance={real}
        footnote={
          <>
            Prices and trading only; news is not in this model yet.{" "}
            <Link href={`/explainability?date=${current}`} className="font-medium text-link hover:underline">See the full explanation</Link>
          </>
        }
      >
        <ul className="grid gap-4">
          {explanation.data.groups.map((g) => (
            <li key={g.id} className="grid grid-cols-[1fr_3rem] items-center gap-x-3 gap-y-1.5">
              <span className="text-body text-foreground">{g.label}</span>
              <span className="num text-right text-body font-semibold text-foreground">{pct(g.share, 0)}</span>
              <div className="col-span-2"><Meter value={g.share} label={`${g.label}: ${pct(g.share, 0)}`} /></div>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function Changes({ now, before }: { now: RiskRow[]; before: RiskRow[] }) {
  const old = new Map(before.map((r) => [r.ticker, r]));
  const moves = now
    .flatMap((r) => {
      const b = old.get(r.ticker);
      return b && b.rank !== r.rank ? [{ row: r, was: b, change: b.rank - r.rank }] : [];
    })
    .sort((a, b) => Math.abs(b.change) - Math.abs(a.change) || a.row.rank - b.row.rank)
    .slice(0, 6);
  if (!moves.length) return <p className="text-body text-muted-foreground">No company changed rank.</p>;
  return (
    <ul>
      {moves.map(({ row, was, change }) => {
        const riskier = change > 0;
        const Icon = riskier ? ArrowUp : ArrowDown;
        return (
          <li key={row.ticker} className="flex items-start justify-between gap-3 border-b border-border py-2.5 first:pt-0 last:border-0">
            <div>
              <span className="text-body font-semibold text-foreground">{row.ticker}</span>
              <p className="text-caption text-muted-foreground">
                Rank {was.rank} to {row.rank}
                {was.light !== row.light && `, ${LIGHTS[was.light].label} to ${LIGHTS[row.light].label}`}
              </p>
            </div>
            <span className={`inline-flex items-center gap-1 text-dense font-medium whitespace-nowrap ${riskier ? "text-neg" : "text-pos"}`}>
              <Icon className="size-3.5" aria-hidden />
              {riskier ? "Riskier" : "Calmer"}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
