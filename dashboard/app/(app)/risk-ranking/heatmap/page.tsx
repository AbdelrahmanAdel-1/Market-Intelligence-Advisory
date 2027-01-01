import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import Link from "next/link";
import { Suspense } from "react";
import { ContextBar } from "@/components/context/context-bar";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { Heatmap, type CellLink } from "@/components/heatmap/heatmap";
import { RankingsTabs } from "@/components/replay/rankings-tabs";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getModelHistory, getWeeklyVolatility, listPocCompanies } from "@/lib/data";
import { hrefWith, one } from "@/lib/context";
import { date as fmtDate } from "@/lib/format";
import { actualGrid, errorGrid, formatHeat, predictedGrid, steps, type HeatGrid, type HeatUnit, type HeatView } from "@/lib/heatmap";
import { MODEL_PARAM, MODELS } from "@/lib/models";
import { resolveContext, type SearchParams } from "@/lib/model-context";
import { cn } from "@/lib/utils";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("heatmap.metaTitle") };
}

const VIEWS: Record<HeatView, { label: string; follows: boolean; unit: HeatUnit; valueLabel: string; how: string; invert: boolean }> = {
  actual: {
    label: "Actual volatility",
    follows: false,
    unit: "pct",
    valueLabel: "daily volatility",
    invert: false,
    how: "What happened: the standard deviation of the company's daily returns in that EGX week (Sunday to Thursday), from at least 3 returns. The same for every model.",
  },
  predicted: {
    label: "Predicted rank",
    follows: true,
    unit: "rank",
    valueLabel: "average rank",
    invert: true,
    how: "The model's average rank for the company over its prediction days in that week (1 = expected to move most, 15 = least). Weeks without a prediction day are empty.",
  },
  error: {
    label: "Rank error",
    follows: true,
    unit: "places",
    valueLabel: "average miss",
    invert: false,
    how: "How far the model's rank was from the actual rank 20 sessions later, averaged over the week's prediction days whose outcome is known. Empty when no outcome is known yet.",
  },
};

export default async function HeatmapPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader title={tp("rankings.title")} description={tp("rankings.heatmapDescription")} />
      <Suspense fallback={<PanelSkeleton height={620} />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

function summary(view: HeatView, grid: HeatGrid, letter: string): string {
  const avg = grid.tickers.map((t, r) => {
    const v = grid.values[r].filter((x): x is number => x != null);
    return { t, mean: v.length ? v.reduce((a, b) => a + b, 0) / v.length : null };
  }).filter((x) => x.mean != null) as { t: string; mean: number }[];
  if (!avg.length) return "No values to show for this model yet.";
  const hi = [...avg].sort((a, b) => b.mean - a.mean)[0];
  const lo = [...avg].sort((a, b) => a.mean - b.mean)[0];
  if (view === "actual") return `${hi.t} moved most over the study (on average ${formatHeat("pct", hi.mean)} a day in a typical week); ${lo.t} moved least (${formatHeat("pct", lo.mean)}).`;
  if (view === "predicted") return `Model ${letter} placed ${lo.t} highest on average (rank ${lo.mean.toFixed(1)}) and ${hi.t} lowest (rank ${hi.mean.toFixed(1)}).`;
  const all = grid.values.flat().filter((x): x is number => x != null);
  const overall = all.reduce((a, b) => a + b, 0) / all.length;
  return `Model ${letter} was off by ${overall.toFixed(1)} places on average; it missed ${hi.t} most (${hi.mean.toFixed(1)} places) and ${lo.t} least (${lo.mean.toFixed(1)}).`;
}

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const ctx = await resolveContext(params);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const raw = one(params.heat);
  const view: HeatView = raw === "predicted" || raw === "error" ? raw : "actual";
  const v = VIEWS[view];
  const m = MODELS[ctx.model];

  const [weekly, history, companies] = await Promise.all([getWeeklyVolatility(), getModelHistory(ctx.model), listPocCompanies()]);
  if (!weekly.ok) return <RiskUnavailable problem={weekly.problem} />;
  if (!history.ok) return <RiskUnavailable problem={history.problem} />;
  const names: Record<string, string> = companies.ok ? Object.fromEntries(companies.data.map((c) => [c.ticker, c.nameEn])) : {};

  const grid = view === "actual" ? actualGrid(weekly.data) : view === "predicted" ? predictedGrid(history.data, weekly.data) : errorGrid(history.data, weekly.data);
  // Where a cell leads: Explainability for this model on its last prediction day of that week, else the company page.
  const days = predictedGrid(history.data, weekly.data).lastDay;
  const modelParam = MODEL_PARAM[ctx.model];
  const links: CellLink[][] = grid.tickers.map((t) =>
    grid.weeks.map((_, w) => {
      const d = days[w];
      return d
        ? { href: `/explainability?${new URLSearchParams({ ...(modelParam ? { model: modelParam } : {}), date: d, company: t })}`, label: `Open model ${m.letter}'s explanation for ${fmtDate(d)}` }
        : { href: `/companies/${t}`, label: `Model ${m.letter} has no prediction that week: open the company page` };
    }),
  );

  const rest = Object.fromEntries(Object.entries(params).filter(([k]) => k !== "heat"));
  return (
    <>
      <RankingsTabs current="heatmap" params={params} />
      <ContextBar ctx={ctx} path="/risk-ranking/heatmap" params={params} showDate={false} />
      <section aria-labelledby="heat-title" className="rounded-xl border border-border bg-surface-1" data-tour="heatmap">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div className="min-w-0 max-w-[70ch]">
            <h2 id="heat-title" className="text-[15px] leading-6 font-semibold text-foreground">Volatility heatmap: 15 companies by week</h2>
            <p className="mt-1 text-body text-text-2">{summary(view, grid, m.letter)}</p>
          </div>
          <nav aria-label="Heatmap view" className="inline-flex rounded-lg border border-border bg-surface-2 p-0.5">
            {(Object.keys(VIEWS) as HeatView[]).map((k) => (
              <Link key={k} href={hrefWith("/risk-ranking/heatmap", rest, k === "actual" ? {} : { heat: k })} scroll={false} replace aria-current={view === k ? "true" : undefined}
                className={cn("rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors", view === k ? "bg-surface-1 text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
                {VIEWS[k].label}
              </Link>
            ))}
          </nav>
        </header>
        <div className="grid gap-3 px-5 py-4">
          <p className="text-dense text-muted-foreground">
            <span className="font-medium text-text-2">{v.follows ? `Follows the model switch (model ${m.letter}). ` : "The same for every model. "}</span>
            {v.how}
          </p>
          <Heatmap grid={grid} edges={steps(grid.values)} unit={v.unit} invert={v.invert} valueLabel={v.valueLabel} links={links} caption={`${v.label}, 15 companies by week${v.follows ? `, model ${m.letter}` : ""}`} />
          <p className="text-caption text-muted-foreground">
            Select a cell to open model {m.letter}&rsquo;s explanation for that company on its last prediction day of the week; when the model has no prediction that week, the company page opens instead. Colours split the values shown into five bands of about equal size.
          </p>
        </div>
        <details className="border-t border-border px-5 py-3">
          <summary className="cursor-pointer text-dense font-medium text-text-2 hover:text-foreground">Show the values as a table</summary>
          <div className="mt-3 max-h-[480px] overflow-auto" tabIndex={0} role="region" aria-label={`${v.label} table`}>
            <table className="border-collapse text-caption">
              <caption className="sr-only">{v.label} by company and week</caption>
              <thead className="sticky top-0 bg-surface-1">
                <tr>
                  <th scope="col" className="sticky left-0 bg-surface-1 px-2 py-1 text-left font-medium text-muted-foreground">Week of</th>
                  {grid.tickers.map((t) => <th key={t} scope="col" className="num px-2 py-1 text-right font-medium text-muted-foreground" title={names[t]}>{t}</th>)}
                </tr>
              </thead>
              <tbody>
                {grid.weeks.map((w, c) => (
                  <tr key={w.start} className="border-t border-border">
                    <th scope="row" className="num sticky left-0 bg-surface-1 px-2 py-1 text-left font-normal whitespace-nowrap text-text-2">{fmtDate(w.start)}</th>
                    {grid.tickers.map((t, r) => <td key={t} className="num px-2 py-1 text-right text-foreground">{grid.values[r][c] == null ? "—" : formatHeat(v.unit, grid.values[r][c]!)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>
    </>
  );
}
