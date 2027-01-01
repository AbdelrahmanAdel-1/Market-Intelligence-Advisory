import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { AlertsView } from "@/components/workspace/alerts-view";
import { ContextBar } from "@/components/context/context-bar";
import { getModelHistory, getPocDaily } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { resolveContext, type SearchParams } from "@/lib/model-context";
import { withModelRanks } from "@/lib/watch";

export const metadata: Metadata = { title: "Alerts" };

const REAL: Provenance = {
  kind: "real",
  note: "Rules are checked against the real daily data of the 15 companies in this prototype (volatility ranks and news tone), replayed over the study year. Rules are stored in this browser.",
  sources: ["PostgreSQL: model_runs, predictions", "Laya output"],
};

export default function AlertsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Alerts" description="Rules that flag volatility rank changes and news for the companies you follow, and every time they would have fired during the study year." provenance={REAL} />
      <Suspense fallback={<PanelSkeleton height={360} />}>
        <Alerts searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Alerts({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const ctx = await resolveContext(params);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const [result, history] = await Promise.all([getPocDaily(), getModelHistory(ctx.model)]);
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  if (!history.ok) return <RiskUnavailable problem={history.problem} />;
  return (
    <>
      <ContextBar ctx={ctx} path="/alerts" params={params} showDate={false} />
      <AlertsView daily={withModelRanks(result.data, history.data)} model={ctx.model} />
    </>
  );
}
