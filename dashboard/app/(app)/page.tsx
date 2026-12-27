import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight, ArrowUpRight, Gauge, Newspaper } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Segmented } from "@/components/data/segmented";
import { PanelSkeleton } from "@/components/data/states";
import { ModelIcon, StatusBadge } from "@/components/models/model-parts";
import { PulseChart } from "@/components/news-analysis/charts";
import { NewsUnavailable, PolarityTag } from "@/components/news-analysis/parts";
import { InShort } from "@/components/news-analysis/ux";
import { KpiTile } from "@/components/overview/kpi";
import { RiskOverview } from "@/components/overview/risk-overview";
import { getModelCompare, getNewsAnalysis, getNewsValue } from "@/lib/data";
import { date, int, num, pct } from "@/lib/format";
import { MODEL_ORDER, MODELS } from "@/lib/models";

export const metadata: Metadata = { title: "Overview" };

type SearchParams = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

export default function OverviewPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Overview" description="The 15 companies at a glance: where the price risk is, and what the news says." />
      <Suspense fallback={<PanelSkeleton height={620} />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const view = one(params.view) === "news" || one(params.view) === "sample" ? "news" : "risk";
  return (
    <div className="grid gap-6">
      <Segmented
        label="Overview of"
        value={view}
        className="justify-self-start"
        options={[
          { value: "risk", label: "Risk", hint: "Which companies may move most", href: "/", icon: <Gauge className="size-4 shrink-0" aria-hidden /> },
          { value: "news", label: "News and models", hint: "What the news says, which model works", href: "/?view=news", icon: <Newspaper className="size-4 shrink-0" aria-hidden /> },
        ]}
      />
      {view === "news" ? <NewsOverview /> : <RiskOverview date={one(params.date)} />}
    </div>
  );
}

async function NewsOverview() {
  const [news, compare, value] = await Promise.all([getNewsAnalysis(), getModelCompare(), getNewsValue()]);
  if (!news.ok) return <NewsUnavailable problem={news.problem} />;
  const { pulse, blocks } = news.data;
  const unseen = compare.ok ? compare.data.periods.find((p) => p.key === "final_test") : undefined;
  const nextDay = value.ok ? value.data.research.horizons.find((h) => h.sessions === 1)?.newsVsNoNews.difference : null;
  const negShare = pulse.labelCounts.negative / pulse.articles;
  const recentWeeks = pulse.weeks.slice(-4);
  const recentNeg = recentWeeks.reduce((a, w) => a + w.negative, 0) / Math.max(1, recentWeeks.reduce((a, w) => a + w.positive + w.neutral + w.negative, 0));
  const priceWins = unseen ? unseen.priceScore >= unseen.newsScore : null;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          <>{int(pulse.articles)} articles about the 15 companies; {pct(negShare, 0)} read as negative, {pct(recentNeg, 0)} in the last 4 weeks.</>,
          unseen ? <>{priceWins ? "Prices alone still rank risk best" : "Adding news tone ranks risk best"}: {num(unseen.priceScore, 2)} for the {MODELS.price.label.toLowerCase()}, {num(unseen.newsScore, 2)} for the {MODELS.sentiment.label.toLowerCase()} (top-3 ranking score, NDCG@3).</> : <>Model scores are not available right now.</>,
          <>News days do hint at next-day risk{nextDay != null ? ` (+${num(nextDay, 2)} places at the same predicted rank)` : ""}, so the news is shown beside every ranking.</>,
        ]}
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile label="Articles read" provenance={blocks.pulse} value={int(pulse.articles)} sub={`${date(pulse.weeks[0]?.week)} to ${date(pulse.weeks.at(-1)?.week)}`} />
        <KpiTile label="Negative news" provenance={blocks.pulse} value={pct(negShare, 0)} sub={`${pct(recentNeg, 0)} in the last 4 weeks`} />
        <KpiTile label="Best model so far" provenance={compare.ok ? compare.provenance : blocks.research} value={priceWins == null ? "—" : priceWins ? MODELS.price.label : MODELS.sentiment.label} sub={unseen ? `score ${num(Math.max(unseen.priceScore, unseen.newsScore), 2)} on ${unseen.dates} unseen days` : "not available"} />
        <KpiTile label="News-day risk hint" provenance={blocks.research} value={nextDay == null ? "—" : `+${num(nextDay, 2)}`} sub="places riskier next session than prices said" />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <ChartPanel
          id="tone"
          title="News tone, week by week"
          description="Positive articles above the line, negative below."
          provenance={blocks.pulse}
          table={<DataTable caption="Weekly articles by Laya label" head={["Week", "Positive", "Neutral", "Negative"]} rows={pulse.weeks.map((w) => [date(w.week), int(w.positive), int(w.neutral), int(w.negative)])} />}
          footnote={<Link href="/news-analysis" className="font-medium text-link hover:underline">Open News analysis</Link>}
        >
          <PulseChart weeks={pulse.weeks} />
        </ChartPanel>

        <Panel id="latest" title="Latest headlines" description="The newest articles, with how Laya read them." provenance={blocks.pulse}>
          <ul className="divide-y divide-border">
            {pulse.latest.slice(0, 5).map((h, i) => (
              <li key={`${h.url}-${h.ticker}-${i}`} className="grid gap-1 py-2.5 first:pt-0">
                <div className="flex items-center gap-2 text-caption text-muted-foreground">
                  <Link href={`/news-analysis/${h.ticker}`} className="num font-semibold text-link hover:underline">{h.ticker}</Link>
                  <span>{date(h.date)}</span>
                  <PolarityTag polarity={h.label} className="ms-auto" />
                </div>
                <a href={h.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar line-clamp-2 text-right text-dense text-foreground hover:text-link">
                  {h.title}
                  <ArrowUpRight className="ms-1 inline size-3 text-muted-foreground" aria-hidden />
                </a>
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      <Panel id="models" title="The models" description="Four ways to rank risk. Two are not trained yet: their news events are loaded, the experiment comes next." provenance={compare.ok ? compare.provenance : undefined}>
        <ul className="grid gap-2 sm:grid-cols-2">
          {MODEL_ORDER.map((k) => {
            const score = k === "price" ? unseen?.priceScore : k === "sentiment" ? unseen?.newsScore : null;
            return (
              <li key={k} className="flex items-center gap-3 rounded-md border border-border px-3 py-2.5">
                <ModelIcon model={k} className="text-muted-foreground" />
                <span className="min-w-0 flex-1">
                  <span className="block text-dense font-medium text-foreground">{MODELS[k].label}</span>
                  <span className="block text-caption text-muted-foreground">{MODELS[k].hint}</span>
                </span>
                {score != null ? <span className="num text-[15px] font-semibold text-foreground">{num(score, 2)}</span> : <StatusBadge status={MODELS[k].status} />}
              </li>
            );
          })}
        </ul>
        <Link href="/model-comparison" className="mt-3 inline-flex items-center gap-1 text-dense font-medium text-link hover:underline">
          Compare the models <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </Panel>
    </div>
  );
}
