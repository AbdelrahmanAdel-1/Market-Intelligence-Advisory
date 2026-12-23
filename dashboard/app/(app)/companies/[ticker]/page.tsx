import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { WatchButton } from "@/components/workspace/watch-button";
import { Panel } from "@/components/data/panel";
import { Delta } from "@/components/data/delta";
import { PanelSkeleton } from "@/components/data/states";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, LineKey } from "@/components/charts/chart-parts";
import { SERIES } from "@/components/charts/series";
import { RankHistory, SentimentDynamics } from "@/components/company/company-charts";
import { CompanyArticles, EventTimeline, Stat } from "@/components/company/company-parts";
import { PriceNewsChart, type SessionNews } from "@/components/company/price-news-chart";
import { SparkColumns } from "@/components/overview/kpi";
import { hrefWith, resolveContext } from "@/lib/context";
import { getCompany, getCompanyTimeseries, getMeta, getRankings, searchArticles } from "@/lib/data";
import type { ArticleWithNlp, Provenance } from "@/lib/data/schemas";
import { DASH, date, egp, int, month, num, rankDelta, session } from "@/lib/format";
import { EVENT_LABEL } from "@/lib/labels";

export const metadata: Metadata = { title: "Company" };

type SearchParams = Record<string, string | string[] | undefined>;

const MIXED: Provenance = {
  kind: "mixed",
  note: "Names, article titles, dates, links and news markers are real. Prices, sector, ranks, routes and sentiment are illustrative.",
  sources: ["Al Mal", "Amwal Al Ghad"],
};
const ILLU: Provenance = { kind: "illustrative", note: "Illustrative — pending backtest. Seeded generator over the real tickers; not a research result.", sources: [] };

export default function CompanyPage({ params, searchParams }: { params: Promise<{ ticker: string }>; searchParams: Promise<SearchParams> }) {
  return (
    <Suspense fallback={<CompanySkeleton />}>
      <Company params={params} searchParams={searchParams} />
    </Suspense>
  );
}

const MONTH_NUM: Record<string, string> = { Feb: "02", Aug: "08" };
/** Al Mal snapshot label → first date it applies: "Post_Feb_2023" → 2023-02-01; "Pre_Feb_2022" → news start. */
function snapshotStart(label: string): string {
  const m = /^(Pre|Post)_(Feb|Aug)_(\d{4})$/.exec(label);
  if (!m) return "9999-12-31";
  return m[1] === "Pre" ? "2021-08-01" : `${m[3]}-${MONTH_NUM[m[2]]}-01`;
}

/** All of a company's articles (the data layer pages at 100). */
async function allArticles(ticker: string): Promise<ArticleWithNlp[]> {
  const first = (await searchArticles({ ticker, pageSize: 100, page: 1 })).data;
  const pages = Math.ceil(first.total / 100);
  const rest = await Promise.all(Array.from({ length: Math.max(0, pages - 1) }, (_, i) => searchArticles({ ticker, pageSize: 100, page: i + 2 })));
  return [...first.items, ...rest.flatMap((r) => r.data.items)];
}

async function Company({ params, searchParams }: { params: Promise<{ ticker: string }>; searchParams: Promise<SearchParams> }) {
  const [{ ticker: raw }, sp] = await Promise.all([params, searchParams]);
  const ticker = decodeURIComponent(raw).toUpperCase();
  const [companyEnv, tsEnv, { data: meta }] = await Promise.all([getCompany(ticker), getCompanyTimeseries(ticker), getMeta()]);
  if (!companyEnv || !tsEnv) notFound();
  const c = companyEnv.data;
  const ts = tsEnv.data;
  const ctx = resolveContext(sp, meta);
  const [{ data: ranking }, articlesAll] = await Promise.all([getRankings(ctx.asOf, ctx.model, ctx.k), allArticles(ticker)]);

  // Point-in-time: nothing after the as-of session.
  const asOf = ctx.asOf;
  const newsFrom = meta.newsRange.from;
  const prices = ts.prices.filter((p) => p.date <= asOf && p.date >= newsFrom).map((p) => ({ date: p.date, close: p.close }));
  const sentiment = ts.sentiment.filter((p) => p.date <= asOf);
  const events = ts.events.filter((e) => e.date <= asOf);
  const rankHistory = ts.rankHistory.filter((r) => r.date <= asOf);
  const articles = articlesAll.filter((a) => a.sessionDate <= asOf);

  const titlesBySession = new Map<string, SessionNews>();
  for (const a of articles) {
    const s = titlesBySession.get(a.sessionDate) ?? { date: a.sessionDate, count: 0, titles: [] };
    s.count += 1;
    if (s.titles.length < 3) s.titles.push({ title: a.title, source: a.source });
    titlesBySession.set(a.sessionDate, s);
  }
  const news = [...titlesBySession.values()].filter((n) => n.date >= newsFrom).sort((a, b) => a.date.localeCompare(b.date));

  const months: string[] = [];
  for (let d = new Date(`${newsFrom.slice(0, 7)}-01T00:00:00Z`); d.toISOString().slice(0, 7) <= asOf.slice(0, 7); d.setUTCMonth(d.getUTCMonth() + 1)) months.push(d.toISOString().slice(0, 7));
  const monthly = months.map((m) => articles.filter((a) => a.sessionDate.startsWith(m)).length);

  const row = ranking.rows.find((r) => r.ticker === ticker);
  const latestSent = sentiment.at(-1);
  const modelLabel = meta.models.find((m) => m.id === ctx.model)?.label ?? ctx.model;
  const qs = (overrides: Record<string, string>) => hrefWith("/explainability", sp, { view: "sample", ...overrides });
  // Point-in-time coverage facts: computed from articles up to as-of, not the all-time totals.
  const alias = articles.length ? articles.filter((a) => a.companies.find((x) => x.ticker === ticker)?.match === "alias").length / articles.length : 0;
  const snapshotsSoFar = c.indexSnapshots.filter((label) => snapshotStart(label) <= asOf);

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="num">{c.ticker}</span>
            <span className="text-title-lg font-medium text-text-2">{c.nameEn ?? ""}</span>
            {c.nameAr && (
              <span dir="rtl" lang="ar" className="ar text-title-lg font-normal text-muted-foreground">
                {c.nameAr}
              </span>
            )}
          </span>
        }
        description={
          <>
            {c.sector} (illustrative sector).{" "}
            {row ? (
              <>
                EGX100 member at {date(asOf)}: ranked <span className="num font-medium text-foreground">#{row.rankNews}</span> of {ranking.members} by {modelLabel}
                {row.inPortfolio ? ", in the portfolio" : ""}.
              </>
            ) : (
              <>Not an EGX100 member at {date(asOf)} (point-in-time), so it has no rank on this date.</>
            )}
          </>
        }
        provenance={MIXED}
        actions={
          <>
            <WatchButton ticker={c.ticker} />
            {row && (
              <Link href={qs({ ticker })} className="inline-flex h-8 items-center rounded-lg border border-border bg-surface-1 px-3 text-[13px] font-medium text-text-2 hover:border-border-strong">
                Why #{row.rankNews}?
              </Link>
            )}
          </>
        }
      />

      <div className="grid grid-cols-12 gap-6">
        <ChartPanel
          id="price"
          className="col-span-12 xl:col-span-8"
          title="Price and news"
          description={`Daily close up to ${date(asOf)}. The strip below counts articles about ${c.ticker} on each session they first affect.`}
          provenance={MIXED}
          legend={
            <Legend
              items={[
                { key: "p", label: "Close, EGP (illustrative)", marker: <LineKey series={SERIES.quant} /> },
                { key: "n", label: "Articles per session (real)", marker: <span aria-hidden className="inline-block h-2.5 w-1.5 rounded-[1px]" style={{ background: "var(--series-news)" }} /> },
              ]}
            />
          }
          table={
            <DataTable
              caption="Sessions with news, with the close on that day"
              head={["Session", "Articles", "Close"]}
              rows={[...news].reverse().map((n) => [session(n.date), int(n.count), egp(prices.find((p) => p.date === n.date)?.close)])}
            />
          }
        >
          <PriceNewsChart prices={prices} news={news} />
        </ChartPanel>

        <Panel id="snapshot" className="col-span-12 xl:col-span-4" title={`Snapshot at ${date(asOf)}`} provenance={MIXED}>
          <dl>
            <Stat label="Rank, with news">{row ? `#${row.rankNews} of ${ranking.members}` : DASH}</Stat>
            <Stat label="Rank change from news">{row ? <Delta value={row.rankDelta} format={rankDelta} /> : DASH}</Stat>
            <Stat label="PASS news, 20 sessions" hint="Only PASS records feed the features">{row ? (row.newsCount ? int(row.newsCount) : <span className="text-subtle">{DASH}</span>) : DASH}</Stat>
            <Stat label="Sentiment average">{latestSent?.avg != null ? <Delta value={latestSent.avg} format={(v) => num(v, 2, true)} showIcon={false} /> : <span className="text-subtle" title="No PASS news (not neutral)">{DASH}</span>}</Stat>
            <Stat label="Sentiment trend">{latestSent?.trend != null ? <Delta value={latestSent.trend} format={(v) => num(v, 2, true)} showIcon={false} /> : <span className="text-subtle">{DASH}</span>}</Stat>
            <Stat label="Sentiment shock (z)">{latestSent?.shock != null ? <Delta value={latestSent.shock} format={(v) => num(v, 2, true)} showIcon={false} /> : <span className="text-subtle">{DASH}</span>}</Stat>
          </dl>
          <div className="mt-4 border-t border-border pt-4">
            <div className="mb-1 flex items-baseline justify-between gap-2">
              <span className="text-dense font-medium text-text-2">Coverage by month</span>
              <span className="inline-flex items-center gap-1 text-caption text-muted-foreground">
                <span className="num font-medium text-foreground">{int(articles.length)}</span> articles to {month(asOf)}
              </span>
            </div>
            <SparkColumns values={monthly} height={44} label={`Articles per month from ${month(months[0])} to ${month(months.at(-1))}`} />
            <div className="mt-1 flex justify-between text-[11px] text-subtle">
              <span>{month(months[0])}</span>
              <span>{month(months.at(-1))}</span>
            </div>
            <p className="mt-2 text-caption text-muted-foreground">
              Real coverage. {alias > 0 ? `${Math.round(alias * 100)}% of these links are alias-derived (unverified).` : "All links come from source tags or title matches."}
              {snapshotsSoFar.length > 0 && ` Tagged in ${snapshotsSoFar.length} Al Mal index ${snapshotsSoFar.length === 1 ? "snapshot" : "snapshots"} so far.`}
            </p>
          </div>
        </Panel>

        <ChartPanel
          id="sentiment"
          className="col-span-12 xl:col-span-8"
          title="Sentiment dynamics"
          description="PASS records only. Average over 20 sessions and its trend; gaps are periods with no PASS news, not neutral sentiment."
          provenance={ILLU}
          legend={
            <Legend
              items={[
                { key: "a", label: "Average, 20 sessions", marker: <LineKey series={{ color: "var(--series-news)" }} /> },
                { key: "t", label: "Trend vs prior 40", marker: <LineKey series={{ color: "var(--accent-light)", dash: "4 3" }} /> },
              ]}
            />
          }
          table={
            <DataTable
              caption="Sentiment features by session (sessions with PASS news only)"
              head={["Session", "Average", "Trend", "Shock (z)"]}
              rows={[...sentiment]
                .reverse()
                .filter((p) => p.avg != null)
                .slice(0, 250)
                .map((p) => [session(p.date), num(p.avg, 2, true), p.trend == null ? DASH : num(p.trend, 2, true), p.shock == null ? DASH : num(p.shock, 2, true)])}
            />
          }
        >
          <SentimentDynamics points={sentiment} />
        </ChartPanel>

        <ChartPanel
          id="rank-history"
          className="col-span-12 xl:col-span-4"
          title="Rank history"
          description="Rank at each rebalance (LambdaMART). Gaps: not an EGX100 member then."
          provenance={ILLU}
          legend={
            <Legend
              items={[
                { key: "n", label: "+news", marker: <LineKey series={SERIES.news} /> },
                { key: "q", label: "Quant-only", marker: <LineKey series={SERIES.quant} /> },
                { key: "k", label: `Portfolio (top ${ctx.k})`, marker: <span aria-hidden className="inline-block size-2.5 rounded-[3px] border border-border" style={{ background: "var(--tint-violet)" }} /> },
              ]}
            />
          }
          table={
            <DataTable
              caption="Rank at each rebalance"
              head={["Rebalance", "+news", "Quant", "Members"]}
              rows={[...rankHistory].reverse().map((r) => [date(r.date), r.rankNews ?? DASH, r.rankQuant ?? DASH, r.members])}
            />
          }
        >
          <RankHistory points={rankHistory} k={ctx.k} asOf={asOf} />
        </ChartPanel>

        <ChartPanel
          id="events"
          className="col-span-12"
          title="Event timeline"
          description="Events extracted from PASS articles. ▲ positive, ▼ negative, ◆ mixed or unclear; the tail shows the expected horizon."
          provenance={ILLU}
          table={
            <DataTable
              caption="Events by session"
              head={["Session", "Event", "Direction", "Horizon"]}
              rows={[...events].reverse().map((e) => [session(e.date), EVENT_LABEL[e.type], e.direction, e.horizon])}
            />
          }
        >
          <EventTimeline events={events} from={newsFrom} to={asOf} />
        </ChartPanel>

        <Panel
          id="articles"
          className="col-span-12"
          title={`Articles (${int(articles.length)})`}
          description="Newest first, up to the as-of date. Titles, dates and links are real; route and sentiment are illustrative. Non-PASS articles never feed the features."
          provenance={MIXED}
          footnote={
            articles.length > 25 ? (
              <>
                Showing the latest 25.{" "}
                <Link href={`/news?company=${ticker}`} className="font-medium text-link hover:underline">
                  See all {int(articles.length)} in News
                </Link>
              </>
            ) : undefined
          }
        >
          <CompanyArticles ticker={ticker} items={articles.slice(0, 25)} />
        </Panel>
      </div>
    </>
  );
}

function CompanySkeleton() {
  return (
    <div className="grid grid-cols-12 gap-6" aria-busy="true" aria-label="Loading the company">
      <PanelSkeleton className="col-span-12 xl:col-span-8" height={320} />
      <PanelSkeleton className="col-span-12 xl:col-span-4" height={320} />
      <PanelSkeleton className="col-span-12 xl:col-span-8" height={280} />
      <PanelSkeleton className="col-span-12 xl:col-span-4" height={280} />
    </div>
  );
}
