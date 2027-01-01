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
import { arN, bi } from "@/lib/bi";
import { eventType } from "@/components/news-analysis/parts";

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
    ? { kind: "real", note: bi("Headlines, dates, links, news tone and news events are real. Events of articles held for review are shown but not counted.", "العناوين والتواريخ والروابط ونبرة الأخبار وأحداث الأخبار حقيقية. أحداث المقالات المعلّقة للمراجعة معروضة لكنها غير محسوبة."), sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: bi("Headlines, dates, links and news tone are real. Events under each headline are illustrative until the real output is loaded.", "العناوين والتواريخ والروابط ونبرة الأخبار حقيقية. الأحداث تحت كل عنوان توضيحية إلى أن تُحمَّل المخرجات الحقيقية."), sources: [...blocks.pulse.sources, ...blocks.events.sources] };

  return (
    <>
      <Link href="/news-analysis" className="mb-3 inline-flex items-center gap-1 text-dense text-muted-foreground hover:text-link">
        <ArrowLeft className="size-3.5 rtl:-scale-x-100" aria-hidden /> {tn("insights")}
      </Link>
      <PageHeader
        title={<>{company.ticker} <span className="font-normal text-muted-foreground">· {name}</span></>}
        description={tp("newsProfile.description")}
      />
      <nav aria-label={bi("Other companies", "شركات أخرى")} className="mb-6 flex flex-wrap gap-1.5">
        {tickers.map((t) => (
          <Link key={t} href={`/news-analysis/${t}`} aria-current={t === ticker ? "page" : undefined}
            className={cn("tap num justify-center rounded-md border px-2 py-1 text-[12px] font-medium", t === ticker ? "border-[var(--series-news)] text-foreground" : "border-border text-muted-foreground hover:text-foreground")}>
            {t}
          </Link>
        ))}
      </nav>

      <div className="grid gap-6">
        <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-2 main-xl:grid-cols-4">
          <KpiTile label={bi("Latest volatility rank", "آخر ترتيب للتذبذب")} provenance={blocks.research} value={latest ? bi(`#${latest.rank} of 15`, `#${latest.rank} من 15`) : DASH} sub={latest ? bi(`After the close of ${session(latest.date)}, for the next 20 trading days.`, `بعد إغلاق ${session(latest.date)}، لأيام التداول الـ20 التالية.`) : undefined} />
          <KpiTile label={bi("News coverage", "التغطية الإخبارية")} provenance={blocks.pulse} value={bi(`${int(profile.articles)} articles`, arN(profile.articles, "مقالة", "مقالات", "مقالتان"))} sub={bi(`in the study year. News on ${int(profile.newsDays)} of the ${int(days.length)} ranked days (from ${date(days[0]?.date)}).`, `في سنة الدراسة. أخبار في ${int(profile.newsDays)} من ${int(days.length)} يومًا مرتّبًا (من ${date(days[0]?.date)}).`)} />
          <KpiTile label={bi("Negative articles", "المقالات السلبية")} provenance={blocks.pulse} value={pct(profile.negativeShare, 0)} sub={bi("Share of this company's articles that read as negative.", "نسبة مقالات هذه الشركة التي بدت سلبية.")} />
          <KpiTile label={bi("Pending developments", "تطورات لم تكتمل")} provenance={blocks.events} value={int(profile.pendingEvents)} sub={bi(`${int(profile.events)} events extracted, ${int(profile.riskSignals)} flagged as risk signals.`, `${arN(profile.events, "حدث", "أحداث", "حدثان")} مستخرجة، منها ${int(profile.riskSignals)} معلّمة إشارات خطر.`)} />
        </div>

        <ChartPanel
          id="timeline"
          title={bi("Volatility rank and news tone", "ترتيب التذبذب ونبرة الأخبار")}
          description={bi("Top: the price model's volatility rank and what actually happened. Bottom: net news tone on days with news.", "في الأعلى: ترتيب التذبذب في نموذج السعر وما حدث فعلًا. في الأسفل: صافي نبرة الأخبار في الأيام التي فيها أخبار.")}
          provenance={blocks.pulse}
          table={<DataTable caption={bi("Daily rank and news tone", "الترتيب اليومي ونبرة الأخبار")} head={bi(["Trading day", "Predicted rank", "Actual rank", "Articles", "Net tone"], ["يوم التداول", "الترتيب المتوقع", "الترتيب الفعلي", "المقالات", "صافي النبرة"])}
            rows={[...days].reverse().map((d) => [date(d.date), `#${d.rank}`, d.actualRank == null ? DASH : `#${d.actualRank}`, d.articles ? int(d.articles) : DASH, num(d.netSentiment, 2, true)])} />}
          footnote={bi("Gaps in the tone bars are days without news, not neutral days. The actual rank is known only 20 trading days later, so the last weeks have none.", "الفراغات في أعمدة النبرة أيام بلا أخبار، وليست أيامًا محايدة. الترتيب الفعلي لا يُعرف إلا بعد 20 يوم تداول، لذا لا يظهر في الأسابيع الأخيرة.")}
        >
          <RankTimeline days={days} />
          <div className="mt-4 mb-1 text-caption text-muted-foreground">{bi("Net news tone (positive minus negative), per day", "صافي نبرة الأخبار (الإيجابي ناقص السلبي)، لكل يوم")}</div>
          <SentimentBars days={days} kind="laya" />
        </ChartPanel>

        <CalmWatch profile={profile} provenance={blocks.research} />

        <div className="grid gap-6 main-xl:grid-cols-3">
          <Panel id="events-timeline" className="main-xl:col-span-2" title={bi("Event tone over time", "نبرة الأحداث عبر الزمن")} description={bi("Confidence-weighted direction of the events the AI found for this company, per day, from approved articles only.", "اتجاه الأحداث التي وجدها الذكاء الاصطناعي لهذه الشركة، موزونًا بالثقة، لكل يوم، من المقالات المقبولة فقط.")} provenance={blocks.events}>
            <SentimentBars days={days} kind="events" />
            <ul className="mt-4 grid gap-2">
              {profile.eventTypes.map((t) => (
                <li key={t.type} className="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3 text-dense">
                  <span className="truncate text-foreground">{eventType(t.label)}</span>
                  <MeterBar value={t.count} max={Math.max(1, ...profile.eventTypes.map((e) => e.count))} label={bi(`${t.label}: ${t.count} events`, `${eventType(t.label)}: ${arN(t.count, "حدث", "أحداث", "حدثان")}`)} />
                </li>
              ))}
            </ul>
          </Panel>
          <Panel id="company-agreement" title={bi("Tone and events for this company", "النبرة والأحداث لهذه الشركة")} description={bi("Each article's tone against the direction of its events for this company.", "نبرة كل مقالة مقابل اتجاه أحداثها لهذه الشركة.")} provenance={blocks.events}>
            <AgreementMatrix agreement={profile.agreement} />
          </Panel>
        </div>

        <Panel id="articles" title={bi("Articles and what was extracted", "المقالات وما استُخرج منها")} description={bi(
          `Newest first${articles.length > ARTICLES_SHOWN ? `, latest ${ARTICLES_SHOWN} of ${articles.length}` : ""}. One AI step reads the tone; another says what happened.${held ? ` ${held} articles are held for review: their events are shown but not counted.` : ""}`,
          `الأحدث أولًا${articles.length > ARTICLES_SHOWN ? `، آخر ${ARTICLES_SHOWN} من ${articles.length}` : ""}. خطوة من الذكاء الاصطناعي تقرأ النبرة؛ وأخرى تقول ماذا حدث.${held ? ` ${arN(held, "مقالة معلّقة", "مقالات معلّقة", "مقالتان معلّقتان")} للمراجعة: أحداثها معروضة لكنها غير محسوبة.` : ""}`,
        )} provenance={mixed}>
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
    <Panel id="calm-watch" title={bi("When the model says calm but there is news", "حين يقول النموذج هدوء لكن هناك أخبار")} description={bi("Days the price model ranked this company 8th to 15th (calm). How often it was among the 3 most volatile the next trading day, with and without news that day.", "الأيام التي رتّب فيها نموذج السعر هذه الشركة من 8 إلى 15 (هادئة). كم مرة كانت بين الثلاث الأكثر تذبذبًا في يوم التداول التالي، مع أخبار ذلك اليوم وبدونها.")} provenance={provenance}
      footnote={bi("Across all 15 companies, news on a calm-ranked day meant about half a place higher in the next trading day's volatility ranking than the model said. Per company the counts are small, so read this as context, not a forecast.", "عبر الشركات الـ15 كلها، عنت الأخبار في يوم مرتّب هادئًا نحو نصف مركز أعلى في ترتيب تذبذب يوم التداول التالي مما قال النموذج. الأعداد لكل شركة صغيرة، فاقرأ هذا سياقًا، لا توقعًا.")}>
      {calmNewsDays === 0 ? (
        <p className="text-dense text-muted-foreground">{bi("The model never ranked this company calm on a day with news, so there is nothing to compare.", "لم يرتّب النموذج هذه الشركة هادئة في يوم فيه أخبار قط، فلا شيء للمقارنة.")}</p>
      ) : (
        <dl className="grid gap-4 main-sm:grid-cols-3">
          <div><dt className="text-caption text-muted-foreground">{bi("Calm-ranked days with news", "أيام مرتّبة هادئة فيها أخبار")}</dt><dd className="num text-[20px] font-semibold text-foreground">{int(calmNewsDays)}</dd></div>
          <div><dt className="text-caption text-muted-foreground">{bi("Next trading day among the 3 most volatile, with news", "يوم التداول التالي بين الثلاث الأكثر تذبذبًا، مع أخبار")}</dt><dd className="num text-[20px] font-semibold text-foreground">{pct(withNews, 0)}</dd></div>
          <div><dt className="text-caption text-muted-foreground">{bi("Same, on calm days without news", "الشيء نفسه، في أيام هادئة بلا أخبار")}</dt><dd className="num text-[20px] font-semibold text-foreground">{pct(quiet, 0)}</dd></div>
        </dl>
      )}
    </Panel>
  );
}

function ArticleList({ articles }: { articles: NewsCompany["articles"] }) {
  if (!articles.length) return <p className="text-dense text-muted-foreground">{bi("No articles about this company in the study year.", "لا مقالات عن هذه الشركة في سنة الدراسة.")}</p>;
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
            <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar flex items-start justify-start gap-1 text-start text-body text-foreground hover:text-link hover:underline">
              <span>{a.title}</span>
              <ArrowUpRight className="mt-1 size-3.5 shrink-0" aria-hidden />
            </a>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">{bi("Tone", "النبرة")} <PolarityTag polarity={a.laya.label} /></span>
              <span className="num">{bi(`positive ${pct(a.laya.positive, 0)} · neutral ${pct(a.laya.neutral, 0)} · negative ${pct(a.laya.negative, 0)}`, `إيجابية ${pct(a.laya.positive, 0)} · محايدة ${pct(a.laya.neutral, 0)} · سلبية ${pct(a.laya.negative, 0)}`)}</span>
              <span className="inline-flex items-center gap-1.5">{bi("Events overall", "الأحداث إجمالًا")} <PolarityTag polarity={a.llmPolarity} /></span>
              {a.decision && a.decision !== "PASS" && a.events.length > 0 && (
                <span className="inline-flex items-center gap-1 rounded-sm bg-warn-bg px-1.5 py-0.5 text-[12px] font-medium text-warn">
                  <PauseCircle className="size-3.5" aria-hidden /> {bi("Held for review: not counted", "معلّقة للمراجعة: غير محسوبة")}
                </span>
              )}
            </div>
            {a.events.length > 0 && (
              <ul className={cn("grid gap-2 border-s-2 ps-3", a.decision && a.decision !== "PASS" ? "border-dashed border-warn/60" : "border-border")}>
                {a.events.map((e, i) => <li key={i}><EventLine event={e} hideEvidence={e.evidence.trim() === a.title.trim()} /></li>)}
              </ul>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
