import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { ILLUSTRATIVE } from "@/components/data/provenance";
import { PanelSkeleton } from "@/components/data/states";
import { AlertsView } from "@/components/workspace/alerts-view";
import { resolveContext } from "@/lib/context";
import { getMeta, getWatchSummaries } from "@/lib/data";

export const metadata: Metadata = { title: "Alerts" };

type SearchParams = Record<string, string | string[] | undefined>;

export default function AlertsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Alerts" description="Rules that flag rank moves, negative sentiment shocks and new PASS articles, with a preview of what each would have caught." provenance={ILLUSTRATIVE} />
      <Suspense fallback={<PanelSkeleton height={360} />}>
        <Alerts searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Alerts({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const { data } = await getWatchSummaries(ctx.asOf, ctx.model);
  return <AlertsView summaries={data} />;
}
