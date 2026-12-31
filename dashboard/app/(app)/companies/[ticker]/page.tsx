import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ArrowLeft, ArrowRight, ExternalLink, GitCompareArrows } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PriceChart, RankHistoryChart, ToneMonthsChart } from "@/components/company/poc-charts";
import { Change, ToneTag } from "@/components/company/poc-parts";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { PanelSkeleton } from "@/components/data/states";
import { KpiTile } from "@/components/overview/kpi";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { WatchButton } from "@/components/workspace/watch-button";
import { getPocCompany, listPocCompanies } from "@/lib/data";
import type { PocCompanyDetail, Provenance } from "@/lib/data/schemas";
import { DASH, date, egp, int, month, pct, session } from "@/lib/format";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Company" };

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  note: "Real EGX prices, the risk models' daily ranks and reasons, and Laya news tone for the POC year (1 Aug 2021 to 31 Jul 2022).",
  sources: ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"],
};

const TABS = [
  { id: "summary", label: "Summary" },
  { id: "price", label: "Price" },
  { id: "risk", label: "Risk" },
  { id: "news", label: "News" },
] as const;
type Tab = (typeof TABS)[number]["id"];

const linkCls = "inline-flex items-center gap-1 text-dense font-medium text-link hover:underline";

export default function CompanyPage({ params, searchParams }: { params: Promise<{ ticker: string }>; searchParams: Promise<SearchParams> }) {
  return (
    <Suspense fallback={<PanelSkeleton height={560} />}>
      <CompanyBody params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function CompanyBody({ params, searchParams }: { params: Promise<{ ticker: string }>; searchParams: Promise<SearchParams> }) {
  const [{ ticker: raw }, query] = await Promise.all([params, searchParams]);
  const ticker = decodeURIComponent(raw).toUpperCase();
  const [result, list] = await Promise.all([getPocCompany(ticker), listPocCompanies()]);
  if (!result.ok && result.problem === "empty") notFound();
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  const detail = result.data;
  const { company: c } = detail;
  const tab: Tab = TABS.some((t) => t.id === query.tab) ? (query.tab as Tab) : "summary";
  const tickers = list.ok ? list.data.map((x) => x.ticker).sort() : [];
  const href = (t: string) => (t === "summary" ? `/companies/${c.ticker}` : `/companies/${c.ticker}?tab=${t}`);

  return (
    <>
      <Link href="/companies" className="mb-3 inline-flex items-center gap-1 text-dense text-muted-foreground hover:text-link">
        <ArrowLeft className="size-3.5" aria-hidden /> All companies
      </Link>
      <PageHeader
        title={<>{c.ticker} <span className="font-normal text-muted-foreground">· {c.nameEn}</span></>}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{c.industry}</span>
            {c.nameAr && <span dir="rtl" lang="ar" className="ar">{c.nameAr}</span>}
            <span className="num text-caption text-subtle">ISIN {c.isin}</span>
          </span>
        }
        provenance={REAL}
        actions={
          <>
            <Link
              href={`/companies/compare?${new URLSearchParams({ companies: c.ticker, company: c.ticker })}`}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface-1 px-3 text-[13px] font-medium text-text-2 hover:border-border-strong"
            >
              <GitCompareArrows className="size-4" aria-hidden />
              Compare<span className="sr-only"> {c.ticker} with other companies</span>
            </Link>
            <WatchButton ticker={c.ticker} />
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <SegmentedLinks label="Section" hideLabel options={[...TABS]} current={tab} href={href} />
        {tickers.length > 0 && (
          <nav aria-label="Other companies" className="flex flex-wrap gap-1">
            {tickers.map((t) => (
              <Link key={t} href={tab === "summary" ? `/companies/${t}` : `/companies/${t}?tab=${tab}`} aria-current={t === c.ticker ? "page" : undefined}
                className={cn("num rounded-md border px-1.5 py-0.5 text-[11px] font-medium", t === c.ticker ? "border-primary/60 bg-surface-3 text-foreground" : "border-transparent text-muted-foreground hover:border-border hover:text-foreground")}>
                {t}
              </Link>
            ))}
          </nav>
        )}
      </div>

      {tab === "summary" && <Summary d={detail} href={href} />}
      {tab === "price" && <PriceTab d={detail} />}
      {tab === "risk" && <RiskTab d={detail} />}
      {tab === "news" && <NewsTab d={detail} />}
    </>
  );
}

function Summary({ d, href }: { d: PocCompanyDetail; href: (t: string) => string }) {
  const { company: c, risk, news, prices } = d;
  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile label="Last close" provenance={REAL} value={egp(c.lastClose)} sub={c.lastDate ? `On ${session(c.lastDate)}.` : undefined} />
        <KpiTile label="Change over the year" provenance={REAL} value={<Change value={c.yearChange} className="text-[30px] leading-9 font-semibold [&_svg]:size-6" />} sub="1 Aug 2021 to 31 Jul 2022, adjusted for dividends and splits." />
        <KpiTile label="Risk level" provenance={REAL} value={risk ? <span className="flex items-center gap-2">#{risk.rank}<span className="text-[15px] font-normal text-muted-foreground">of {risk.companies}</span></span> : DASH}
          sub={risk ? <span className="flex flex-wrap items-center gap-1.5"><RiskLightTag light={risk.light} /> {LIGHTS[risk.light].meaning.toLowerCase()}.</span> : "No rank loaded."} />
        <KpiTile label="News" provenance={REAL} value={news.articles ? `${int(news.articles)} articles` : DASH} sub={news.articles ? `${pct(news.negativeShare, 0)} read as negative by Laya, on ${int(news.newsDays)} days.` : "No articles in the POC year (not the same as neutral news)."} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        {risk && (
          <Panel id="why" className="lg:col-span-2" title="Why it ranks here" description={`The price model after the close of ${session(risk.asOf)}, for the next 20 sessions.`}
            footnote={<Link href={href("risk")} className={linkCls}>Rank history and all reasons <ArrowRight className="size-3.5" aria-hidden /></Link>}>
            <p className="text-[15px] font-semibold text-foreground">{risk.reason}</p>
            <p className="mt-1 text-dense text-text-2">{risk.evidence}</p>
            <p className="mt-3 text-caption text-muted-foreground">The rank measures expected price swings, not expected profit or loss. Rank 1 is the company expected to swing the most.</p>
          </Panel>
        )}
        <Panel id="price-glance" className={risk ? "lg:col-span-3" : "lg:col-span-5"} title="Price over the year" description="Adjusted closing price, EGP."
          footnote={<Link href={href("price")} className={linkCls}>Price details <ArrowRight className="size-3.5" aria-hidden /></Link>}>
          <PriceChart prices={prices} height={180} />
        </Panel>
      </div>

      <Panel id="latest-news" title="Latest news" description="The three most recent articles about the company, with Laya's tone."
        footnote={<Link href={href("news")} className={linkCls}>News by month and more articles <ArrowRight className="size-3.5" aria-hidden /></Link>}>
        <Headlines items={news.latest.slice(0, 3)} />
      </Panel>
    </div>
  );
}

function PriceTab({ d }: { d: PocCompanyDetail }) {
  const { prices, company: c } = d;
  if (prices.length === 0) return <Panel><p className="text-dense text-muted-foreground">No usable prices for this company in the POC year.</p></Panel>;
  const hi = prices.reduce((a, b) => (b.adjClose > a.adjClose ? b : a));
  const lo = prices.reduce((a, b) => (b.adjClose < a.adjClose ? b : a));
  let peak = prices[0].adjClose;
  let drawdown = 0;
  for (const p of prices) {
    peak = Math.max(peak, p.adjClose);
    drawdown = Math.min(drawdown, p.adjClose / peak - 1);
  }
  const stats: [string, React.ReactNode, string][] = [
    ["Change over the year", <Change key="c" value={c.yearChange} />, "First to last session, adjusted."],
    ["Highest close", egp(hi.adjClose), session(hi.date)],
    ["Lowest close", egp(lo.adjClose), session(lo.date)],
    ["Largest fall from a peak", pct(drawdown, 1, true), "Worst drop from a previous high."],
    ["Trading sessions", int(prices.length), "Sessions with a usable price."],
  ];
  return (
    <div className="grid gap-6">
      <ChartPanel id="price" title="Adjusted closing price" description="Every session of the POC year, adjusted for dividends and splits so the moves are comparable. Hover for the price as traded."
        provenance={REAL}
        table={<DataTable caption="Daily closing price" head={["Session", "Adjusted close (EGP)", "Close as traded (EGP)"]}
          rows={[...prices].reverse().map((p) => [date(p.date), egp(p.adjClose), egp(p.close)])} />}
        footnote="Missing sessions are left as gaps; no price is filled in.">
        <PriceChart prices={prices} height={300} />
      </ChartPanel>
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {stats.map(([term, value, note]) => (
          <div key={term} className="rounded-lg border border-border bg-surface-1 p-3.5">
            <dt className="text-caption font-medium text-muted-foreground">{term}</dt>
            <dd className="num mt-1 text-[17px] font-semibold text-foreground">{value}</dd>
            <dd className="mt-0.5 text-caption text-subtle">{note}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function RiskTab({ d }: { d: PocCompanyDetail }) {
  const { risk, company: c } = d;
  if (!risk) return <RiskUnavailable problem="empty" />;
  const tested = risk.history.filter((h) => h.sentiment != null);
  const last = tested.at(-1);
  return (
    <div className="grid gap-6">
      <ChartPanel id="rank-history" title="Risk rank, day by day" description="Where each model placed the company among the 15, and where it actually ended up. Higher on the chart = riskier."
        provenance={REAL}
        table={<DataTable caption="Daily risk rank" head={["Session", "Price model", "Price + sentiment model", "Actual"]}
          rows={[...risk.history].reverse().map((h) => [date(h.date), h.price == null ? DASH : `#${h.price}`, h.sentiment == null ? DASH : `#${h.sentiment}`, h.actual == null ? DASH : `#${h.actual}`])} />}
        footnote={<>The price + sentiment model was tested on its own schedule{last ? <>, up to {session(last.date)}</> : null}, so it has no rank on some days. The actual rank is known only 20 sessions later, so the last weeks have none.</>}>
        <RankHistoryChart history={risk.history} />
      </ChartPanel>

      <Panel id="reasons" title={`What the price model saw on ${session(risk.asOf)}`} description="The model looks at four groups of price signals. The first line is the one that weighed most for this company."
        footnote={
          <span className="flex flex-wrap gap-x-5 gap-y-1">
            <Link href={`/explainability?date=${risk.asOf}&ticker=${c.ticker}`} className={linkCls}>See how each signal pushed the rank <ArrowRight className="size-3.5" aria-hidden /></Link>
            <Link href={`/risk-ranking?date=${risk.asOf}`} className={linkCls}>All 15 companies that day <ArrowRight className="size-3.5" aria-hidden /></Link>
          </span>
        }>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <RiskLightTag light={risk.light} />
          <span className="text-dense text-text-2">#{risk.rank} of {risk.companies} · <span className="font-medium text-foreground">{risk.reason}</span></span>
        </div>
        <ul className="grid gap-3 sm:grid-cols-2">
          {risk.notes.map((n) => (
            <li key={n.group} className="rounded-md border border-border/70 p-3">
              <div className="text-caption font-medium text-muted-foreground">{n.group}</div>
              <div className="mt-0.5 text-dense font-medium text-foreground">{n.headline}</div>
              <div className="mt-1 text-caption text-text-2">{n.evidence}</div>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function NewsTab({ d }: { d: PocCompanyDetail }) {
  const { news, company: c } = d;
  const totals = news.months.reduce((a, m) => ({ positive: a.positive + m.positive, neutral: a.neutral + m.neutral, negative: a.negative + m.negative }), { positive: 0, neutral: 0, negative: 0 });
  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {(["positive", "neutral", "negative"] as const).map((k) => (
          <div key={k} className="flex items-center justify-between rounded-lg border border-border bg-surface-1 p-3.5">
            <ToneTag tone={k} />
            <span className="text-dense text-text-2"><span className="num text-[17px] font-semibold text-foreground">{int(totals[k])}</span> articles{news.articles ? <span className="text-muted-foreground"> · {pct(totals[k] / news.articles, 0)}</span> : null}</span>
          </div>
        ))}
      </div>

      <ChartPanel id="tone-months" title="News tone by month" description="Articles about the company each month, split by the tone Laya read in them."
        provenance={REAL}
        table={<DataTable caption="Articles per month by tone" head={["Month", "Positive", "Neutral", "Negative"]}
          rows={news.months.map((m) => [month(`${m.month}-01`), int(m.positive), int(m.neutral), int(m.negative)])} />}
        footnote="A month without articles is empty, not neutral.">
        <ToneMonthsChart months={news.months} />
      </ChartPanel>

      <Panel id="headlines" title="Latest articles" description={`The ${news.latest.length} most recent of ${int(news.articles)}. Headline and link only; the full text stays with the publisher.`}
        footnote={
          <span className="flex flex-wrap gap-x-5 gap-y-1">
            <Link href={`/news?company=${c.ticker}`} className={linkCls}>Search all of {c.ticker}&apos;s articles <ArrowRight className="size-3.5" aria-hidden /></Link>
            <Link href={`/news-analysis/${c.ticker}`} className={linkCls}>Full news profile <ArrowRight className="size-3.5" aria-hidden /></Link>
          </span>
        }>
        <Headlines items={news.latest} />
      </Panel>
    </div>
  );
}

function Headlines({ items }: { items: PocCompanyDetail["news"]["latest"] }) {
  if (items.length === 0) return <p className="text-dense text-muted-foreground">No articles about this company in the POC year.</p>;
  return (
    <ul className="divide-y divide-border/60">
      {items.map((a) => (
        <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 first:pt-0 last:pb-0">
          <ToneTag tone={a.tone} />
          <span className="num text-caption whitespace-nowrap text-muted-foreground">{date(a.date)} · {a.source}</span>
          <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar group ms-auto flex min-w-0 max-w-full flex-1 basis-[280px] items-center justify-end gap-1.5 text-right text-dense text-text-2 hover:text-link">
            <span className="truncate group-hover:underline" title={a.title}>{a.title}</span>
            <ExternalLink className="size-3.5 shrink-0" aria-hidden />
            <span className="sr-only">(opens the publisher&apos;s site)</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
