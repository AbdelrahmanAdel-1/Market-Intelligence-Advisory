import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { NewsVolatilityCharts } from "@/components/news-analysis/charts";
import { CorrelationRows, JumpList, JumpRates, ReactionKey, ReactionTable, measureText } from "@/components/news-analysis/market";
import { NewsUnavailable, PolarityTag } from "@/components/news-analysis/parts";
import { GLOSSARY, InShort, More, PhaseTabs, Term } from "@/components/news-analysis/ux";
import { getNewsMarket } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, num, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("market.title") };
}

const TONE: Record<string, React.ReactNode> = {
  negative: <span className="inline-flex items-center gap-1"><PolarityTag polarity="negative" className="text-dense" /> news</span>,
  positive: <span className="inline-flex items-center gap-1"><PolarityTag polarity="positive" className="text-dense" /> news</span>,
  mixed_neutral: "Neutral or mixed news",
};

export default async function NewsMarketPage() {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("market.title")}
        description={tp("market.description")}
      />
      <PhaseTabs active={2} />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <MarketBody />
      </Suspense>
    </>
  );
}

async function MarketBody() {
  const result = await getNewsMarket();
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const m = result.data;
  const { blocks } = m;
  const real = llmIsReal(blocks.events);
  const mixed: Provenance = real
    ? { kind: "real", note: "Prices and Laya tone are real. Rows marked * come from JAIS events on approved articles.", sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: "Prices and Laya tone are real. Rows and columns marked * come from the illustrative LLM event block.", sources: [...blocks.pulse.sources, ...blocks.events.sources] };
  const star = real ? "* From news events in approved articles." : "* Illustrative news-event rows.";
  const neg = m.reactionTone.find((r) => r.group === "negative");
  const anyNews = m.jumpRates.find((r) => r.condition === "Any news");

  const main = m.measures.filter((x) => ["abnormal_range_0", "abnormal_range_1", "abnormal_volume_0"].includes(x.key));

  return (
    <div className="grid gap-6">
      <ChartPanel
        id="weekly"
        title="The year at a glance"
        description="Articles per week and how much prices moved, for all 15 companies."
        provenance={blocks.pulse}
        table={<DataTable caption="Weekly articles and volatility" head={["Week", "Articles", "Typical daily move", "Negative share"]} rows={m.weeks.map((w) => [date(w.week), int(w.articles), `±${num(w.volatility * 100, 2)}%`, w.negativeShare == null ? "—" : pct(w.negativeShare, 0)])} />}
        footnote="Typical daily move: the standard deviation of daily returns that week, averaged over the companies. Two charts on one time line, so each keeps its own scale."
      >
        <NewsVolatilityCharts weeks={m.weeks} />
      </ChartPanel>

      <InShort
        items={[
          <>News days are busier: with negative news, trading ran {measureText("abnormal_volume_0", neg?.measures.abnormal_volume_0?.difference ?? null)} above normal and prices swung {measureText("abnormal_range_0", neg?.measures.abnormal_range_0?.difference ?? null)} more.</>,
          <>The effect fades within days, and news does not tell which way the price goes.</>,
          <>{anyNews ? <>News did not warn of rank jumps: it came before {pct(anyNews.jumpRate, 0)} of jumps, but also on {pct(anyNews.baseRate, 0)} of ordinary days.</> : "News did not warn of rank jumps."}</>,
        ]}
        note="Associations, not proof that the news caused the move."
      />

      <Panel
        id="reaction-tone"
        title="How the market moves on news days"
        description={<>Against the same companies on days without news. <Term define={GLOSSARY.abnormal}>Above normal</Term> means beyond the company&apos;s own usual level.</>}
        provenance={blocks.pulse}
        footnote="Price range: high minus low, against the company's 60-session average. Traded value against its 20-session average. 95% intervals resample whole weeks."
      >
        <ReactionTable rows={m.reactionTone} measures={main} caption="Market reaction by news tone" groupLabel={(g) => TONE[g] ?? g} />
        <ReactionKey />
        <More label="Show more measures and event types" className="mt-4">
          <div className="grid gap-6 [&>*]:min-w-0">
            <div>
              <h3 className="mb-2 text-dense font-semibold text-foreground">All measures, by tone</h3>
              <ReactionTable rows={m.reactionTone} measures={m.measures} caption="Market reaction by news tone, all measures" groupLabel={(g) => TONE[g] ?? g} />
            </div>
            <div>
              <h3 className="text-dense font-semibold text-foreground">By type of event {real ? <span className="font-normal text-muted-foreground">(approved articles)</span> : <span className="font-normal text-warn">(illustrative)</span>}</h3>
              <p className="mb-2 text-caption text-muted-foreground">{real ? "Events the AI found in approved articles. Some types are rare, so their ranges are wide." : "Events are generated from real headlines in the AI's format until the real output is loaded."}</p>
              <ReactionTable rows={m.reactionEvents} measures={main} caption="Market reaction by news event type" groupLabel={(g) => g} />
            </div>
          </div>
        </More>
      </Panel>

      <div className="grid gap-6 main-xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Panel
          id="jump-rates"
          title="Was there news before the jumps?"
          description={`A jump: a company moved ${m.jumpRule.places}+ places higher in the volatility ranking within ${m.jumpRule.sessions} sessions. If news warned of jumps, the top bar would be clearly longer.`}
          provenance={mixed}
          footnote={`Only ${m.jumps.length} jumps, so the ranges are wide. ${star}`}
        >
          <JumpRates rates={m.jumpRates.map((r) => ({ ...r, condition: r.condition.startsWith("Any news event") || r.condition.startsWith("News-event") ? `${r.condition}*` : r.condition }))} />
        </Panel>
        <Panel id="jumps" title="Rank jumps and the headlines before them" description="What a reader would have seen just before each jump." provenance={mixed} footnote={real ? "Headlines, tone and event counts are real; events count approved articles only." : "Headlines and tone are real. Event counts marked * are illustrative."}>
          <JumpList jumps={m.jumps.slice(0, 4)} />
          {m.jumps.length > 4 && <More label={`Show ${m.jumps.length - 4} more jumps`} className="mt-3"><JumpList jumps={m.jumps.slice(4)} /></More>}
        </Panel>
      </div>

      <Panel
        id="correlations"
        title="Busier news weeks, more volatile weeks?"
        description={<>Within each company. <Term define={GLOSSARY.correlation}>Correlation</Term> runs from −1 to +1; 0 means no link.</>}
        provenance={mixed}
        footnote={`Each company's own average is removed first. 95% intervals resample whole weeks. ${star}`}
      >
        <CorrelationRows rows={m.correlations} />
      </Panel>
    </div>
  );
}
