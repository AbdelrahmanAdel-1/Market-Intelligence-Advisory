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
import { MeterBar, NewsUnavailable, STATUS_LABEL } from "@/components/news-analysis/parts";
import { AgreementMatrix, CompanyTable, DisagreementList, EventTypes, PendingList } from "@/components/news-analysis/sections";
import { HeatTable, InShort, More, PhaseTabs } from "@/components/news-analysis/ux";
import { KpiTile } from "@/components/overview/kpi";
import { getNewsAnalysis } from "@/lib/data";
import type { NewsAnalysis, Provenance } from "@/lib/data/schemas";
import { date, int, monthShort, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";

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
        label="Choose what to see"
        value={view}
        className="mb-6"
        options={[
          { value: "sentiment", label: "News tone", hint: "How the news sounds", href: "/news-analysis", icon: <MessageSquareText className="size-4 shrink-0" aria-hidden /> },
          { value: "events", label: "News events", hint: "What happened", href: "/news-analysis?view=events", icon: <Zap className="size-4 shrink-0" aria-hidden /> },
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
          <>{pct(negShare, 0)} of {int(pulse.articles)} articles read as negative, {pct(pulse.labelCounts.positive / pulse.articles, 0)} as positive.</>,
          <>Coverage is uneven: {top.ticker} has {int(top.articles)} articles, some companies go months with none.</>,
          <>{mostNegative.ticker} has the most negative coverage: {pct(mostNegative.negativeShare, 0)} of its articles.</>,
        ]}
        note="No news is shown as a gap, never as neutral."
      />

      <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-3">
        <KpiTile label="Articles read" provenance={blocks.pulse} value={int(pulse.articles)} sub={`${date(pulse.weeks[0]?.week)} to ${date(pulse.weeks.at(-1)?.week)}`} />
        <KpiTile label="Negative" provenance={blocks.pulse} value={pct(negShare, 0)} sub={`${int(pulse.labelCounts.negative)} articles`} />
        <KpiTile label="Positive" provenance={blocks.pulse} value={pct(pulse.labelCounts.positive / pulse.articles, 0)} sub={`${int(pulse.labelCounts.positive)} articles`} />
      </div>

      <ChartPanel
        id="news-pulse"
        title="News tone, week by week"
        description="Positive articles above the line, negative below."
        provenance={blocks.pulse}
        table={<DataTable caption="Weekly articles by news tone" head={["Week", "Positive", "Neutral", "Negative"]} rows={pulse.weeks.map((w) => [date(w.week), int(w.positive), int(w.neutral), int(w.negative)])} />}
      >
        <PulseChart weeks={pulse.weeks} />
      </ChartPanel>

      <div className="grid gap-6 main-xl:grid-cols-2">
        <Panel id="negative-concentration" title="Negative share by company" description="Percent of each company's articles read as negative." provenance={blocks.pulse}>
          <ul className="grid gap-2">
            {pulse.companies.map((c) => (
              <li key={c.ticker} className="grid grid-cols-[4rem_1fr_5.5rem] items-center gap-3 text-dense">
                <span className="num font-medium text-foreground">{c.ticker}</span>
                <MeterBar value={Math.round(c.negativeShare * 100)} max={100} label={`${c.ticker}: ${pct(c.negativeShare, 0)} negative of ${c.articles} articles`} />
                <span className="num text-right text-caption text-muted-foreground">{int(c.articles)} articles</span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel id="companies" title="Company profiles" description="Click a company for its full news timeline." provenance={blocks.pulse}>
          <CompanyTable companies={companies} negative={negative} events={false} />
        </Panel>
      </div>

      <Panel id="coverage" title="Who gets covered, and when" description="Articles per company per month. Darker means more." provenance={blocks.pulse}>
        <HeatTable caption="Articles per company per month" rowLabel="Company" columns={coverage.months} columnLabel={monthShort} rows={byCoverage.map((r) => ({ key: r.ticker, label: r.ticker, values: r.counts }))} />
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
    ? { kind: "real", note: "Headlines, the news tone and the news events are all real.", sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: "Headlines and the news tone are real; the news events are illustrative.", sources: [...blocks.pulse.sources, ...blocks.events.sources] };

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          <>{int(events.eventRows)} business events found; {topType?.label.toLowerCase()} is the most common.</>,
          <>{int(pendingCount)} are still pending (proposed, announced or approved).</>,
          <>The tone reading and the event reading agree on the direction of {pct(events.agreement.rate, 0)} of articles.</>,
        ]}
        note={
          real && scope
            ? `Real events found by the AI. Only the ${int(scope.usedArticles)} articles that passed the quality checks count here; another ${int(scope.heldArticlesWithEvents)} articles with events are held for review and left out (see News quality checks).`
            : "Preview: events are generated in the AI's exact output format from real headlines until the real output is loaded. Read them for layout, not conclusions."
        }
      />

      <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-3">
        <KpiTile label="Events found" provenance={blocks.events} value={int(events.eventRows)} sub={real ? "approved articles, one per company named" : "one per company mentioned"} />
        <KpiTile label="Still pending" provenance={blocks.events} value={int(pendingCount)} sub="not completed yet" />
        <KpiTile label="Tone and events agree" provenance={blocks.events} value={pct(events.agreement.rate, 0)} sub={`of ${int(events.agreement.pairs)} articles`} />
      </div>

      <div className="grid gap-6 main-xl:grid-cols-2">
        <Panel id="event-types" title="Events by type" provenance={blocks.events}>
          <EventTypes types={events.types} />
        </Panel>
        <Panel id="event-status" title="Where they stand" description="Proposed, announced and approved count as pending." provenance={blocks.events}>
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

      <Panel id="pending" title="Pending developments" description="The latest events not yet completed: news that may still move a company." provenance={blocks.events}>
        <PendingList pending={events.pending.slice(0, 5)} />
        {events.pending.length > 5 && <More label={`Show ${Math.min(10, events.pending.length - 5)} more`} className="mt-3"><PendingList pending={events.pending.slice(5, 15)} /></More>}
      </Panel>

      <Panel id="event-mix" title="Events month by month" description="Darker means more events of that type." provenance={blocks.events}>
        <HeatTable caption="News events by type and month" rowLabel="Event type" columns={monthKeys} columnLabel={monthShort} rows={monthlyEvents.series.map((s) => ({ key: s.key, label: s.label, values: monthlyEvents.months.map((m) => Number(m[s.key] ?? 0)) }))} />
      </Panel>

      <Panel id="agreement" title="Do the two readings agree?" description="Rows: the article's tone. Columns: the direction of its events. The diagonal is agreement." provenance={blocks.events}>
        <div className="grid gap-6 main-lg:grid-cols-[minmax(0,22rem)_1fr]">
          <AgreementMatrix agreement={events.agreement} />
          <div className="grid content-start gap-3">
            <h3 className="text-dense font-semibold text-foreground">When they disagree</h3>
            <DisagreementList items={disagreements.slice(0, 2)} />
            {disagreements.length > 2 && <More label={`Show ${disagreements.length - 2} more examples`}><DisagreementList items={disagreements.slice(2)} /></More>}
            <p className="text-caption text-muted-foreground">{mixed.note}</p>
          </div>
        </div>
      </Panel>
    </div>
  );
}
