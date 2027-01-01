import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { bi } from "@/lib/bi";
import { Suspense } from "react";
import { ContextBar } from "@/components/context/context-bar";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { MetricSelect } from "@/components/data/metric-select";
import { RiskExplain } from "@/components/explainability/risk-explain";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { nearestDate, one } from "@/lib/context";
import { metricFromParam } from "@/lib/metrics";
import { resolveContext, type SearchParams } from "@/lib/model-context";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("explainability.title") };
}

/** Default distance between the two days of "Why did the rank change?". */
const GAP = 5;

export default async function ExplainabilityPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader title={tp("explainability.title")} description={tp("explainability.description")} />
      <Suspense fallback={<ExplainSkeleton />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const ctx = await resolveContext(params);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const metric = metricFromParam(params.metric);

  // "Compare with" day: one of this model's prediction days before the selected date (default: 5 earlier).
  const dates = ctx.entry.dates;
  const fromDates = dates.slice(0, Math.max(0, dates.indexOf(ctx.date)));
  const wanted = one(params.from);
  let from: string | null = null;
  let fromMoved: string | null = null;
  if (fromDates.length) {
    if (wanted && fromDates.includes(wanted)) from = wanted;
    else if (wanted && /^\d{4}-\d{2}-\d{2}$/.test(wanted)) {
      from = nearestDate(wanted, fromDates).date;
      fromMoved = wanted;
    } else from = fromDates[Math.max(0, fromDates.length - GAP)];
  }
  const query = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    const value = one(v);
    if (value != null && k !== "from" && k !== "view" && k !== "ticker") query.set(k, value);
  }
  if (ctx.company && !query.has("company")) query.set("company", ctx.company);

  return (
    <>
      <ContextBar ctx={ctx} path="/explainability" params={params}>
        <MetricSelect value={metric} />
      </ContextBar>
      <RiskExplain
        model={ctx.model}
        date={ctx.date}
        ticker={ctx.company ?? undefined}
        metric={metric}
        change={{ from, fromDates, fromMoved, defaultFrom: !wanted, query: query.toString() }}
      />
    </>
  );
}

function ExplainSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6" aria-busy="true" aria-label={bi("Loading explainability", "جارٍ تحميل الشرح")}>
      <PanelSkeleton className="col-span-12" height={72} />
      <PanelSkeleton className="col-span-12" height={320} />
      <PanelSkeleton className="col-span-12 main-lg:col-span-7" height={420} />
      <PanelSkeleton className="col-span-12 main-lg:col-span-5" height={420} />
    </div>
  );
}
