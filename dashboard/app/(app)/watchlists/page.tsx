import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { WatchlistsView } from "@/components/workspace/watchlists-view";
import { resolveContext } from "@/lib/context";
import { getMeta, getWatchSummaries } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";

export const metadata: Metadata = { title: "Watchlists" };

type SearchParams = Record<string, string | string[] | undefined>;

/** Static copy of the provenance the data layer returns, so the header renders before data streams in. */
const HEADER_PROVENANCE: Provenance = {
  kind: "mixed",
  note: "Last article sessions are real. Prices, ranks and PASS counts come from the seeded generator.",
  sources: ["Al Mal", "Amwal Al Ghad"],
};

export default function WatchlistsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Watchlists" description="Named lists of companies to follow across rebalances, as of the date in the top bar." provenance={HEADER_PROVENANCE} />
      <Suspense fallback={<PanelSkeleton height={360} />}>
        <Watchlists searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Watchlists({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const { data } = await getWatchSummaries(ctx.asOf, ctx.model);
  return <WatchlistsView summaries={data} />;
}
