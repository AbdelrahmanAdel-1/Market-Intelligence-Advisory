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
import { CHALLENGERS, MODEL_ORDER, MODELS, NO_EVIDENCE, UNSEEN_NOTE, type ModelKey } from "@/lib/models";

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
  const [news, compares, value] = await Promise.all([getNewsAnalysis(), Promise.all(CHALLENGERS.map((k) => getModelCompare(k))), getNewsValue()]);
  if (!news.ok) return <NewsUnavailable problem={news.problem} />;
  const { pulse, blocks } = news.data;
  const compare = compares[0];
  const unseenOf = (i: number) => { const c = compares[i]; return c.ok ? c.data.periods.find((p) => p.key === "final_test") : undefined; };
  const unseen = unseenOf(0);
  // Unseen NDCG@3 of every model; the price model's score comes with any comparison (same rows).
  const scores: Record<ModelKey, number | null> = {
    price: unseen?.priceScore ?? null,
    ...Object.fromEntries(CHALLENGERS.map((k, i) => [k, unseenOf(i)?.newsScore ?? null])),
  } as Record<ModelKey, number | null>;
  const ranked = MODEL_ORDER.filter((k) => scores[k] != null).sort((a, b) => scores[b]! - scores[a]!);
  const bestModel = ranked[0];
  const nextDay = value.ok ? value.data.research.horizons.find((h) => h.sessions === 1)?.newsVsNoNews.difference : null;
  const negShare = pulse.labelCounts.negative / pulse.articles;
  const recentWeeks = pulse.weeks.slice(-4);
  const recentNeg = recentWeeks.reduce((a, w) => a + w.negative, 0) / Math.max(1, recentWeeks.reduce((a, w) => a + w.positive + w.neutral + w.negative, 0));
  const priceWins = bestModel ? bestModel === "price" : null;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          <>{int(pulse.articles)} articles about the 15 companies; {pct(negShare, 0)} read as negative, {pct(recentNeg, 0)} in the last 4 weeks.</>,
          bestModel ? <>{priceWins ? `Adding news: ${NO_EVIDENCE}. Unseen scores` : `The ${MODELS[bestModel].label.toLowerCase()} ranks risk best`}: {ranked.map((k) => `${num(scores[k]!, 2)} for the ${MODELS[k].label.toLowerCase()}`).join(", ")} (top-3 ranking score, NDCG@3, on {unseen?.dates ?? ""} unseen days).</> : <>Model scores are not available right now.</>,
          <>On news days companies turned out{nextDay != null ? ` ${num(nextDay, 2, true)} places` : ""} riskier the next session than prices said, but no test passes the correction for multiple tests. The news is shown beside every ranking to explain what happened.</>,
        ]}
        note={UNSEEN_NOTE}
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile label="Articles read" provenance={blocks.pulse} value={int(pulse.articles)} sub={`${date(pulse.weeks[0]?.week)} to ${date(pulse.weeks.at(-1)?.week)}`} />
        <KpiTile label="Negative news" provenance={blocks.pulse} value={pct(negShare, 0)} sub={`${pct(recentNeg, 0)} in the last 4 weeks`} />
        <KpiTile label="Best model so far" provenance={compare.ok ? compare.provenance : blocks.research} value={bestModel ? MODELS[bestModel].label : "—"} sub={bestModel && unseen ? `score ${num(scores[bestModel]!, 2)} on ${unseen.dates} unseen days` : "not available"} />
        <KpiTile label="News-day risk hint" provenance={blocks.research} value={nextDay == null ? "—" : `+${num(nextDay, 2)}`} sub="places riskier next session than prices said; not significant after correction" />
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

      <Panel id="models" title="The models" description="Four ways to rank risk, all trained and tested the same way. Top-3 ranking score (NDCG@3) on the unseen days; a random order scores about 0.35." provenance={compare.ok ? compare.provenance : undefined} footnote={UNSEEN_NOTE}>
        <ul className="grid gap-2 sm:grid-cols-2">
          {MODEL_ORDER.map((k) => {
            const score = scores[k];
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
