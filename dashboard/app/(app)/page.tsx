import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { Hourglass } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { ILLUSTRATIVE, ProvenanceTag } from "@/components/data/provenance";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { Delta } from "@/components/data/delta";
import { EmptyState, PanelSkeleton, SkeletonBlock } from "@/components/data/states";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, LineKey } from "@/components/charts/chart-parts";
import { SERIES, SERIES_ORDER } from "@/components/charts/series";
import { bandsOf } from "@/components/charts/bands";
import { CumulativeChart } from "@/components/model-comparison/performance-charts";
import { HeatLegend, HeatStrip } from "@/components/overview/heat-strip";
import { KpiTile, Meter, MiniCI, SparkColumns, Sparkline } from "@/components/overview/kpi";
import { RiskOverview } from "@/components/overview/risk-overview";
import { SignalList } from "@/components/overview/signals";
import { resolveContext, withContext } from "@/lib/context";
import { getBacktest, getMeta, getOverview } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { DASH, ciRange, date, int, month, num, pct, pp } from "@/lib/format";

export const metadata: Metadata = { title: "Overview" };

type SearchParams = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

const MIXED: Provenance = {
  kind: "mixed",
  note: "Article counts are real (Amwal Al Ghad and Al Mal, de-duplicated). Returns, the news edge, routes and sentiment are illustrative, from the seeded generator.",
  sources: ["Amwal Al Ghad", "Al Mal"],
};
const REAL_COUNTS: Provenance = {
  kind: "real",
  note: "Real articles, de-duplicated and mapped to the EGX session they can first affect.",
  sources: ["Amwal Al Ghad", "Al Mal"],
};

export default function OverviewPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Overview" description="Which of the 15 POC companies carry the most price risk now, what changed, and how far the model can be trusted." />
      <Suspense fallback={<OverviewSkeleton />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

const VIEWS = [
  { id: "risk", label: "Risk model (real)" },
  { id: "sample", label: "News and portfolio (sample)" },
];

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const view = one(params.view) === "sample" ? "sample" : "risk";
  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedLinks label="Overview of" hideLabel options={VIEWS} current={view} href={(id) => `/?view=${id}`} />
        {view === "sample" && <ProvenanceTag provenance={MIXED} />}
      </div>
      {view === "sample" ? <Overview searchParams={searchParams} /> : <RiskOverview date={one(params.date)} />}
    </div>
  );
}

async function Overview({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const { data: ov } = await getOverview(ctx.asOf, ctx.model, ctx.k);
  const { data: bt } = await getBacktest(ov.split, ctx.model, ctx.k);

  // Point-in-time: nothing after the as-of session.
  const points = bt.curve.filter((p) => p.date <= ov.asOf);
  const sparkPoints = points.filter((_, i) => i % 5 === 0 || i === points.length - 1);
  const bands = bandsOf(bt);
  const hasReturns = points.length > 1;
  const splitLabel = ov.split === "test" ? "out-of-sample test period" : "training period (in-sample)";
  const artDelta = ov.articlesPriorPeriod ? ov.articlesThisPeriod / ov.articlesPriorPeriod - 1 : null;
  const qs = new URLSearchParams(Object.entries(params).flatMap(([k, v]) => (typeof v === "string" ? [[k, v]] : [])));

  const legend = <Legend items={SERIES_ORDER.map((k) => ({ key: k, label: k === "egx30" ? "EGX30 (benchmark)" : SERIES[k].label, marker: <LineKey series={SERIES[k]} /> }))} />;

  return (
    <div className="grid grid-cols-12 gap-6">
      {/* KPI row */}
      <div className="col-span-12 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile
          label="Quant+NLP portfolio"
          provenance={ILLUSTRATIVE}
          value={hasReturns ? pct(ov.portfolioReturn, 1, true) : <span aria-label="No completed holding period">{DASH}</span>}
          sub={
            hasReturns ? (
              <>
                vs EGX30 <span className="num text-text-2">{pct(ov.benchmarkReturn, 1, true)}</span>, cumulative since {date(ov.since)}
              </>
            ) : (
              <>No holding period has completed at this date.</>
            )
          }
          trend={hasReturns && <Sparkline values={sparkPoints.map((p) => p.news)} baseline={0} label={`Quant+NLP cumulative return since ${date(ov.since)}, now ${pct(ov.portfolioReturn, 1, true)}`} />}
        />
        <KpiTile
          label="News edge, annualised return"
          provenance={ILLUSTRATIVE}
          value={ov.newsEdge ? pp(ov.newsEdge.value) : <span aria-label="Not enough data">{DASH}</span>}
          sub={
            ov.newsEdge ? (
              <>
                95% CI {ciRange(ov.newsEdge.lo, ov.newsEdge.hi, (v) => num(v * 100, 1, true), "pp")}, over {ov.newsEdgeRebalances} completed rebalances
                {ov.newsEdge.lo <= 0 && ov.newsEdge.hi >= 0 ? " (crosses zero)" : ""}
              </>
            ) : (
              <>Needs 3 completed rebalances in this period; {ov.newsEdgeRebalances} so far.</>
            )
          }
          trend={ov.newsEdge ? <MiniCI interval={ov.newsEdge} label={`News edge ${pp(ov.newsEdge.value)}, 95% CI ${ciRange(ov.newsEdge.lo, ov.newsEdge.hi, (v) => num(v * 100, 1, true), "pp")}`} /> : undefined}
        />
        <KpiTile
          label="PASS rate"
          provenance={ILLUSTRATIVE}
          value={pct(ov.passRate, 0)}
          sub="of article–company records this period passed guardrails G1–G8 and feed the features"
          trend={<Meter value={ov.passRate} label={`PASS rate ${pct(ov.passRate, 0)}`} />}
        />
        <KpiTile
          label="Articles this period"
          provenance={REAL_COUNTS}
          value={int(ov.articlesThisPeriod)}
          sub={
            <span className="inline-flex flex-wrap items-center gap-x-1">
              <Delta value={artDelta} format={(v) => pct(v, 0, true)} className="text-caption text-text-2" label="Change vs prior period" />
              vs prior period ({int(ov.articlesPriorPeriod)})
            </span>
          }
          trend={
            <SparkColumns
              values={ov.articlesMonthly.map((m) => m.count)}
              label={`Articles per month, ${month(ov.articlesMonthly[0]?.month)} to ${month(ov.articlesMonthly.at(-1)?.month)}: ${ov.articlesMonthly.map((m) => m.count).join(", ")}`}
            />
          }
        />
      </div>

      {/* Equity curves + signals */}
      <ChartPanel
        id="equity"
        className="col-span-12 xl:col-span-8"
        title="Equity curves"
        description={`Cumulative return in the ${splitLabel}, up to ${date(ov.asOf)}. Nothing after the as-of date is drawn.`}
        provenance={ILLUSTRATIVE}
        legend={hasReturns ? legend : undefined}
        table={
          <DataTable
            caption="Cumulative return at each rebalance up to the as-of date"
            head={["Date", "Quant+NLP", "Quant-only", "EGX30"]}
            rows={points.filter((p) => bt.rebalances.some((r) => r.date === p.date) || p === points.at(-1)).map((p) => [date(p.date), pct(p.news, 1, true), pct(p.quant, 1, true), pct(p.egx30, 1, true)])}
          />
        }
        footnote={
          <>
            Full-period results with confidence intervals are on{" "}
            <Link href={withContext("/model-comparison", qs)} className="font-medium text-link hover:underline">
              Model comparison
            </Link>
            .
          </>
        }
      >
        {hasReturns ? (
          <CumulativeChart points={points} bands={bands} asOf={ov.asOf} height={380} />
        ) : (
          <EmptyState icon={Hourglass} title="No completed holding period yet">
            {date(ov.asOf)} is the first rebalance of the {splitLabel}. Pick a later as-of date to see returns.
          </EmptyState>
        )}
      </ChartPanel>

      <Panel
        id="signals"
        className="col-span-12 xl:col-span-4"
        title="Latest high-impact signals"
        description="Strongest PASS sentiment in the 20 sessions up to the as-of date."
        provenance={MIXED}
        footnote="Headlines and sessions are real; direction and score are illustrative."
      >
        <SignalList signals={ov.signals.slice(0, 4)} />
      </Panel>

      {/* Heat strip */}
      <ChartPanel
        id="heat"
        className="col-span-12"
        title="Sentiment by sector"
        description={`Average PASS sentiment per sector, for the 26 weeks up to ${date(ov.asOf)}. Sectors are illustrative until the security master is wired.`}
        provenance={ILLUSTRATIVE}
        legend={<HeatLegend />}
        table={
          <DataTable
            caption="Average PASS sentiment per sector and week (record count in brackets)"
            head={["Sector", ...ov.heat.weeks.map((w) => date(w))]}
            rows={ov.heat.rows.map((r) => [r.sector, ...r.cells.map((c) => (c.avg == null ? DASH : `${num(c.avg, 2, true)} (${c.count})`))])}
          />
        }
      >
        <HeatStrip heat={ov.heat} />
      </ChartPanel>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6" aria-busy="true" aria-label="Loading the overview">
      <div className="col-span-12 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="rounded-lg border border-border bg-surface-1 p-4">
            <SkeletonBlock className="h-3 w-28" />
            <SkeletonBlock className="mt-4 h-8 w-24" />
            <SkeletonBlock className="mt-4 h-9 w-full" />
          </div>
        ))}
      </div>
      <PanelSkeleton className="col-span-12 xl:col-span-8" height={300} />
      <PanelSkeleton className="col-span-12 xl:col-span-4" height={300} />
      <PanelSkeleton className="col-span-12" height={300} />
    </div>
  );
}
