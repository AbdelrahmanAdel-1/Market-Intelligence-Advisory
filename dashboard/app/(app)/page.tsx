import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { ArrowRight, Play } from "lucide-react";
import { ContextBar } from "@/components/context/context-bar";
import { PageHeader } from "@/components/data/page-header";
import { PanelSkeleton } from "@/components/data/states";
import { Heatmap } from "@/components/heatmap/heatmap";
import { Headlines, ModelScores, NewsVerdict, TopThree, type Move, type ScoreRow } from "@/components/overview/blocks";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getBaseline, getModelHistory, getNewsFeed, getRiskDay, getRiskScorecard, getWeeklyVolatility, listPocCompanies } from "@/lib/data";
import { hrefWith, one } from "@/lib/context";
import { actualGrid, predictedGrid, steps } from "@/lib/heatmap";
import { MODEL_ORDER, MODEL_PARAM, MODELS } from "@/lib/models";
import { resolveContext, type SearchParams } from "@/lib/model-context";
import { TOUR, tourHref } from "@/lib/tour";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("overview.title") };
}

/** "What changed" compares with the ranking 5 prediction days earlier. */
const STEP_BACK = 5;
const DAY = 86_400_000;

export default async function OverviewPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("overview.title")}
        description={tp("overview.description", { study: (await getTranslations("common"))("study") })}
        actions={
          <Link
            href={tourHref(1)}
            data-start-demo
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary px-3.5 text-[13px] font-medium text-primary-foreground hover:bg-primary-hover"
          >
            <Play className="size-4" aria-hidden />
            {tp("overview.startDemo")}<span className="sr-only">{tp("overview.startDemoSr", { steps: TOUR.length })}</span>
          </Link>
        }
      />
      <Suspense fallback={<OverviewSkeleton />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  // The old news view of this page: its content now lives in "Does news help?" below and on the News pages.
  if (one(params.view) === "news" || one(params.view) === "sample") redirect("/#does-news-help");
  const ctx = await resolveContext(params);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const { model, date } = ctx;
  const from = new Date(Date.parse(`${date}T00:00:00Z`) - 13 * DAY).toISOString().slice(0, 10);

  const [day, history, cards, baseline, weekly, feed, companies] = await Promise.all([
    getRiskDay(date, model),
    getModelHistory(model),
    Promise.all(MODEL_ORDER.map((k) => getRiskScorecard(k))),
    getBaseline(),
    getWeeklyVolatility(),
    getNewsFeed({ from, to: date, pageSize: 4 }),
    listPocCompanies(),
  ]);
  const names: Record<string, string> = companies.ok ? Object.fromEntries(companies.data.map((c) => [c.ticker, c.nameEn])) : {};
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;

  // Biggest moves against 5 prediction days earlier, from the model's own history.
  let moves: Move[] = [];
  let before: string | null = null;
  if (history.ok) {
    const days = history.data.days;
    const i = days.findIndex((d) => d.date === date);
    if (i >= STEP_BACK) {
      const then = days[i - STEP_BACK];
      const now = days[i];
      before = then.date;
      moves = history.data.tickers
        .map((t, j) => ({ ticker: t, name: names[t] ?? null, from: then.ranks[j], to: now.ranks[j] }))
        .filter((m) => m.from !== m.to)
        .sort((a, b) => Math.abs(b.to - b.from) - Math.abs(a.to - a.from) || a.to - b.to)
        .slice(0, 4);
    }
  }

  // Unseen-test top-3 score of the four models, the naive baseline and random order, on the same 42 days.
  const unseen = cards.map((c) => (c.ok ? c.data.periods.find((p) => p.key === "final_test") : undefined));
  const first = unseen.find(Boolean);
  const basePeriod = baseline.ok ? baseline.data.periods.find((p) => p.key === "final_test") : undefined;
  const scoreRows: ScoreRow[] = [
    ...MODEL_ORDER.map((k, i) => ({ key: k, label: MODELS[k].label, value: unseen[i]?.scores.ndcg_3 ?? null })),
    { key: "baseline" as const, label: "Simple rule", value: basePeriod?.metrics.ndcg_3?.baseline ?? null },
    { key: "random" as const, label: "Random order", value: first?.random.ndcg_3 ?? null },
  ];

  const rankingHref = hrefWith("/risk-ranking", {}, { ...(MODEL_PARAM[model] ? { model: MODEL_PARAM[model]! } : {}), date });
  const grid = weekly.ok ? actualGrid(weekly.data) : null;
  // A cell opens this model's explanation on its last prediction day of that week, else the company page.
  const lastDay = weekly.ok && history.ok ? predictedGrid(history.data, weekly.data).lastDay : null;
  const heatmapHref = hrefWith("/risk-ranking/heatmap", {}, MODEL_PARAM[model] ? { model: MODEL_PARAM[model]! } : {});

  return (
    <>
      <ContextBar ctx={ctx} path="/" params={params} />
      <div className="grid grid-cols-12 gap-5">
        <div className="col-span-12 main-xl:col-span-8">
          <TopThree names={names} model={model} date={date} rows={day.data.rows} moves={moves} before={before} horizon={ctx.catalogue.horizonSessions} rankingHref={rankingHref} />
        </div>
        <div className="col-span-12 main-xl:col-span-4">
          {first ? <ModelScores rows={scoreRows} days={first.dates} first={first.first} last={first.last} /> : <RiskUnavailable problem="empty" />}
        </div>
        <div className="col-span-12">{baseline.ok ? <NewsVerdict baseline={baseline.data} /> : <RiskUnavailable problem={baseline.problem} />}</div>
        <section aria-labelledby="heat-title" className="col-span-12 rounded-xl border border-border bg-surface-1 p-5 main-lg:col-span-7">
          <header className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="heat-title" className="text-[15px] leading-6 font-semibold text-foreground">How volatile each company actually was, week by week</h2>
            <Link href={heatmapHref} className="inline-flex items-center gap-1 text-dense font-medium text-link hover:underline">Open the full heatmap <ArrowRight className="size-3.5" aria-hidden /></Link>
          </header>
          <p className="mt-0.5 mb-3 text-dense text-muted-foreground">Stronger colour means larger daily price moves that week. This is what happened, so it is the same for every model.</p>
          {grid ? (
            <Heatmap
              grid={grid}
              edges={steps(grid.values)}
              unit="pct"
              valueLabel="daily volatility"
              compact
              caption="Actual weekly volatility, 15 companies by week"
              links={grid.tickers.map((t) =>
                grid.weeks.map((_, w) => {
                  const d = lastDay?.[w];
                  return d
                    ? { href: hrefWith("/explainability", {}, { ...(MODEL_PARAM[model] ? { model: MODEL_PARAM[model]! } : {}), date: d, company: t }), label: `Open model ${MODELS[model].letter}'s explanation` }
                    : { href: `/companies/${t}`, label: "Open the company page" };
                }),
              )}
            />
          ) : (
            <p className="text-dense text-muted-foreground">Weekly volatility is not available right now.</p>
          )}
          <p className="mt-2 text-caption text-muted-foreground">Each cell: the standard deviation of the company&rsquo;s daily returns in that EGX week (Sunday to Thursday). Weeks with fewer than 3 returns are hatched.</p>
        </section>
        <div className="col-span-12 main-lg:col-span-5">
          {feed.ok ? <Headlines items={feed.data.items} from={from} to={date} /> : <Headlines items={[]} from={from} to={date} />}
        </div>
      </div>
    </>
  );
}

function OverviewSkeleton() {
  return (
    <div className="grid grid-cols-12 gap-5" aria-busy="true" aria-label="Loading the overview">
      <PanelSkeleton className="col-span-12" height={60} />
      <PanelSkeleton className="col-span-12 main-xl:col-span-8" height={360} />
      <PanelSkeleton className="col-span-12 main-xl:col-span-4" height={360} />
      <PanelSkeleton className="col-span-12" height={180} />
    </div>
  );
}
