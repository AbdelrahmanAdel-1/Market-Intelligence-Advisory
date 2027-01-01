import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { ContextBar } from "@/components/context/context-bar";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { WatchlistsView } from "@/components/workspace/watchlists-view";
import { getModelHistory, getPocDaily } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { resolveContext } from "@/lib/model-context";
import { withModelRanks } from "@/lib/watch";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("watchlists.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  note: "Real data for the 15 companies in this prototype: adjusted prices, the selected model's daily volatility rank and news tone. Your lists are stored in this browser.",
  sources: ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"],
};

export default async function WatchlistsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader title={tp("watchlists.title")} description={tp("watchlists.description")} provenance={REAL} />
      <Suspense fallback={<PanelSkeleton height={360} className="min-h-[80dvh] lg:min-h-0" />}>
        <Watchlists searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Watchlists({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const ctx = await resolveContext(params);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const [result, history] = await Promise.all([getPocDaily(), getModelHistory(ctx.model)]);
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  if (!history.ok) return <RiskUnavailable problem={history.problem} />;
  const daily = withModelRanks(result.data, history.data);
  const dates = ctx.entry.dates.filter((d) => daily.dates.includes(d));
  const index = Math.max(0, daily.dates.indexOf(ctx.date));
  return (
    <div className="grid gap-4">
      <ContextBar ctx={ctx} path="/watchlists" params={params} dates={dates} />
      <WatchlistsView daily={daily} index={index} model={ctx.model} />
    </div>
  );
}
