import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { Newspaper } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { EmptyState, PanelSkeleton } from "@/components/data/states";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { FeedArticle, flagLookup } from "@/components/news/poc-feed";
import { ActiveFilters, Pagination } from "@/components/news/news-feed";
import { FeedFilters, type FeedFilterValues } from "@/components/news/poc-filters";
import { hrefWith, isIsoDate } from "@/lib/context";
import { getGuardrails, getNewsFeed } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int } from "@/lib/format";
import { arN, bi } from "@/lib/bi";
import { byLocale } from "@/lib/by-locale";
import { SOURCE_AR } from "@/i18n/data-ar";
import { redirect } from "next/navigation";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("articles.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";
const PAGE_SIZE = 25;
const TONES = ["positive", "neutral", "negative"] as const;
const TONE_LABEL = byLocale<Record<string, string>>({ positive: "Positive", neutral: "Neutral", negative: "Negative" }, () => ({ positive: "إيجابي", neutral: "محايد", negative: "سلبي" }));

const HEADER: Provenance = {
  kind: "real",
  note: "Real: the 1,803 articles about the 15 companies (Aug 2021 – Jul 2022), the news tone of each and the quality-check result of each.",
  sources: ["Amwal Al Ghad", "Al Mal", "Laya output", "Evaluation Layer v1.3"],
};

export default async function NewsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("articles.title")}
        description={tp("articles.description")}
        provenance={HEADER}
      />
      <Suspense fallback={<PanelSkeleton height={600} />}>
        <News searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function News({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const values: FeedFilterValues = {
    q: one(params.q).trim().slice(0, 120),
    company: /^[A-Za-z]{3,5}$/.test(one(params.company)) ? one(params.company).toUpperCase() : "",
    sentiment: (TONES as readonly string[]).includes(one(params.sentiment)) ? one(params.sentiment) : "",
    source: ["Al Mal", "Amwal Al Ghad"].includes(one(params.source)) ? one(params.source) : "",
    from: isIsoDate(one(params.from)) ? one(params.from) : "",
    to: isIsoDate(one(params.to)) ? one(params.to) : "",
    // Old links used ?flagged=1 for held articles; they now open the Review list.
    decision: ["PASS", "REVIEW"].includes(one(params.decision)) ? one(params.decision) : one(params.flagged) === "1" ? "REVIEW" : "",
  };
  const page = Math.max(1, Math.min(10_000, Number.parseInt(one(params.page), 10) || 1));

  const [result, quality] = await Promise.all([
    getNewsFeed({ ...values, page, pageSize: PAGE_SIZE }),
    getGuardrails(),
  ]);
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const feed = result.data;

  const info = new Map((quality.ok ? quality.data.companies : []).map((c) => [c.ticker, c]));
  const flags = flagLookup(quality.ok ? quality.data.guardrails : undefined);
  const names = Object.fromEntries([...info.values()].map((c) => [c.ticker, bi(c.nameEn ?? c.nameAr ?? c.ticker, c.nameAr ?? c.nameEn ?? c.ticker)]));
  // An unknown ticker in the URL is not one of the 15: ignore it rather than show an empty list.
  if (values.company && !(values.company in feed.facets.companies) && !info.has(values.company)) values.company = "";
  const companies = Object.keys({ ...feed.facets.companies, ...names })
    .map((t) => ({ ticker: t, name: names[t] ?? t, ar: info.get(t)?.nameAr ?? null, count: feed.facets.companies[t] ?? 0 }))
    .sort((a, b) => b.count - a.count || a.ticker.localeCompare(b.ticker));
  const pages = Math.max(1, Math.ceil(feed.total / PAGE_SIZE));
  // A page past the end (an old link, ?page=9999) opens the last page instead of an empty one (bug hunt round 2).
  if (feed.total > 0 && page > pages) redirect(hrefWith("/news", params, { page: String(pages) }));
  const allPass = quality.ok && !quality.data.decisions.REVIEW && !quality.data.decisions.REJECT;

  const drop = (key: keyof FeedFilterValues) => {
    const next: SearchParams = { ...params };
    delete next[key];
    delete next.page;
    return hrefWith("/news", next, {});
  };
  const chips = [
    values.q && { label: `“${values.q}”`, href: drop("q") },
    values.company && { label: `${values.company} · ${names[values.company] ?? ""}`, href: drop("company") },
    values.sentiment && { label: bi(`Tone: ${TONE_LABEL[values.sentiment]}`, `النبرة: ${TONE_LABEL[values.sentiment]}`), href: drop("sentiment") },
    values.source && { label: bi(values.source, SOURCE_AR[values.source] ?? values.source), href: drop("source") },
    values.from && { label: bi(`From ${date(values.from)}`, `من ${date(values.from)}`), href: drop("from") },
    values.to && { label: bi(`To ${date(values.to)}`, `إلى ${date(values.to)}`), href: drop("to") },
    values.decision && { label: values.decision === "PASS" ? bi("Pass only", "المقبول فقط") : bi("Held for review only", "المعلَّق للمراجعة فقط"), href: hrefWith("/news", Object.fromEntries(Object.entries(params).filter(([k]) => !["decision", "flagged", "page"].includes(k))), {}) },
  ].filter(Boolean) as { label: string; href: string }[];

  return (
    <div className="grid grid-cols-1 gap-6 main-xl:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="main-xl:sticky main-xl:top-[76px] main-xl:self-start">
        <Panel title={bi("Filters", "التصفية")} dense>
          <FeedFilters
            key={JSON.stringify(values)}
            values={values}
            companies={companies}
            sentiment={feed.facets.sentiment}
            sources={Object.entries(feed.facets.sources).map(([s, n]) => ({ value: s, label: s, count: n }))}
            decisions={feed.facets.decisions}
            minDate={feed.first ?? "2021-08-01"}
            maxDate={feed.last ?? "2022-07-31"}
          />
        </Panel>
      </aside>

      <Panel
        id="feed"
        title={bi(`${int(feed.total)} ${feed.total === 1 ? "article" : "articles"}`, arN(feed.total, "مقالة", "مقالات", "مقالتان"))}
        description={bi(`Newest first.${allPass ? " Every article passed the quality checks." : feed.facets.held ? ` ${int(feed.facets.held)} held for review; each shows why.` : ""}`, `الأحدث أولًا.${allPass ? " اجتاز كل مقال فحوصات الجودة." : feed.facets.held ? ` ${arN(feed.facets.held, "مقال معلَّق", "مقالات معلَّقة")} للمراجعة؛ ويوضح كل منها السبب.` : ""}`)}
        provenance={result.provenance}
        footnote={
          pages > 1 ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span>
                {bi(`Page ${Math.min(page, pages)} of ${int(pages)}`, `صفحة ${Math.min(page, pages)} من ${int(pages)}`)}
              </span>
              <Pagination page={Math.min(page, pages)} pages={pages} href={(p) => hrefWith("/news", params, { page: String(p) })} />
            </div>
          ) : undefined
        }
      >
        <ActiveFilters chips={chips} />
        {feed.items.length ? (
          <div className="divide-y divide-border/70">
            {feed.items.map((a) => (
              <FeedArticle key={a.id} a={a} names={names} info={flags} />
            ))}
          </div>
        ) : (
          <EmptyState icon={Newspaper} title={page > pages ? bi("No more results", "لا مزيد من النتائج") : bi("No articles match these filters", "لا توجد مقالات تطابق هذه التصفية")}>
            {bi("Try removing a filter, or widen the dates.", "جرّب إزالة أحد عوامل التصفية، أو وسّع نطاق التواريخ.")}
          </EmptyState>
        )}
      </Panel>
    </div>
  );
}
