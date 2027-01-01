import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { ResearchPanel } from "@/components/news-analysis/sections";
import { GLOSSARY, InShort, More, PhaseTabs, Term } from "@/components/news-analysis/ux";
import { unseenNote } from "@/lib/models";
import { AblationRun, FlagChip, LlmResidualTable, ScreeningTable } from "@/components/news-analysis/value";
import { getModelCompare, getNewsValue } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, num, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("value.title") };
}

export default async function NewsValuePage() {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("value.title")}
        description={tp("value.description")}
      />
      <PhaseTabs active={3} />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <ValueBody />
      </Suspense>
    </>
  );
}

async function ValueBody() {
  const [result, analysis] = await Promise.all([getNewsValue(), getModelCompare("analysis")]);
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { research, llmResidual, llmResidualSummary: llmSummary, ablation, screening, blocks } = result.data;
  const unseenAnalysis = analysis.ok ? analysis.data.periods.find((p) => p.key === "final_test") : undefined;
  const llmNextDay = llmResidual.find((r) => r.sessions === 1 && r.test.startsWith("Event day vs no"));
  const llmVsNews = llmResidual.find((r) => r.sessions === 1 && r.test.startsWith("Event day vs other"));
  const nextDay = research.horizons.find((h) => h.sessions === 1);
  const adopted = ablation.runs.filter((r) => r.chosen !== "M0");
  const ranker = ablation.runs.find((r) => r.key === "ridge20");
  const ablationProv: Provenance = { kind: "real", note: "Real walk-forward experiments on the 15 POC companies, read from their saved summaries.", sources: ["data/processed/ranking/*/summary.json"] };
  const real = llmIsReal(blocks.events);
  const screenProv: Provenance = real
    ? { kind: "real", note: "Volatility ranks, article counts and negative share are real; pending and strong-positive counts come from JAIS events on approved articles.", sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: "Volatility ranks, article counts and negative share are real. Pending and strong-positive counts come from the illustrative LLM event block.", sources: [...blocks.pulse.sources, ...blocks.events.sources] };
  const significant = llmResidual.filter((r) => r.p != null && r.p < 0.05).length;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          <>On news days, companies turned out {num(nextDay?.newsVsNoNews.difference, 2, true)} places more volatile the next session than the price model said{llmNextDay?.difference != null ? <>; on days with a news event, {num(llmNextDay.difference, 2, true)}</> : null}. A consistent hint, not yet proof{llmSummary ? <>: no test passes after correcting for the {llmSummary.tests} planned tests</> : null}.</>,
          <>
            Adding news to the ranking: no evidence of improvement in this test period, for the news tone{adopted.length ? " (one short-horizon version passed development, then tied on the unseen test)" : ""} and for the news events
            {unseenAnalysis ? <>, which scored {num(unseenAnalysis.newsScore, 2)} against {num(unseenAnalysis.priceScore, 2)} for prices alone on the unseen days</> : null}.
          </>,
          <>
            {llmVsNews?.difference != null ? <>No evidence that what the news reports adds anything beyond the fact that there is news ({num(llmVsNews.difference, 2, true)} places, event days vs other news days). </> : null}
            So news is most useful beside the ranking: it explains what happened and what is pending.
          </>,
        ]}
        note={unseenNote()}
      />

      <ResearchPanel research={research} provenance={blocks.research} />

      <Panel
        id="llm-residual"
        title="The same test with news events"
        description={<>Do days with certain business events line up with the price model&apos;s <Term define={GLOSSARY.residual}>mistakes</Term>? Measured in places in the ranking of 15, <Term define={GLOSSARY.sameRank}>at the same predicted rank</Term>.</>}
        provenance={blocks.events}
        footnote={!real
          ? "Illustrative: computed exactly as it will be on the real output, but the events here are generated, so any pattern is not a result. The news-tone version above is real."
          : llmSummary
            ? `Real news events from the ${int(llmSummary.approvedArticles)} articles that passed the quality checks (${int(llmSummary.eventDays)} company-days with an event). ${llmSummary.tests} tests were fixed before the run and corrected together: the smallest corrected p-value is ${num(llmSummary.smallestHolmP, 2)}, so none passes. ${significant} of the ${llmResidual.length} shown fall under p = 0.05 before correction; read them as hints to check, not findings.`
            : `Real news events, approved articles only. ${llmResidual.length} tests side by side, so about ${num(llmResidual.length * 0.05, 1)} would fall under p = 0.05 by chance alone; ${significant} did. Read a single small p-value as a hint to check, not a finding.`}
      >
        <LlmResidualTable rows={llmResidual} />
        {llmSummary && (
          <p className="mt-4 text-dense text-text-2">
            Can the event measures predict the price model&apos;s mistakes on days they were not trained on? No: compared with knowing only the predicted rank, they explain{" "}
            {llmSummary.beyondRank.map((b, i) => (
              <span key={b.sessions}>{i ? (i === llmSummary.beyondRank.length - 1 ? " and " : ", ") : ""}<span className="num font-medium text-foreground">{num(b.r2 * 100, 1, true)}%</span> ({b.sessions === 1 ? "next session" : `next ${b.sessions} sessions`})</span>
            ))}{" "}
            of what remains. Below zero means worse than not using them.
          </p>
        )}
      </Panel>

      <Panel
        id="ablation"
        title="Adding news inputs one at a time (steps 0 to 6)"
        description={<>M0 ranks on prices only. M1 to M6 each add one more sentiment feature. Scored with <Term define={GLOSSARY.ndcg}>NDCG@3</Term>: does the model put the truly most volatile 3 on top?</>}
        provenance={ablationProv}
        footnote={`Rule, fixed before testing: ${ablation.rule} The unseen test was looked at only once, after the choice. ${unseenNote()} A random order scores about ${ranker ? num(ranker.randomNdcgAt3, 2) : "0.35"}; ${ranker ? pct(ranker.newsCoverage, 0) : "—"} of company-days had any news.`}
      >
        <div className="grid gap-6">
          {ranker && <AblationRun run={ranker} />}
          {ablation.runs.length > 1 && (
            <More label={`Show the ${ablation.runs.length - 1} other experiments`}>
              <div className="grid gap-8">
                {ablation.runs.filter((r) => r !== ranker).map((r) => <AblationRun key={r.key} run={r} />)}
              </div>
            </More>
          )}
        </div>
      </Panel>

      <Panel
        id="screening"
        title="Risk and opportunity screen"
        description={`The latest ${int(screening.sessions)} sessions (${date(screening.from)} to ${date(screening.to)}): each company's volatility rank, with flags where the news stands out. The ranking itself is unchanged.`}
        provenance={screenProv}
        footnote={
          <span className="grid gap-1.5">
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="negative" /> at least {pct(screening.thresholds.negative_share, 0)} of {int(screening.thresholds.negative_min_articles)}+ articles read negative (real)</span>
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="pending" /> {int(screening.thresholds.pending)}+ proposed, announced or approved events</span>
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="positive" /> {int(screening.thresholds.positive_strong)}+ positive events with intensity {num(screening.thresholds.strong, 1)} or more</span>
            <span>{real ? "Event flags come from news events in approved articles; the thresholds were set before the real output arrived. " : "* From the illustrative news-event block; thresholds will be reviewed on the real output. "}A flag is a reason to read the news, not a trading signal.</span>
          </span>
        }
      >
        <ScreeningTable screening={screening} />
      </Panel>
    </div>
  );
}
