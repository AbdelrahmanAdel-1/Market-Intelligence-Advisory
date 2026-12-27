import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { ResearchPanel } from "@/components/news-analysis/sections";
import { GLOSSARY, InShort, More, PhaseTabs, Term } from "@/components/news-analysis/ux";
import { AblationRun, FlagChip, LlmResidualTable, ScreeningTable } from "@/components/news-analysis/value";
import { getNewsValue } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, num, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";

export const metadata: Metadata = { title: "Value beyond prices" };

export default function NewsValuePage() {
  return (
    <>
      <PageHeader
        title="News analysis"
        description="Does the news tell us anything about risk that past prices do not already?"
      />
      <PhaseTabs active={3} />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <ValueBody />
      </Suspense>
    </>
  );
}

async function ValueBody() {
  const result = await getNewsValue();
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { research, llmResidual, ablation, screening, blocks } = result.data;
  const nextDay = research.horizons.find((h) => h.sessions === 1);
  const adopted = ablation.runs.filter((r) => r.chosen !== "M0");
  const ranker = ablation.runs.find((r) => r.key === "ridge20");
  const ablationProv: Provenance = { kind: "real", note: "Real walk-forward experiments on the 15 POC companies, read from their saved summaries.", sources: ["data/processed/ranking/*/summary.json"] };
  const real = llmIsReal(blocks.events);
  const screenProv: Provenance = real
    ? { kind: "real", note: "Risk ranks, article counts and negative share are real; pending and strong-positive counts come from JAIS events on approved articles.", sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: "Risk ranks, article counts and negative share are real. Pending and strong-positive counts come from the illustrative LLM event block.", sources: [...blocks.pulse.sources, ...blocks.events.sources] };
  const significant = llmResidual.filter((r) => r.p != null && r.p < 0.05).length;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          <>On news days, companies turned out {num(nextDay?.newsVsNoNews.difference, 2, true)} places riskier the next session than the price model said. A consistent hint, not yet proof.</>,
          <>Adding news sentiment to the ranker did not beat prices alone{adopted.length ? ` (one short-horizon version passed development, then tied on the unseen test)` : ""}.</>,
          <>So news is most useful beside the ranking: it explains what happened and what is pending.</>,
        ]}
      />

      <ResearchPanel research={research} provenance={blocks.research} />

      <Panel
        id="llm-residual"
        title="The same test with LLM events"
        description={<>Do days with certain business events line up with the price model&apos;s <Term define={GLOSSARY.residual}>mistakes</Term>? Measured in places in the ranking of 15, <Term define={GLOSSARY.sameRank}>at the same predicted rank</Term>.</>}
        provenance={blocks.events}
        footnote={real
          ? `Real JAIS events, approved articles only. ${llmResidual.length} tests side by side, so about ${num(llmResidual.length * 0.05, 1)} would fall under p = 0.05 by chance alone; ${significant} did. Read a single small p-value as a hint to check, not a finding.`
          : "Illustrative: computed exactly as it will be on the real LLM output, but the events here are generated, so any pattern is not a result. The Laya version above is real."}
      >
        <LlmResidualTable rows={llmResidual} />
      </Panel>

      <Panel
        id="ablation"
        title="Adding news to the ranker (M0 to M6)"
        description={<>M0 ranks on prices only. M1 to M6 each add one more sentiment feature. Scored with <Term define={GLOSSARY.ndcg}>NDCG@3</Term>: does the model put the truly riskiest 3 on top?</>}
        provenance={ablationProv}
        footnote={`Rule, fixed before testing: ${ablation.rule} The unseen test was looked at only once, after the choice. A random order scores about ${ranker ? num(ranker.randomNdcgAt3, 2) : "0.35"}; ${ranker ? pct(ranker.newsCoverage, 0) : "—"} of company-days had any news.`}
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
        description={`The latest ${int(screening.sessions)} sessions (${date(screening.from)} to ${date(screening.to)}): each company's risk rank, with flags where the news stands out. The ranking itself is unchanged.`}
        provenance={screenProv}
        footnote={
          <span className="grid gap-1.5">
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="negative" /> at least {pct(screening.thresholds.negative_share, 0)} of {int(screening.thresholds.negative_min_articles)}+ articles read negative (Laya, real)</span>
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="pending" /> {int(screening.thresholds.pending)}+ proposed, announced or approved events</span>
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="positive" /> {int(screening.thresholds.positive_strong)}+ positive events with intensity {num(screening.thresholds.strong, 1)} or more</span>
            <span>{real ? "Event flags come from JAIS events on approved articles; the thresholds were set before the real output arrived. " : "* From the illustrative LLM block; thresholds will be reviewed on the real output. "}A flag is a reason to read the news, not a trading signal.</span>
          </span>
        }
      >
        <ScreeningTable screening={screening} />
      </Panel>
    </div>
  );
}
