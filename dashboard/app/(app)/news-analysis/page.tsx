import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { MessageSquareText, Zap } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Segmented } from "@/components/data/segmented";
import { PanelSkeleton } from "@/components/data/states";
import { PulseChart } from "@/components/news-analysis/charts";
import { eventType, MeterBar, NewsUnavailable, STATUS_LABEL } from "@/components/news-analysis/parts";
import { AgreementMatrix, CompanyTable, DisagreementList, EventTypes, PendingList } from "@/components/news-analysis/sections";
import { HeatTable, InShort, More, PhaseTabs } from "@/components/news-analysis/ux";
import { KpiTile } from "@/components/overview/kpi";
import { getNewsAnalysis } from "@/lib/data";
import type { NewsAnalysis, Provenance } from "@/lib/data/schemas";
import { date, int, monthShort, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";
import { arN, bi } from "@/lib/bi";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("insights.metaTitle") };
}

type SearchParams = Record<string, string | string[] | undefined>;
type View = "sentiment" | "events";

export default async function NewsAnalysisPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader title={tp("insights.title")} description={tp("insights.description")} />
      <PhaseTabs active={1} />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <Switchable searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Switchable({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const view: View = (await searchParams).view === "events" ? "events" : "sentiment";
  return (
    <>
      <Segmented
        label={bi("Choose what to see", "اختر ما تريد رؤيته")}
        value={view}
        className="mb-6"
        options={[
          { value: "sentiment", label: bi("News tone", "نبرة الأخبار"), hint: bi("How the news sounds", "كيف تبدو الأخبار"), href: "/news-analysis", icon: <MessageSquareText className="size-4 shrink-0" aria-hidden /> },
          { value: "events", label: bi("News events", "أحداث الأخبار"), hint: bi("What happened", "ماذا حدث"), href: "/news-analysis?view=events", icon: <Zap className="size-4 shrink-0" aria-hidden /> },
        ]}
      />
      <Body view={view} />
    </>
  );
}

async function Body({ view }: { view: View }) {
  const result = await getNewsAnalysis();
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  return view === "events" ? <EventsView data={result.data} /> : <SentimentView data={result.data} />;
}

function SentimentView({ data }: { data: NewsAnalysis }) {
  const { pulse, companies, blocks, coverage } = data;
  const negative = Object.fromEntries(pulse.companies.map((c) => [c.ticker, c.negativeShare]));
  const top = pulse.companies.reduce((a, c) => (c.articles > a.articles ? c : a), pulse.companies[0]);
  const mostNegative = pulse.companies.filter((c) => c.articles >= 20).reduce((a, c) => (c.negativeShare > a.negativeShare ? c : a), pulse.companies[0]);
  const byCoverage = [...coverage.rows].sort((a, b) => b.counts.reduce((x, y) => x + y, 0) - a.counts.reduce((x, y) => x + y, 0));
  const negShare = pulse.labelCounts.negative / pulse.articles;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          bi(`${pct(negShare, 0)} of ${int(pulse.articles)} articles read as negative, ${pct(pulse.labelCounts.positive / pulse.articles, 0)} as positive.`, `${pct(negShare, 0)} من ${arN(pulse.articles, "مقالة", "مقالات", "مقالتان")} بدت سلبية، و${pct(pulse.labelCounts.positive / pulse.articles, 0)} إيجابية.`),
          bi(`Coverage is uneven: ${top.ticker} has ${int(top.articles)} articles, some companies go months with none.`, `التغطية غير متساوية: لـ${top.ticker} ${int(top.articles)} مقالة، وتمر على بعض الشركات شهور بلا أي مقالة.`),
          bi(`${mostNegative.ticker} has the most negative coverage: ${pct(mostNegative.negativeShare, 0)} of its articles.`, `لـ${mostNegative.ticker} أكثر تغطية سلبية: ${pct(mostNegative.negativeShare, 0)} من مقالاتها.`),
        ]}
        note={bi("No news is shown as a gap, never as neutral.", "غياب الأخبار يظهر فراغًا، ولا يُعدّ محايدًا أبدًا.")}
      />

      <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-3">
        <KpiTile label={bi("Articles read", "المقالات المقروءة")} provenance={blocks.pulse} value={int(pulse.articles)} sub={bi(`${date(pulse.weeks[0]?.week)} to ${date(pulse.weeks.at(-1)?.week)}`, `من ${date(pulse.weeks[0]?.week)} إلى ${date(pulse.weeks.at(-1)?.week)}`)} />
        <KpiTile label={bi("Negative", "سلبية")} provenance={blocks.pulse} value={pct(negShare, 0)} sub={bi(`${int(pulse.labelCounts.negative)} articles`, `${arN(pulse.labelCounts.negative, "مقالة", "مقالات", "مقالتان")}`)} />
        <KpiTile label={bi("Positive", "إيجابية")} provenance={blocks.pulse} value={pct(pulse.labelCounts.positive / pulse.articles, 0)} sub={bi(`${int(pulse.labelCounts.positive)} articles`, `${arN(pulse.labelCounts.positive, "مقالة", "مقالات", "مقالتان")}`)} />
      </div>

      <ChartPanel
        id="news-pulse"
        title={bi("News tone, week by week", "نبرة الأخبار أسبوعًا بأسبوع")}
        description={bi("Positive articles above the line, negative below.", "المقالات الإيجابية فوق الخط، والسلبية تحته.")}
        provenance={blocks.pulse}
        table={<DataTable caption={bi("Weekly articles by news tone", "المقالات الأسبوعية حسب نبرة الأخبار")} head={bi(["Week", "Positive", "Neutral", "Negative"], ["الأسبوع", "إيجابية", "محايدة", "سلبية"])} rows={pulse.weeks.map((w) => [date(w.week), int(w.positive), int(w.neutral), int(w.negative)])} />}
      >
        <PulseChart weeks={pulse.weeks} />
      </ChartPanel>

      <div className="grid gap-6 main-xl:grid-cols-2">
        <Panel id="negative-concentration" title={bi("Negative share by company", "نسبة السلبي حسب الشركة")} description={bi("Percent of each company's articles read as negative.", "نسبة مقالات كل شركة التي بدت سلبية.")} provenance={blocks.pulse}>
          <ul className="grid gap-2">
            {pulse.companies.map((c) => (
              <li key={c.ticker} className="grid grid-cols-[4rem_1fr_5.5rem] items-center gap-3 text-dense">
                <span className="num font-medium text-foreground">{c.ticker}</span>
                <MeterBar value={Math.round(c.negativeShare * 100)} max={100} label={bi(`${c.ticker}: ${pct(c.negativeShare, 0)} negative of ${c.articles} articles`, `${c.ticker}: ${pct(c.negativeShare, 0)} سلبية من ${arN(c.articles, "مقالة", "مقالات", "مقالتان")}`)} />
                <span className="num text-end text-caption text-muted-foreground">{bi(`${int(c.articles)} articles`, `${arN(c.articles, "مقالة", "مقالات", "مقالتان")}`)}</span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel id="companies" title={bi("Company profiles", "ملفات الشركات")} description={bi("Click a company for its full news timeline.", "اختر شركة لترى سجل أخبارها كاملًا.")} provenance={blocks.pulse}>
          <CompanyTable companies={companies} negative={negative} events={false} />
        </Panel>
      </div>

      <Panel id="coverage" title={bi("Who gets covered, and when", "مَن تغطيه الأخبار، ومتى")} description={bi("Articles per company per month. Darker means more.", "المقالات لكل شركة في كل شهر. اللون الأغمق يعني أكثر.")} provenance={blocks.pulse}>
        <HeatTable caption={bi("Articles per company per month", "المقالات لكل شركة في كل شهر")} rowLabel={bi("Company", "الشركة")} columns={coverage.months} columnLabel={monthShort} rows={byCoverage.map((r) => ({ key: r.ticker, label: r.ticker, values: r.counts }))} />
      </Panel>
    </div>
  );
}

function EventsView({ data }: { data: NewsAnalysis }) {
  const { events, blocks, monthlyEvents, disagreements } = data;
  const maxStatus = Math.max(1, ...events.statuses.map((s) => s.count));
  const pendingCount = events.statuses.filter((s) => ["proposed", "announced", "approved"].includes(s.status)).reduce((a, s) => a + s.count, 0);
  const topType = events.types.reduce((a, t) => (t.count > a.count ? t : a), events.types[0]);
  const monthKeys = monthlyEvents.months.map((m) => String(m.month));
  const real = llmIsReal(blocks.events);
  const scope = events.scope;
  const mixed: Provenance = real
    ? { kind: "real", note: bi("Headlines, the news tone and the news events are all real.", "العناوين ونبرة الأخبار وأحداث الأخبار كلها حقيقية."), sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: bi("Headlines and the news tone are real; the news events are illustrative.", "العناوين ونبرة الأخبار حقيقية؛ أما أحداث الأخبار فتوضيحية."), sources: [...blocks.pulse.sources, ...blocks.events.sources] };

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          bi(`${int(events.eventRows)} business events found; ${topType?.label.toLowerCase()} is the most common.`, `وُجد ${arN(events.eventRows, "حدث", "أحداث", "حدثان")} أعمال؛ والأكثر شيوعًا: ${topType ? eventType(topType.label) : ""}.`),
          bi(`${int(pendingCount)} are still pending (proposed, announced or approved).`, `${int(pendingCount)} منها لم تكتمل بعد (مقترحة أو معلنة أو معتمدة).`),
          bi(`The tone reading and the event reading agree on the direction of ${pct(events.agreement.rate, 0)} of articles.`, `تتفق قراءة النبرة وقراءة الأحداث على الاتجاه في ${pct(events.agreement.rate, 0)} من المقالات.`),
        ]}
        note={
          real && scope
            ? bi(`Real events found by the AI. Only the ${int(scope.usedArticles)} articles that passed the quality checks count here; another ${int(scope.heldArticlesWithEvents)} articles with events are held for review and left out (see News quality checks).`, `أحداث حقيقية وجدها الذكاء الاصطناعي. لا تُحسب هنا إلا ${arN(scope.usedArticles, "مقالة", "مقالات", "مقالتان")} اجتازت فحوصات الجودة؛ و${arN(scope.heldArticlesWithEvents, "مقالة", "مقالات", "مقالتان")} أخرى فيها أحداث معلّقة للمراجعة ومستبعدة (راجع فحوصات جودة الأخبار).`)
            : bi("Preview: events are generated in the AI's exact output format from real headlines until the real output is loaded. Read them for layout, not conclusions.", "معاينة: الأحداث مولَّدة بصيغة مخرجات الذكاء الاصطناعي نفسها من عناوين حقيقية إلى أن تُحمَّل المخرجات الحقيقية. اقرأها لترى الشكل، لا لتستنتج.")
        }
      />

      <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-3">
        <KpiTile label={bi("Events found", "الأحداث التي وُجدت")} provenance={blocks.events} value={int(events.eventRows)} sub={real ? bi("approved articles, one per company named", "مقالات مقبولة، حدث لكل شركة مذكورة") : bi("one per company mentioned", "حدث لكل شركة مذكورة")} />
        <KpiTile label={bi("Still pending", "لم تكتمل بعد")} provenance={blocks.events} value={int(pendingCount)} sub={bi("not completed yet", "لم تكتمل بعد")} />
        <KpiTile label={bi("Tone and events agree", "اتفاق النبرة والأحداث")} provenance={blocks.events} value={pct(events.agreement.rate, 0)} sub={bi(`of ${int(events.agreement.pairs)} articles`, `من ${arN(events.agreement.pairs, "مقالة", "مقالات", "مقالتان")}`)} />
      </div>

      <div className="grid gap-6 main-xl:grid-cols-2">
        <Panel id="event-types" title={bi("Events by type", "الأحداث حسب النوع")} provenance={blocks.events}>
          <EventTypes types={events.types} />
        </Panel>
        <Panel id="event-status" title={bi("Where they stand", "أين وصلت")} description={bi("Proposed, announced and approved count as pending.", "المقترحة والمعلنة والمعتمدة تُعدّ غير مكتملة.")} provenance={blocks.events}>
          <ul className="grid gap-2">
            {events.statuses.map((s) => (
              <li key={s.status} className="grid grid-cols-[7rem_1fr] items-center gap-3 text-dense">
                <span className="text-foreground">{STATUS_LABEL[s.status] ?? s.status}</span>
                <MeterBar value={s.count} max={maxStatus} label={`${STATUS_LABEL[s.status]}: ${s.count}`} />
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      <Panel id="pending" title={bi("Pending developments", "تطورات لم تكتمل")} description={bi("The latest events not yet completed: news that may still move a company.", "أحدث الأحداث التي لم تكتمل بعد: أخبار قد تحرّك الشركة لاحقًا.")} provenance={blocks.events}>
        <PendingList pending={events.pending.slice(0, 5)} />
        {events.pending.length > 5 && <More label={bi(`Show ${Math.min(10, events.pending.length - 5)} more`, `اعرض ${Math.min(10, events.pending.length - 5)} أخرى`)} className="mt-3"><PendingList pending={events.pending.slice(5, 15)} /></More>}
      </Panel>

      <Panel id="event-mix" title={bi("Events month by month", "الأحداث شهرًا بشهر")} description={bi("Darker means more events of that type.", "اللون الأغمق يعني أحداثًا أكثر من هذا النوع.")} provenance={blocks.events}>
        <HeatTable caption={bi("News events by type and month", "أحداث الأخبار حسب النوع والشهر")} rowLabel={bi("Event type", "نوع الحدث")} columns={monthKeys} columnLabel={monthShort} rows={monthlyEvents.series.map((s) => ({ key: s.key, label: eventType(s.label), values: monthlyEvents.months.map((m) => Number(m[s.key] ?? 0)) }))} />
      </Panel>

      <Panel id="agreement" title={bi("Do the two readings agree?", "هل تتفق القراءتان؟")} description={bi("Rows: the article's tone. Columns: the direction of its events. The diagonal is agreement.", "الصفوف: نبرة المقالة. الأعمدة: اتجاه أحداثها. القطر يمثّل الاتفاق.")} provenance={blocks.events}>
        <div className="grid gap-6 main-lg:grid-cols-[minmax(0,22rem)_1fr]">
          <AgreementMatrix agreement={events.agreement} />
          <div className="grid content-start gap-3">
            <h3 className="text-dense font-semibold text-foreground">{bi("When they disagree", "حين تختلفان")}</h3>
            <DisagreementList items={disagreements.slice(0, 2)} />
            {disagreements.length > 2 && <More label={bi(`Show ${disagreements.length - 2} more examples`, `اعرض ${disagreements.length - 2} أمثلة أخرى`)}><DisagreementList items={disagreements.slice(2)} /></More>}
            <p className="text-caption text-muted-foreground">{mixed.note}</p>
          </div>
        </div>
      </Panel>
    </div>
  );
}
