import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { DateControls, pickDate } from "@/components/risk-ranking/date-controls";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { WatchlistsView } from "@/components/workspace/watchlists-view";
import { getPocDaily } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";

export const metadata: Metadata = { title: "Watchlists" };

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  note: "Real data for the 15 POC companies: adjusted prices, the price model's daily risk rank and Laya news tone. Your lists are stored in this browser.",
  sources: ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"],
};

export default function WatchlistsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Watchlists" description="Your own lists of companies to follow, with their price, risk level and news on any session of the POC year." provenance={REAL} />
      <Suspense fallback={<PanelSkeleton height={360} />}>
        <Watchlists searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Watchlists({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const result = await getPocDaily();
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  const { dates } = result.data;
  const { index } = pickDate(params.date, dates);
  return (
    <div className="grid gap-4">
      <DateControls path="/watchlists" dates={dates} index={index} />
      <WatchlistsView daily={result.data} index={index} />
    </div>
  );
}
