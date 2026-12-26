import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { AlertsView } from "@/components/workspace/alerts-view";
import { getPocDaily } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";

export const metadata: Metadata = { title: "Alerts" };

const REAL: Provenance = {
  kind: "real",
  note: "Rules are checked against the real daily data of the 15 POC companies (risk ranks and Laya news tone), replayed over the POC year. Rules are stored in this browser.",
  sources: ["PostgreSQL: model_runs, predictions", "Laya output"],
};

export default function AlertsPage() {
  return (
    <>
      <PageHeader title="Alerts" description="Rules that flag risk changes and news for the companies you follow, and every time they would have fired during the POC year." provenance={REAL} />
      <Suspense fallback={<PanelSkeleton height={360} />}>
        <Alerts />
      </Suspense>
    </>
  );
}

async function Alerts() {
  const result = await getPocDaily();
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  return <AlertsView daily={result.data} />;
}
