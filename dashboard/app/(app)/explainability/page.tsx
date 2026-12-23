import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { SearchX } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { ILLUSTRATIVE, ProvenanceTag } from "@/components/data/provenance";
import { EmptyState, PanelSkeleton } from "@/components/data/states";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, SwatchKey } from "@/components/charts/chart-parts";
import { ImportanceMultiples } from "@/components/explainability/importance-multiples";
import { AblationChart, GROUP_COLOR, ImportanceBars, ShareBars, fmtImportance } from "@/components/explainability/static-charts";
import { RiskExplain } from "@/components/explainability/risk-explain";
import { TickerPicker } from "@/components/explainability/ticker-picker";
import { Waterfall, WaterfallArticles } from "@/components/explainability/waterfall";
import { hrefWith, resolveContext } from "@/lib/context";
import { getExplainability, getMeta, getRankings, getShapWaterfall } from "@/lib/data";
import { ciRange, date, num, pct } from "@/lib/format";

export const metadata: Metadata = { title: "Explainability" };

type SearchParams = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

export default function ExplainabilityPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Explainability"
        description="What drives the model, and why a given company ranks where it does."
      />
      <Suspense fallback={<ExplainSkeleton />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

const VIEWS = [
  { id: "risk", label: "Risk model (real)" },
  { id: "sample", label: "News comparison (sample)" },
];

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const view = one(params.view) === "sample" ? "sample" : "risk";
  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedLinks label="Model to explain" hideLabel options={VIEWS} current={view} href={(id) => `/explainability?view=${id}`} />
        {view === "sample" && <ProvenanceTag provenance={ILLUSTRATIVE} />}
      </div>
      {view === "sample" ? <Explain searchParams={searchParams} /> : <RiskExplain date={one(params.date)} ticker={one(params.ticker)} />}
    </div>
  );
}

const groupLegend = (
  <Legend
    items={[
      { key: "price", label: "Price features", marker: <SwatchKey color={GROUP_COLOR.price} /> },
      { key: "news", label: "News features", marker: <SwatchKey color={GROUP_COLOR.news} /> },
    ]}
  />
);

async function Explain({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const measure = one(params.measure) === "gain" ? "gain" : "shap";

  const [{ data: ex, provenance }, { data: ranking }] = await Promise.all([getExplainability(ctx.model, measure), getRankings(ctx.asOf, ctx.model, ctx.k)]);

  // Waterfall stock: ?ticker= if it is a member at this date, else the best-ranked portfolio stock with news.
  const requested = one(params.ticker)?.toUpperCase();
  const isMember = requested && ranking.rows.some((r) => r.ticker === requested);
  const fallback = ranking.rows.find((r) => r.inPortfolio && r.newsCount > 0) ?? ranking.rows[0];
  const ticker = isMember ? requested : fallback.ticker;
  const wfEnv = await getShapWaterfall(ticker, ctx.asOf, ctx.model);
  const wf = wfEnv?.data ?? null;

  const features = new Map(ex.features.map((f) => [f.id, f]));
  const modelLabel = meta.models.find((m) => m.id === ctx.model)?.label ?? ctx.model;
  const measureName = measure === "shap" ? "mean |SHAP|" : "gain share";
  const newsShareTest = (() => {
    const t = ex.groupShare.filter((g) => g.label.startsWith("Fold"));
    return t.reduce((s, g) => s + g.news, 0) / (t.length || 1);
  })();
  const topFeatures = ex.global.slice(0, 8).map((g) => ({ feature: g.feature, label: features.get(g.feature)?.label ?? g.feature, group: g.group }));
  const pickerOptions = ranking.rows.map((r) => ({ ticker: r.ticker, name: r.name, rank: r.rankNews, inPortfolio: r.inPortfolio }));
  const testRows = ex.overTime.filter((o) => o.split === "test");

  return (
    <div className="grid grid-cols-12 gap-6">
      {/* toolbar: scoped to everything below */}
      <div className="col-span-12 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <p className="max-w-[70ch] text-body text-text-2">
          On the test folds, news features carry <span className="num font-semibold text-foreground">{pct(newsShareTest, 0)}</span> of {modelLabel}&rsquo;s {measureName}; price features carry the rest.
        </p>
        <SegmentedLinks
          label="Importance measure"
          options={[
            { id: "shap", label: "SHAP" },
            { id: "gain", label: "Gain" },
          ]}
          current={measure}
          href={(id) => hrefWith("/explainability", params, { measure: id })}
        />
      </div>

      <ChartPanel
        id="global-importance"
        className="col-span-12 lg:col-span-6"
        title="Global importance"
        description={`${measure === "shap" ? "Mean absolute SHAP value" : "Share of total split gain"} per feature, averaged over the ${testRows.length} test rebalances.`}
        provenance={provenance}
        legend={groupLegend}
        table={
          <DataTable
            caption="Global feature importance"
            head={["Feature", "Group", measure === "shap" ? "Mean |SHAP|" : "Gain share"]}
            rows={ex.global.map((g) => [features.get(g.feature)?.label ?? g.feature, g.group === "news" ? "News" : "Price", fmtImportance(measure, g.value)])}
          />
        }
      >
        <ImportanceBars result={ex} features={features} />
      </ChartPanel>

      <ChartPanel
        id="share"
        className="col-span-12 lg:col-span-6"
        title="Price vs news share"
        description="How the model's importance splits between the two feature groups, per period."
        provenance={provenance}
        legend={groupLegend}
        table={<DataTable caption="Share of importance by group" head={["Period", "Price", "News"]} rows={ex.groupShare.map((g) => [g.label, pct(g.price, 1), pct(g.news, 1)])} />}
      >
        <ShareBars rows={ex.groupShare} />
        <p className="mt-4 text-caption text-muted-foreground">A larger news share means the model leans on news more; it does not by itself mean news improves returns. Model comparison answers that.</p>
      </ChartPanel>

      <ChartPanel
        id="over-time"
        className="col-span-12"
        title="Importance over time"
        description={`The eight most important features at each rebalance, on one shared scale. Shaded: training rebalances. Vertical rule: as of ${date(ctx.asOf)}.`}
        provenance={provenance}
        legend={groupLegend}
        table={
          <DataTable
            caption="Feature importance at each rebalance"
            head={["Rebalance", ...topFeatures.map((f) => f.label)]}
            rows={ex.overTime.map((o) => [`${date(o.date)}${o.split === "train" ? " (train)" : ""}`, ...topFeatures.map((f) => fmtImportance(measure, o.values[f.feature] ?? 0))])}
          />
        }
      >
        <ImportanceMultiples features={topFeatures} rows={ex.overTime} measure={measure} asOf={ctx.asOf} />
      </ChartPanel>

      <ChartPanel
        id="ablation"
        className="col-span-12 lg:col-span-6"
        title="Ablation"
        description="Change in the test-period metric when each feature group is removed and the model is re-run. Below zero: worse without it, so the group helps. Filled dot: the 95% CI excludes zero."
        provenance={provenance}
        table={
          <DataTable
            caption="Ablation: change when each group is removed, with 95% CI"
            head={["Group removed", "Δ NDCG@30", "95% CI", "Δ Sharpe", "95% CI"]}
            rows={ex.ablation.map((a) => [
              a.label,
              num(a.ndcg30.value, 3, true),
              ciRange(a.ndcg30.lo, a.ndcg30.hi, (v) => num(v, 3, true)),
              num(a.sharpe.value, 2, true),
              ciRange(a.sharpe.lo, a.sharpe.hi, (v) => num(v, 2, true)),
            ])}
          />
        }
        footnote="Top 20, test folds; paired block bootstrap over rebalances (400 resamples). The two metrics have their own scales."
      >
        <AblationChart rows={ex.ablation} />
      </ChartPanel>

      <Panel
        id="waterfall"
        className="col-span-12 scroll-mt-20 lg:col-span-6"
        title={wf ? `Why is ${wf.ticker} ranked #${wf.rank}?` : "Why is this stock ranked here?"}
        description={
          wf ? (
            <>
              {requested && !isMember && (
                <span className="mb-1 block text-warn">
                  {requested} is not an EGX100 member at {date(ctx.asOf)} (point-in-time), so the top-ranked portfolio stock with news is shown instead.
                </span>
              )}
              {wf.name}, {wf.rank} of {wf.members} members at {date(wf.asOf)} ({modelLabel}). Bars float from the running score.
            </>
          ) : undefined
        }
        provenance={wfEnv?.provenance}
        actions={<TickerPicker options={pickerOptions} value={ticker} />}
      >
        {wf ? (
          <div className="flex flex-col gap-5">
            <Legend
              items={[
                { key: "price", label: "Price feature", marker: <SwatchKey color={GROUP_COLOR.price} /> },
                { key: "news", label: "News feature", marker: <SwatchKey color={GROUP_COLOR.news} /> },
                { key: "other", label: "Other features, combined", marker: <SwatchKey color="var(--subtle)" /> },
              ]}
            />
            <Waterfall wf={wf} />
            <WaterfallArticles wf={wf} />
            <div className="flex flex-wrap gap-4 text-dense">
              <Link href={`/companies/${wf.ticker}`} className="font-medium text-link hover:underline">
                Open {wf.ticker} company page
              </Link>
              <Link href={hrefWith("/rankings", params, {})} className="font-medium text-link hover:underline">
                See the full ranking at {date(wf.asOf)}
              </Link>
            </div>
          </div>
        ) : (
          <EmptyState icon={SearchX} title={`${ticker} is not in the universe at ${date(ctx.asOf)}`}>
            Point-in-time: the EGX100 membership at this rebalance does not include it. Pick another stock or change the as-of date.
          </EmptyState>
        )}
      </Panel>
    </div>
  );
}

function ExplainSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6" aria-busy="true" aria-label="Loading explainability">
      <PanelSkeleton className="col-span-12 lg:col-span-6" height={360} />
      <PanelSkeleton className="col-span-12 lg:col-span-6" height={360} />
      <PanelSkeleton className="col-span-12" height={240} />
      <PanelSkeleton className="col-span-12 lg:col-span-6" height={280} />
      <PanelSkeleton className="col-span-12 lg:col-span-6" height={280} />
    </div>
  );
}
