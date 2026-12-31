import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { Segmented } from "@/components/data/segmented";
import { RiskExplain } from "@/components/explainability/risk-explain";
import { MetricSelect } from "@/components/data/metric-select";
import { ModelIcon } from "@/components/models/model-parts";
import { metricFromParam, metricParam } from "@/lib/metrics";
import { MODEL_ORDER, MODEL_PARAM, MODELS, modelFromParam, type ModelKey } from "@/lib/models";

export const metadata: Metadata = { title: "Explainability" };

type SearchParams = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

export default function ExplainabilityPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Explainability" description="Why each model ranks a company where it does, what that means in money terms, and how right the ranking turned out. The page is the same for every model; only the model changes." />
      <Suspense fallback={<ExplainSkeleton />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  // `sample` was the old name of the news view; keep its links working.
  const model: ModelKey = one(params.view) === "sample" ? "sentiment" : modelFromParam(params.model ?? params.view);
  // Keep the day and the company when switching model, so the same case can be compared.
  const keep: Record<string, string> = {};
  for (const k of ["date", "ticker"] as const) if (typeof params[k] === "string") keep[k] = params[k] as string;
  if (typeof params.company === "string" && !keep.ticker) keep.ticker = params.company;
  const metric = metricFromParam(params.metric);
  Object.assign(keep, metricParam(metric));
  const href = (m: ModelKey) => {
    const p = MODEL_PARAM[m];
    const q = new URLSearchParams(p ? { model: p, ...keep } : keep).toString();
    return q ? `/explainability?${q}` : "/explainability";
  };
  return (
    <div className="grid gap-6">
      <Segmented
        label="Choose a model"
        value={model}
        className="grid grid-cols-1 sm:w-full sm:grid-cols-2 xl:grid-cols-4"
        options={MODEL_ORDER.map((k) => ({
          value: k,
          label: MODELS[k].label,
          hint: MODELS[k].hint,
          href: href(k),
          icon: <ModelIcon model={k} />,
        }))}
      />
      <MetricSelect value={metric} />
      <RiskExplain model={model} date={one(params.date)} ticker={one(params.ticker) ?? one(params.company)} metric={metric} />
    </div>
  );
}

function ExplainSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6" aria-busy="true" aria-label="Loading explainability">
      <PanelSkeleton className="col-span-12" height={72} />
      <PanelSkeleton className="col-span-12" height={320} />
      <PanelSkeleton className="col-span-12 lg:col-span-7" height={420} />
      <PanelSkeleton className="col-span-12 lg:col-span-5" height={420} />
    </div>
  );
}
