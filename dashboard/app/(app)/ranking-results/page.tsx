import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { DatabaseZap, RotateCw, ServerOff, Trophy } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { EmptyState, ErrorState, PanelSkeleton } from "@/components/data/states";
import { NdcgDailyChart, SpreadDailyBars } from "@/components/ranking-results/daily-charts";
import { DatePicker } from "@/components/ranking-results/date-picker";
import { DayChangeNotice } from "@/components/ranking-results/day-change-notice";
import { fmt, resultsHref } from "@/components/ranking-results/format";
import { RankedListTable } from "@/components/ranking-results/ranked-list-table";
import { SummaryTable } from "@/components/ranking-results/summary-table";
import { getRankedList, getRankingResults, getRankingRound, listCompanies, resultsErrorKind } from "@/lib/data";
import type { Envelope, Provenance, RankingResults, RankingStageResults } from "@/lib/data";
import { cairoTime, date, int } from "@/lib/format";

export const metadata: Metadata = { title: "Ranking results" };

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  note: "Real results from the ranking report, loaded into PostgreSQL and served by the results API. Nothing on this page is generated.",
  sources: ["Results API (PostgreSQL)"],
};

const first = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

export default function RankingResultsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Ranking results"
        description="How well Model A (LambdaMART, price features only) ranked the 15 PoC companies on each walk-forward evaluation date, judged against what actually happened next."
        provenance={REAL}
      />
      <Suspense fallback={<ResultsSkeleton />}>
        <Results searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Results({ searchParams }: { searchParams: Promise<SearchParams> }) {
  // Read the request first: everything below runs per request, never at build time.
  const params = await searchParams;
  let results: Envelope<RankingResults>;
  try {
    results = await getRankingResults();
  } catch (err) {
    return <ResultsError err={err} params={params} />;
  }
  const { stages } = results.data;
  if (!stages.length) {
    return (
      <Panel>
        <EmptyState icon={Trophy} title="No ranking results are loaded yet">
          Run the ranking report, then load its development stage into PostgreSQL:
          <pre className="mt-3 overflow-x-auto rounded-md bg-surface-2 p-3 text-left text-[12px]">
            python -m egx_mi.models.ranking_report development{"\n"}python -m egx_mi.evaluation.load_ranking_results data/processed/ranking/ranking_evaluation/development
          </pre>
        </EmptyState>
      </Panel>
    );
  }

  const stage = stages.find((s) => s.stage === first(params.stage)) ?? stages[0];
  const roundParam = Number(first(params.round));
  const round = stage.rounds.find((r) => r.round === roundParam)?.round ?? stage.rounds[0]?.round;
  if (round == null) return <ErrorState title="This stage has no rounds">The loaded {stage.label} has no rounds.</ErrorState>;

  let detail, companies;
  try {
    // Companies only supply link targets: if they fail, the real results still show, without links.
    [detail, companies] = await Promise.all([
      getRankingRound(stage.stage, round),
      listCompanies().then(
        (env) => env.data,
        () => [],
      ),
    ]);
  } catch (err) {
    return <ResultsError err={err} params={params} />;
  }
  if (!detail) return <ErrorState title={`R${round} not found`}>The results API has no {stage.stage} results for round {round}.</ErrorState>;
  const { daily, dates, summary } = detail.data;
  if (!dates.length) return <ErrorState title={`R${round} has no ranking dates`}>The results API lists no ranked lists for this round.</ErrorState>;
  const day = dates.includes(first(params.date) ?? "") ? first(params.date)! : dates.at(-1)!;

  let list;
  try {
    list = await getRankedList(stage.stage, round, day);
  } catch (err) {
    return <ResultsError err={err} params={params} />;
  }
  const companyTickers = Object.fromEntries(companies.map((c) => [c.id, c.ticker]));
  const lockbox = stage.stage === "lockbox";

  return (
    <div className="grid grid-cols-12 gap-6">
      <section aria-labelledby="stage-title" className="col-span-12 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="max-w-[80ch]">
          <h2 id="stage-title" className="text-[15px] font-semibold">
            {lockbox ? "Final lockbox: R5–R6 test, reported once, never used for tuning" : stage.label}
          </h2>
          <p className="mt-0.5 text-dense text-muted-foreground">
            {stage.note} Loaded {cairoTime(stage.loadedAt)} (Cairo), report {stage.reportVersion}.
          </p>
        </div>
        {stages.length > 1 && (
          <SegmentedLinks
            label="Evaluation stage"
            options={stages.map((s) => ({ id: s.stage, label: s.stage === "lockbox" ? "Final lockbox" : "Development" }))}
            current={stage.stage}
            href={(id) => resultsHref(params, { stage: id, round: undefined, date: undefined })}
          />
        )}
      </section>

      <Panel
        id="rounds"
        className="col-span-12"
        title="Results by walk-forward round"
        description={
          stage.mean
            ? "One row per round; the last row is the equal-weight mean of the rounds, as written by the report. Pick a round to see its days."
            : "One row per round; lockbox rounds are never averaged with development rounds. Pick a round to see its days."
        }
        provenance={results.provenance}
        footnote={<RoundsFootnote stage={stage} />}
      >
        <SummaryTable stage={stage} selectedRound={round} roundHref={(r) => resultsHref(params, { stage: stage.stage, round: String(r), date: undefined })} />
      </Panel>

      <ChartPanel
        id="daily-ndcg"
        className="col-span-12 lg:col-span-6"
        title={`R${round}: NDCG@3 by day`}
        description={`${date(summary.firstDate)} – ${date(summary.lastDate)}, ${int(summary.nDates)} ranking dates. Mean ${fmt.ndcg(summary.ndcgAt3)}.`}
        table={
          <DataTable
            caption={`Daily NDCG and RankIC, round ${round}`}
            head={["Date", "NDCG@3", "NDCG@5", "NDCG@10", "RankIC"]}
            rows={daily.map((d) => [
              <Link key={d.date} href={`${resultsHref(params, { stage: stage.stage, round: String(round), date: d.date })}#ranked-list`} scroll={false} className="hover:text-link hover:underline">
                {date(d.date)}
              </Link>,
              fmt.ndcg(d.ndcgAt3),
              fmt.ndcg(d.ndcgAt5),
              fmt.ndcg(d.ndcgAt10),
              fmt.corr(d.rankIc),
            ])}
          />
        }
      >
        <NdcgDailyChart daily={daily} selected={day} />
      </ChartPanel>

      <ChartPanel
        id="daily-spread"
        className="col-span-12 lg:col-span-6"
        title={`R${round}: top 3 minus bottom 3 by day`}
        description={`Realized risk-adjusted return. Above zero = the top 3 did better; ${fmt.share(summary.spreadTarget.positiveShare)} of days. Mean ${fmt.spreadTarget(summary.spreadTarget.mean)}.`}
        footnote={
          (summary.top3BoundaryTieDates ?? 0) + (summary.bottom3BoundaryTieDates ?? 0) > 0
            ? "On some days a score tie crosses the top/bottom-3 line; the tie-aware spread in the table splits the tied places evenly."
            : undefined
        }
        table={
          <DataTable
            caption={`Daily top-3 minus bottom-3 spreads, round ${round}`}
            head={["Date", "Spread (risk-adj.)", "Tie-aware", "Spread (return)", "Distinct scores"]}
            rows={daily.map((d) => [date(d.date), fmt.spreadTarget(d.spreadTarget), fmt.spreadTarget(d.spreadTargetTieAware), fmt.spreadReturn(d.spreadReturn), int(d.nDistinctScores)])}
          />
        }
      >
        <SpreadDailyBars daily={daily} selected={day} />
      </ChartPanel>

      <Panel
        id="ranked-list"
        className="col-span-12 scroll-mt-[68px] 2xl:col-span-8"
        title={`Ranked list, ${date(day)}`}
        description={
          list
            ? `R${round}: all ${list.data.rows.length} companies ordered by the model's score on this date, with what actually happened after it (entry at t+1, exit at t+6).`
            : `R${round}: no ranked list for this date.`
        }
        actions={<DatePicker dates={dates} selected={day} />}
        provenance={list?.provenance}
      >
        <DayChangeNotice day={day} label={date(day)} targetId="ranked-list" />
        {list ? (
          <RankedListTable list={list.data} companyTickers={companyTickers} />
        ) : (
          <ErrorState title="No ranked list for this date">The results API has no R{round} ranked list on {date(day)}.</ErrorState>
        )}
      </Panel>

      <Panel id="read-this" className="col-span-12 2xl:col-span-4" title="Read this first">
        <ul className="grid gap-x-8 gap-y-2.5 text-dense text-text-2 md:grid-cols-2 2xl:grid-cols-1">
          <li>These are quant-only results (Model A). Whether news improves them is answered once Model B exists; that comparison is still illustrative on Model comparison.</li>
          {!lockbox && (
            <li>
              Only {stage.rounds.length} development periods, and earlier experiments already looked at them, so they are not an independent estimate of future
              performance.
            </li>
          )}
          <li>Six-session targets overlap from one day to the next, so daily values are correlated and t-statistics are only indicative.</li>
          <li>Spreads are gross and equal-weight: no trading costs or liquidity limits. They are not portfolio returns, and nothing here shows profitability or beating the EGX30.</li>
          {lockbox && <li className="text-warn">Lockbox results are reported once. They must not be used to change the model, and publishing them needs the project owner&apos;s approval.</li>}
        </ul>
      </Panel>
    </div>
  );
}

/** What each summary column means, in visible text (the header hints are hover-only). */
function RoundsFootnote({ stage }: { stage: RankingStageResults }) {
  const undefinedDays = stage.rounds
    .filter((r) => (r.rankIc.undefinedDates ?? 0) > 0)
    .map((r) => `${r.label}: ${int(r.rankIc.undefinedDates)} of ${int(r.nDates)}`);
  return (
    <>
      NDCG@3 is the primary metric (1 = the model&apos;s top 3 were the actual top 3). IC and RankIC correlate the score with the realized
      risk-adjusted return; RankIC IR is its mean divided by its daily standard deviation. Spreads are the top 3 minus the bottom 3, as a
      risk-adjusted return and as a plain return from t+1 to t+6; &ldquo;Spread &gt; 0&rdquo; is the share of dates the top 3 did better.
      {undefinedDays.length > 0 &&
        ` IC and RankIC are undefined on dates where every score is equal (${undefinedDays.join(", ")} dates); their means cover the other dates.`}
    </>
  );
}

function ResultsError({ err, params }: { err: unknown; params: SearchParams }) {
  const kind = resultsErrorKind(err);
  const message = err instanceof Error ? err.message : String(err);
  if (kind === "unavailable" || kind === "database") {
    const reason = message.slice(message.indexOf(":") + 1).trim();
    const slow = kind === "unavailable" && reason.includes("did not answer");
    const command = "mt-3 overflow-x-auto rounded-md bg-surface-2 p-3 text-left text-[12px]";
    return (
      <Panel>
        <EmptyState
          icon={kind === "database" ? DatabaseZap : ServerOff}
          title={kind === "database" ? "The results API can't read the database" : slow ? "The results API didn't answer in time" : "The results API isn't reachable"}
          action={
            <Link href={resultsHref(params, {})} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border px-3 text-[13px] font-medium hover:border-border-strong">
              <RotateCw className="size-3.5" aria-hidden />
              Try again
            </Link>
          }
        >
          {kind === "database" ? (
            <>
              The API is running, but PostgreSQL didn&apos;t answer: {reason} Start the database (it applies the migrations) from the repository root:
              <pre className={command}>docker compose up -d</pre>
            </>
          ) : slow ? (
            <>The API is running but took longer than 10 seconds. Check its terminal and the database, then try again.</>
          ) : (
            <>
              Ranking results come only from the results API, which reads PostgreSQL. Start it from the repository root (set <code>API_BASE_URL</code> here if it isn&apos;t on
              localhost:8000):
              <pre className={command}>uvicorn --factory egx_mi.api.main:create_app --port 8000</pre>
            </>
          )}
        </EmptyState>
      </Panel>
    );
  }
  return (
    <ErrorState title={kind === "contract" ? "The results API answered in an unexpected format" : "Ranking results couldn't load"}>
      {kind === "contract" ? "The dashboard and the API disagree on the data contract (lib/data/schemas.ts vs src/egx_mi/api/schemas.py). " : ""}
      <span className="num break-all">{message}</span>
    </ErrorState>
  );
}

function ResultsSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6">
      <PanelSkeleton className="col-span-12" height={220} />
      <PanelSkeleton className="col-span-12 lg:col-span-6" height={240} />
      <PanelSkeleton className="col-span-12 lg:col-span-6" height={240} />
      <PanelSkeleton className="col-span-12" height={480} />
    </div>
  );
}
