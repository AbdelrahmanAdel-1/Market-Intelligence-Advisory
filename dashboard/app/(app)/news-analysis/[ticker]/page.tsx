import type { Metadata } from "next";
import { ArabicSource } from "@/components/news/arabic-source";
import { getLocale, getTranslations } from "next-intl/server";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ArrowLeft, ArrowUpRight, PauseCircle } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { RankTimeline, SentimentBars } from "@/components/news-analysis/charts";
import { MeterBar, NewsUnavailable, PolarityTag } from "@/components/news-analysis/parts";
import { AgreementMatrix, EventLine } from "@/components/news-analysis/sections";
import { KpiTile } from "@/components/overview/kpi";
import { getNewsAnalysis, getNewsCompany } from "@/lib/data";
import type { NewsCompany, Provenance } from "@/lib/data/schemas";
import { DASH, date, int, num, pct, session } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";
import { cn } from "@/lib/utils";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("newsProfile.title") };
}

const ARTICLES_SHOWN = 40;

export default function NewsCompanyPage({ params }: { params: Promise<{ ticker: string }> }) {
  return (
    <Suspense fallback={<PanelSkeleton height={720} />}>
      <NewsCompanyBody params={params} />
    </Suspense>
  );
}

async function NewsCompanyBody({ params }: { params: Promise<{ ticker: string }> }) {
  const ticker = decodeURIComponent((await params).ticker).toUpperCase();
  const [result, overview] = await Promise.all([getNewsCompany(ticker), getNewsAnalysis()]);
  if (!result.ok && result.problem === "empty" && overview.ok) notFound();
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { company, blocks, days, articles, profile } = result.data;
  const tickers = overview.ok ? overview.data.companies.map((c) => c.ticker).sort() : [];
  const latest = days.at(-1);
  const [tp, tn, locale] = await Promise.all([getTranslations("pages"), getTranslations("nav"), getLocale()]);
  const name = (locale === "ar" ? company.nameAr ?? company.nameEn : company.nameEn ?? company.nameAr) ?? company.ticker;
  const real = llmIsReal(blocks.events);
  const held = articles.filter((a) => a.decision && a.decision !== "PASS" && a.events.length > 0).length;
  const mixed: Provenance = real
    ? { kind: "real", note: "Headlines, dates, links, Laya labels and JAIS events are real. Events of articles held for review are shown but not counted.", sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: "Headlines, dates, links and Laya labels are real. Events under each headline are illustrative until the JAIS output is loaded.", sources: [...blocks.pulse.sources, ...blocks.events.sources] };

  return (
    <>
      <Link href="/news-analysis" className="mb-3 inline-flex items-center gap-1 text-dense text-muted-foreground hover:text-link">
        <ArrowLeft className="size-3.5" aria-hidden /> {tn("insights")}
      </Link>
      <PageHeader
        title={<>{company.ticker} <span className="font-normal text-muted-foreground">· {name}</span></>}
        description={tp("newsProfile.description")}
      />
      <nav aria-label="Other companies" className="mb-6 flex flex-wrap gap-1.5">
        {tickers.map((t) => (
          <Link key={t} href={`/news-analysis/${t}`} aria-current={t === ticker ? "page" : undefined}
            className={cn("num rounded-md border px-2 py-1 text-[12px] font-medium", t === ticker ? "border-[var(--series-news)] text-foreground" : "border-border text-muted-foreground hover:text-foreground")}>
            {t}
          </Link>
        ))}
      </nav>

      <div className="grid gap-6">
        <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-2 main-xl:grid-cols-4">
          <KpiTile label="Latest volatility rank" provenance={blocks.research} value={latest ? `#${latest.rank} of 15` : DASH} sub={latest ? `After the close of ${session(latest.date)}, for the next 20 sessions.` : undefined} />
          <KpiTile label="News coverage" provenance={blocks.pulse} value={`${int(profile.articles)} articles`} sub={`on ${int(profile.newsDays)} of ${int(days.length)} ranked days.`} />
          <KpiTile label="Negative articles" provenance={blocks.pulse} value={pct(profile.negativeShare, 0)} sub="Share of this company's articles that read as negative." />
          <KpiTile label="Pending developments" provenance={blocks.events} value={int(profile.pendingEvents)} sub={`${int(profile.events)} events extracted, ${int(profile.riskSignals)} flagged as risk signals.`} />
        </div>

        <ChartPanel
          id="timeline"
          title="Volatility rank and news sentiment"
          description="Top: the price model's volatility rank and what actually happened. Bottom: net news tone on days with news."
          provenance={blocks.pulse}
          table={<DataTable caption="Daily rank and sentiment" head={["Session", "Predicted rank", "Actual rank", "Articles", "Net sentiment"]}
            rows={[...days].reverse().map((d) => [date(d.date), `#${d.rank}`, d.actualRank == null ? DASH : `#${d.actualRank}`, d.articles ? int(d.articles) : DASH, num(d.netSentiment, 2, true)])} />}
          footnote="Gaps in the sentiment bars are days without news, not neutral days. The actual rank is known only 20 sessions later, so the last weeks have none."
        >
          <RankTimeline days={days} />
          <div className="mt-4 mb-1 text-caption text-muted-foreground">Net news tone (positive minus negative), per day</div>
          <SentimentBars days={days} kind="laya" />
        </ChartPanel>

        <CalmWatch profile={profile} provenance={blocks.research} />

        <div className="grid gap-6 main-xl:grid-cols-3">
          <Panel id="events-timeline" className="main-xl:col-span-2" title="Event sentiment over time" description="Confidence-weighted direction of the events the AI found for this company, per day, from approved articles only." provenance={blocks.events}>
            <SentimentBars days={days} kind="events" />
            <ul className="mt-4 grid gap-2">
              {profile.eventTypes.map((t) => (
                <li key={t.type} className="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3 text-dense">
                  <span className="truncate text-foreground">{t.label}</span>
                  <MeterBar value={t.count} max={Math.max(1, ...profile.eventTypes.map((e) => e.count))} label={`${t.label}: ${t.count} events`} />
                </li>
              ))}
            </ul>
          </Panel>
          <Panel id="company-agreement" title="Tone and events for this company" description="Each article's tone against the direction of its events for this company." provenance={blocks.events}>
            <AgreementMatrix agreement={profile.agreement} />
          </Panel>
        </div>

        <Panel id="articles" title="Articles and what was extracted" description={`Newest first${articles.length > ARTICLES_SHOWN ? `, latest ${ARTICLES_SHOWN} of ${articles.length}` : ""}. One AI step reads the tone; another says what happened.${held ? ` ${held} articles are held for review: their events are shown but not counted.` : ""}`} provenance={mixed}>
          <ArticleList articles={articles.slice(0, ARTICLES_SHOWN)} />
        </Panel>
      </div>
    </>
  );
}

/** The one stable hint from the research: news on a day the model rates this company calm. */
function CalmWatch({ profile, provenance }: { profile: NewsCompany["profile"]; provenance: Provenance }) {
  const { calmNewsDays, calmNewsNextDayRiskiest3: withNews, calmQuietNextDayRiskiest3: quiet } = profile;
  return (
    <Panel id="calm-watch" title="When the model says calm but there is news" description="Days the price model ranked this company 8th to 15th (calm). How often it was among the 3 most volatile the next session, with and without news that day." provenance={provenance}
      footnote="Across all 15 companies, news on a calm-ranked day meant about half a place higher in the next session's volatility ranking than the model said. Per company the counts are small, so read this as context, not a forecast.">
      {calmNewsDays === 0 ? (
        <p className="text-dense text-muted-foreground">The model never ranked this company calm on a day with news, so there is nothing to compare.</p>
      ) : (
        <dl className="grid gap-4 main-sm:grid-cols-3">
          <div><dt className="text-caption text-muted-foreground">Calm-ranked days with news</dt><dd className="num text-[20px] font-semibold text-foreground">{int(calmNewsDays)}</dd></div>
          <div><dt className="text-caption text-muted-foreground">Next session among the 3 most volatile, with news</dt><dd className="num text-[20px] font-semibold text-foreground">{pct(withNews, 0)}</dd></div>
          <div><dt className="text-caption text-muted-foreground">Same, on calm days without news</dt><dd className="num text-[20px] font-semibold text-foreground">{pct(quiet, 0)}</dd></div>
        </dl>
      )}
    </Panel>
  );
}

function ArticleList({ articles }: { articles: NewsCompany["articles"] }) {
  if (!articles.length) return <p className="text-dense text-muted-foreground">No articles about this company in the study year.</p>;
  return (
    <ul className="divide-y divide-border">
      {articles.map((a) => (
        <li key={a.id} className="grid gap-2 py-3 first:pt-0 main-md:grid-cols-[9rem_1fr]">
          <div className="text-caption text-muted-foreground">
            <div className="num text-dense text-foreground">{date(a.date)}</div>
            {a.source}
            <ArabicSource className="ms-1.5" />
          </div>
          <div className="grid gap-2">
            <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar flex items-start justify-end gap-1 text-right text-body text-foreground hover:text-link hover:underline">
              <span>{a.title}</span>
              <ArrowUpRight className="mt-1 size-3.5 shrink-0" aria-hidden />
            </a>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">Tone <PolarityTag polarity={a.laya.label} /></span>
              <span className="num">positive {pct(a.laya.positive, 0)} · neutral {pct(a.laya.neutral, 0)} · negative {pct(a.laya.negative, 0)}</span>
              <span className="inline-flex items-center gap-1.5">Events overall <PolarityTag polarity={a.llmPolarity} /></span>
              {a.decision && a.decision !== "PASS" && a.events.length > 0 && (
                <span className="inline-flex items-center gap-1 rounded-sm bg-warn-bg px-1.5 py-0.5 text-[12px] font-medium text-warn">
                  <PauseCircle className="size-3.5" aria-hidden /> Held for review: not counted
                </span>
              )}
            </div>
            {a.events.length > 0 && (
              <ul className={cn("grid gap-2 border-s-2 ps-3", a.decision && a.decision !== "PASS" ? "border-dashed border-warn/60 opacity-80" : "border-border")}>
                {a.events.map((e, i) => <li key={i}><EventLine event={e} hideEvidence={e.evidence.trim() === a.title.trim()} /></li>)}
              </ul>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
