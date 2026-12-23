import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { ILLUSTRATIVE } from "@/components/data/provenance";
import { PanelSkeleton, SkeletonBlock } from "@/components/data/states";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, LineKey, SwatchKey } from "@/components/charts/chart-parts";
import { SERIES, SERIES_ORDER } from "@/components/charts/series";
import { MetricsTable } from "@/components/model-comparison/metrics-table";
import { CumulativeChart, DrawdownChart, ExcessBars, ExcessTable } from "@/components/model-comparison/performance-charts";
import { bandsOf } from "@/components/charts/bands";
import { RankMoversTable } from "@/components/model-comparison/rank-movers";
import { ComparisonSelectors } from "@/components/model-comparison/selectors";
import { Verdict } from "@/components/model-comparison/verdict";
import { Delta } from "@/components/data/delta";
import { resolveContext } from "@/lib/context";
import { getBacktest, getMeta, getRankMovers } from "@/lib/data";
import { date, int, pct, pp } from "@/lib/format";

export const metadata: Metadata = { title: "Model comparison" };

type SearchParams = Record<string, string | string[] | undefined>;

export default function ModelComparisonPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Model comparison"
        description="Quant-only vs Quant+NLP. Same universe, same rebalance dates; the only difference is the news features."
        provenance={ILLUSTRATIVE}
      />
      <Suspense fallback={<ComparisonSkeleton />}>
        <Comparison searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Comparison({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const [{ data: bt, provenance }, { data: movers, provenance: moversProv }] = await Promise.all([
    getBacktest(ctx.period, ctx.model, ctx.k),
    getRankMovers(ctx.asOf, ctx.model, ctx.k, 12),
  ]);
  const periodLabel = meta.periods.find((p) => p.id === ctx.period)?.label ?? ctx.period;
  const modelLabel = meta.models.find((m) => m.id === ctx.model)?.label ?? ctx.model;
  const bands = bandsOf(bt);
  const excess = bt.perRebalance.map((r) => ({ date: r.date, fold: r.fold, news: r.news, quant: r.quant, excess: r.news - r.quant }));
  // Table twins sample the daily curves at each rebalance.
  const atRebalance = new Set(bt.rebalances.map((r) => r.date));
  const curveRows = bt.curve.filter((p, i) => atRebalance.has(p.date) || i === bt.curve.length - 1);
  const ddRows = bt.drawdown.filter((p, i) => atRebalance.has(p.date) || i === bt.drawdown.length - 1);
  const asOfInPeriod = bt.rebalances.some((r) => r.date === ctx.asOf);

  const legend = (
    <Legend
      items={SERIES_ORDER.map((k) => ({
        key: k,
        label: k === "egx30" ? "EGX30 (benchmark)" : SERIES[k].label,
        marker: <LineKey series={SERIES[k]} />,
      }))}
    />
  );
  const { wins, total } = bt.winRate;

  return (
    <div className="grid grid-cols-12 gap-6">
      {/* Verdict + selectors */}
      <section aria-labelledby="verdict-title" className="brand-glow col-span-12 grid grid-cols-12 gap-6 overflow-hidden rounded-lg border border-border bg-surface-1 p-5 sm:p-6">
        <h2 id="verdict-title" className="sr-only">
          Verdict
        </h2>
        <div className="col-span-12 xl:col-span-8">
          <Verdict bt={bt} periodLabel={periodLabel} modelLabel={modelLabel} />
        </div>
        <div className="col-span-12 border-t border-border pt-5 xl:col-span-4 xl:border-t-0 xl:border-l xl:pt-0 xl:pl-6">
          <ComparisonSelectors meta={meta} ctx={ctx} params={params} />
        </div>
      </section>

      {/* Performance over time */}
      <ChartPanel
        id="cumulative"
        className="col-span-12"
        title="Cumulative return"
        description={`${periodLabel}, from ${date(bt.curve[0]?.date)} to ${date(bt.curve.at(-1)?.date)}. Shaded bands mark the walk-forward folds.`}
        provenance={provenance}
        legend={legend}
        table={
          <DataTable
            caption="Cumulative return at each rebalance"
            head={["Date", "Quant+NLP", "Quant-only", "EGX30", "News effect"]}
            rows={curveRows.map((p) => [date(p.date), pct(p.news, 1, true), pct(p.quant, 1, true), pct(p.egx30, 1, true), <Delta key="d" value={p.news - p.quant} format={(v) => pp(v)} />])}
          />
        }
      >
        <CumulativeChart points={bt.curve} bands={bands} asOf={ctx.asOf} />
      </ChartPanel>

      <ChartPanel
        id="drawdown"
        className="col-span-12"
        title="Drawdown"
        description="Fall from each strategy's running peak; the x-axis is linked to the chart above."
        provenance={provenance}
        legend={legend}
        table={
          <DataTable
            caption="Drawdown at each rebalance"
            head={["Date", "Quant+NLP", "Quant-only", "EGX30"]}
            rows={ddRows.map((p) => [date(p.date), pct(p.news, 1), pct(p.quant, 1), pct(p.egx30, 1)])}
          />
        }
      >
        <DrawdownChart points={bt.drawdown} bands={bands} asOf={ctx.asOf} />
      </ChartPanel>


      {/* Per-rebalance effect + metrics */}
      <ChartPanel
        id="excess"
        className="col-span-12 xl:col-span-6"
        title="Effect per rebalance"
        description={
          <>
            Holding-period return of Quant+NLP minus Quant-only. News helped in{" "}
            <span className="num font-medium text-foreground">
              {int(wins)} of {int(total)}
            </span>{" "}
            rebalances ({pct(total ? wins / total : null, 0)}). Select a bar to see the rank movers at that date.
          </>
        }
        provenance={provenance}
        legend={
          <Legend
            items={[
              { key: "pos", label: "News helped (+)", marker: <SwatchKey color="var(--pos)" /> },
              { key: "neg", label: "News hurt (−)", marker: <SwatchKey color="var(--neg)" /> },
            ]}
          />
        }
        table={<ExcessTable rows={excess} asOf={ctx.asOf} />}
      >
        <ExcessBars rows={excess} asOf={ctx.asOf} />
      </ChartPanel>
      <Panel
        id="metrics"
        title="Metrics"
        description="News effect = Quant+NLP − Quant-only, with a 95% CI. Bold when the interval excludes zero."
        provenance={provenance}
        className="col-span-12 xl:col-span-6"
        footnote={
          <>
            CIs from a paired block bootstrap over rebalances ({int(bt.bootstrap.resamples)} resamples, blocks of {bt.bootstrap.blockLength}, seed {bt.bootstrap.seed}). Returns are before
            transaction costs.
          </>
        }
      >
        <MetricsTable bt={bt} />
      </Panel>
      {/* Rank movers */}
      <Panel
        id="rank-movers"
        className="col-span-12 scroll-mt-20"
        title={`Rank movers at ${date(ctx.asOf)}`}
        description={
          asOfInPeriod
            ? "Stocks whose rank changed most when news features were added, among names near the portfolio cut-off. Expand a row for its driver articles."
            : `Stocks whose rank changed most when news features were added. This as-of date is outside ${periodLabel.toLowerCase()}; change it in the top bar or select a bar above.`
        }
        provenance={moversProv}
      >
        {movers.length ? (
          <RankMoversTable movers={movers} asOf={ctx.asOf} />
        ) : (
          <p className="text-body text-muted-foreground">No stock near the cut-off changed rank at this date.</p>
        )}
      </Panel>
    </div>
  );
}

function ComparisonSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6" aria-busy="true" aria-label="Loading the comparison">
      <div className="col-span-12 rounded-lg border border-border bg-surface-1 p-6">
        <SkeletonBlock className="h-8 w-3/4" />
        <SkeletonBlock className="mt-3 h-8 w-1/2" />
        <SkeletonBlock className="mt-6 h-10 w-full max-w-[640px]" />
      </div>
      <PanelSkeleton className="col-span-12" height={300} />
      <PanelSkeleton className="col-span-12" height={200} />
      <PanelSkeleton className="col-span-12 xl:col-span-6" height={220} />
      <PanelSkeleton className="col-span-12 xl:col-span-6" height={320} />
    </div>
  );
}
