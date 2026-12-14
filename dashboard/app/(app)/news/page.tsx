import type { Metadata } from "next";
import { Suspense } from "react";
import { Newspaper } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { EmptyState, PanelSkeleton } from "@/components/data/states";
import { ActiveFilters, NewsItem, Pagination } from "@/components/news/news-feed";
import { NewsFilters, type NewsFilterValues } from "@/components/news/news-filters";
import { hrefWith, resolveContext } from "@/lib/context";
import { getMeta, listCompanies, searchArticles } from "@/lib/data";
import type { ArticleQuery, EventType, Provenance, Route, SentimentLabel, SourceCode } from "@/lib/data/schemas";
import { date, int } from "@/lib/format";
import { EVENT_LABEL, SOURCE_LABEL } from "@/lib/labels";

export const metadata: Metadata = { title: "News" };

type SearchParams = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";
const PAGE_SIZE = 50;

const MIXED: Provenance = {
  kind: "mixed",
  note: "Articles, sources, dates, sessions and company tags are real. Route, sentiment and event chips are illustrative NLP outputs.",
  sources: ["Amwal Al Ghad", "Al Mal"],
};

const SENTIMENTS: { value: SentimentLabel; label: string }[] = [
  { value: "positive", label: "Positive" },
  { value: "neutral", label: "Neutral" },
  { value: "negative", label: "Negative" },
];
const ROUTES: { value: Route; label: string }[] = [
  { value: "PASS", label: "PASS (feeds features)" },
  { value: "REVIEW", label: "REVIEW (excluded)" },
  { value: "REJECT", label: "REJECT (excluded)" },
];
const ISO = /^\d{4}-\d{2}-\d{2}$/;

export default function NewsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="News"
        description="The real Arabic news feed, mapped to the EGX session each article can first affect. Titles and short excerpts only, with a link to the source."
        provenance={MIXED}
      />
      <Suspense fallback={<PanelSkeleton height={600} />}>
        <News searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function News({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const [{ data: meta }, { data: companies }] = await Promise.all([getMeta(), listCompanies()]);
  const ctx = resolveContext(params, meta);
  const tickers = new Set(companies.map((c) => c.ticker));

  // Validate every param; anything unknown is ignored rather than trusted.
  // Point-in-time cap: published before the as-of date (so every article's session is ≤ as-of and
  // the total is exact; an article published on the as-of day after 14:30 belongs to a later session).
  const maxDate = new Date(Date.parse(`${ctx.asOf}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10);
  const minDate = meta.newsRange.from;
  const pick = <T extends string>(v: string, allowed: readonly T[]) => (allowed.includes(v as T) ? (v as T) : "");
  const values: NewsFilterValues = {
    q: one(params.q).slice(0, 120),
    source: pick<SourceCode>(one(params.source), ["amwal", "almal"]),
    company: tickers.has(one(params.company).toUpperCase()) ? one(params.company).toUpperCase() : "",
    from: ISO.test(one(params.from)) ? one(params.from) : "",
    to: ISO.test(one(params.to)) && one(params.to) <= maxDate ? one(params.to) : "",
    sentiment: pick<SentimentLabel>(one(params.sentiment), ["positive", "neutral", "negative"]),
    event: pick<EventType>(one(params.event), Object.keys(EVENT_LABEL) as EventType[]),
    route: pick<Route>(one(params.route), ["PASS", "REVIEW", "REJECT"]),
    tagged: pick(one(params.tagged), ["tagged", "untagged"] as const),
  };
  const page = Math.max(1, Math.min(10_000, Number.parseInt(one(params.page), 10) || 1));

  const query: ArticleQuery = {
    q: values.q || undefined,
    source: (values.source || undefined) as SourceCode | undefined,
    ticker: values.company || undefined,
    from: values.from || undefined,
    to: values.to || maxDate,
    sentiment: (values.sentiment || undefined) as SentimentLabel | undefined,
    event: (values.event || undefined) as EventType | undefined,
    route: (values.route || undefined) as Route | undefined,
    tagged: (values.tagged || undefined) as "tagged" | "untagged" | undefined,
    page,
    pageSize: PAGE_SIZE,
  };
  const { data: result } = await searchArticles(query);
  const items = result.items;
  const pages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));

  const drop = (key: keyof NewsFilterValues) => {
    const next: SearchParams = { ...params };
    delete next[key];
    delete next.page;
    return hrefWith("/news", next, {});
  };
  const companyName = (t: string) => companies.find((c) => c.ticker === t)?.nameEn ?? t;
  const chips = [
    values.q && { label: `“${values.q}”`, href: drop("q") },
    values.company && { label: `${values.company} · ${companyName(values.company)}`, href: drop("company") },
    values.source && { label: SOURCE_LABEL[values.source as SourceCode], href: drop("source") },
    values.tagged && { label: values.tagged === "tagged" ? "Tagged" : "No company tag", href: drop("tagged") },
    values.from && { label: `From ${date(values.from)}`, href: drop("from") },
    values.to && { label: `To ${date(values.to)}`, href: drop("to") },
    values.sentiment && { label: `Sentiment: ${values.sentiment}`, href: drop("sentiment") },
    values.event && { label: `Event: ${EVENT_LABEL[values.event as EventType]}`, href: drop("event") },
    values.route && { label: `Route: ${values.route}`, href: drop("route") },
  ].filter(Boolean) as { label: string; href: string }[];

  const companyOptions = [...companies]
    .sort((a, b) => b.articlesTotal - a.articlesTotal)
    .map((c) => ({ value: c.ticker, label: c.nameEn ?? c.nameAr ?? c.ticker, ar: c.nameAr }));

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="xl:sticky xl:top-[76px] xl:self-start">
        <Panel title="Filters" dense>
          <NewsFilters
            key={JSON.stringify(values)}
            values={values}
            maxDate={maxDate}
            minDate={minDate}
            companies={companyOptions}
            sources={[
              { value: "almal", label: SOURCE_LABEL.almal },
              { value: "amwal", label: SOURCE_LABEL.amwal },
            ]}
            sentiments={SENTIMENTS}
            events={(Object.keys(EVENT_LABEL) as EventType[]).map((e) => ({ value: e, label: EVENT_LABEL[e] }))}
            routes={ROUTES}
          />
        </Panel>
      </aside>

      <Panel
        id="feed"
        title={`${int(result.total)} ${result.total === 1 ? "article" : "articles"}`}
        description={`Newest first, published before the as-of date (${date(ctx.asOf)}). Change the as-of date in the top bar to see later news.`}
        provenance={MIXED}
        footnote={
          pages > 1 ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span>
                Page {page} of {int(pages)}
              </span>
              <Pagination page={Math.min(page, pages)} pages={pages} href={(p) => hrefWith("/news", params, { page: String(p) })} />
            </div>
          ) : undefined
        }
      >
        <ActiveFilters chips={chips} />
        {items.length ? (
          <div className="divide-y divide-border/70">
            {items.map((a) => (
              <NewsItem key={a.id} a={a} />
            ))}
          </div>
        ) : (
          <EmptyState icon={Newspaper} title={page > pages ? "No more results" : "No articles match these filters"}>
            {values.sentiment ? "Sentiment filters only match PASS records. " : ""}Try removing a filter, or widen the dates.
          </EmptyState>
        )}
      </Panel>
    </div>
  );
}
