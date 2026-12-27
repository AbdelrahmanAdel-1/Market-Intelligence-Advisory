import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { InShort, More, Term } from "@/components/news-analysis/ux";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { CompanyQuality, ConfidenceBars, DecisionStrip, ExampleList, GuardrailList, HeldList, MonthlyQuality } from "@/components/nlp-quality/guardrail-parts";
import { getGuardrails } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { int, num, pct } from "@/lib/format";

export const metadata: Metadata = { title: "NLP quality" };

const HEADER: Provenance = {
  kind: "real",
  note: "Real run of the Evaluation Layer (guardrails G1–G8, v1.9) on the 1,803 POC articles and Laya's sentiment for each.",
  sources: ["Evaluation Layer v1.9", "Laya output", "PostgreSQL"],
};

export default function NlpQualityPage() {
  return (
    <>
      <PageHeader
        title="NLP quality"
        description="Can the NLP output be trusted? Before any article can feed the ranking it goes through eight checks, called guardrails. Each article ends as Pass, Review or Reject."
        provenance={HEADER}
      />
      <Suspense fallback={<PanelSkeleton height={520} />}>
        <Quality />
      </Suspense>
    </>
  );
}

async function Quality() {
  const result = await getGuardrails();
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { data: q, provenance } = result;
  const total = q.units.total;
  const all = q.guardrails.flatMap((g) => g.findings.map((f) => ({ ...f, guardrail: g.id })));
  const holds = all.filter((f) => f.holds);
  const notes = all.filter((f) => !f.holds);
  const heldCount = (q.decisions.REVIEW ?? 0) + (q.decisions.REJECT ?? 0);
  const list = (items: typeof all) =>
    items.map((n, i) => (
      <span key={n.code}>
        {i > 0 && (i === items.length - 1 ? " and " : ", ")}
        {int(n.count)} × “{n.label}” ({n.guardrail})
      </span>
    ));
  const waiting = q.guardrails.filter((g) => g.appliesTo === "events").map((g) => `${g.id} ${g.name.toLowerCase()}`);
  const off = q.guardrails.filter((g) => g.role === "disabled");
  const disagree = total - q.laya.methodsAgree;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          <>
            <strong>
              {int(q.decisions.PASS ?? 0)} of {int(total)} articles passed
            </strong>{" "}
            ({int(q.decisions.REVIEW ?? 0)} held for review, {int(q.decisions.REJECT ?? 0)} rejected),{" "}
            {heldCount ? <>so {int(q.level2)} are cleared for the features and the held ones wait until they are fixed.</> : <>so all {int(q.level2)} can feed the features.</>}
          </>,
          ...(holds.length
            ? [
                <>
                  Why articles were held: {list(holds)}.{" "}
                  <a href="#held" className="font-medium text-link hover:underline">
                    See them
                  </a>
                </>,
              ]
            : []),
          <>{notes.length ? <>Some articles carry a note that never blocks them: {list(notes)}.</> : "No guardrail raised a note."}</>,
          <>
            The event checks ({waiting.join(", ")}) are waiting for the real LLM output.{off.length ? ` ${off.map((g) => g.id).join(", ")} (${off.map((g) => g.name.toLowerCase()).join(", ")}) is switched off for the POC.` : ""}
          </>,
        ]}
        note={
          <>
            Guardrails check that the output is complete, well-formed, consistent and on time. They do not say whether Laya&apos;s label is <em>right</em>: that needs a set of articles labelled by people.
          </>
        }
      />

      <DecisionStrip decisions={q.decisions} level2={q.level2} />

      {q.held.length > 0 && (
        <Panel
          id="held"
          title={`Held for review (${int(q.held.length)})`}
          description={
            <>
              These articles were published after that day&apos;s market close (13:30 during Ramadan) but before the 14:30 cut-off, so they were mapped to a session that had already ended. Counting them there would let news
              explain prices it could not have affected. In the layer&apos;s correction loop, {q.held[0].fixedBy ?? "the step that produced the error"} recomputes the session date with that day&apos;s real close, then the article is checked again
              {q.maxCorrectionAttempts ? <>; after {int(q.maxCorrectionAttempts)} failed attempts it becomes Reject</> : null}.
            </>
          }
          provenance={provenance}
          footnote="The price + sentiment model elsewhere in the app was trained before Evaluation Layer v1.9, on all 1,803 articles, so these were included there."
        >
          <HeldList held={q.held.slice(0, 3)} />
          {q.held.length > 3 && (
            <More label={`Show all ${int(q.held.length)}`} className="mt-2">
              <HeldList held={q.held.slice(3)} />
            </More>
          )}
        </Panel>
      )}

      <Panel
        id="guardrails"
        title="The eight checks"
        description="One row per guardrail: what it looks at, whether a failure can stop an article, and what it found in this run."
        provenance={provenance}
      >
        <GuardrailList guardrails={q.guardrails} total={total} />
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel
          id="laya"
          title="How sure is Laya?"
          description={
            <>
              Laya gives each article three probabilities. The highest one is its label. A low top probability, or a small{" "}
              <Term define="The gap between the most likely and the second most likely label. Below 10 points, the label could easily have gone the other way.">margin</Term>{" "}
              over the runner-up, means a close call.
            </>
          }
          provenance={provenance}
        >
          <dl className="mb-4 grid grid-cols-3 gap-3">
            {[
              { k: "Typical top probability", v: q.laya.medianTop == null ? "—" : pct(q.laya.medianTop, 0), d: "median" },
              { k: "Close calls", v: int(q.laya.closeCalls), d: `margin under 10 points · ${pct(q.laya.closeCalls / total, 0)}` },
              { k: "Methods agree", v: pct(q.laya.methodsAgree / total, 0), d: `${int(q.laya.methodsAgree)} of ${int(total)}` },
            ].map((s) => (
              <div key={s.k} className="rounded-lg border border-border p-3">
                <dt className="text-caption text-muted-foreground">{s.k}</dt>
                <dd className="num mt-0.5 text-[20px] leading-7 font-semibold text-foreground">{s.v}</dd>
                <dd className="text-[11px] text-subtle">{s.d}</dd>
              </div>
            ))}
          </dl>
          <ConfidenceBars bins={q.laya.confidence} />
          <p className="mt-3 text-caption text-muted-foreground">
            Labels: {int(q.laya.labels.positive ?? 0)} positive, {int(q.laya.labels.neutral ?? 0)} neutral, {int(q.laya.labels.negative ?? 0)} negative. These are Laya&apos;s own probabilities, not calibrated accuracy (median margin{" "}
            {q.laya.medianMargin == null ? "—" : num(q.laya.medianMargin, 2)}).
          </p>
        </Panel>

        <Panel
          id="disagree"
          title="When Laya's methods disagree"
          description={`Long articles are scored in chunks. Laya combines them three ways and uses the length-weighted one. In ${int(disagree)} articles (${pct(disagree / total, 0)}) the three did not agree. G4 notes this and lets the article through.`}
          provenance={provenance}
          footnote={
            <Link href="/news?flagged=1" className="font-medium text-link hover:underline">
              See every article with a note in the news feed
            </Link>
          }
        >
          <ExampleList examples={q.examples.methods.slice(0, 5)} />
        </Panel>
      </div>

      <Panel id="companies" title="By company" description="The 15 POC companies. Click a ticker to read its articles." provenance={provenance}>
        <CompanyQuality companies={q.companies} />
      </Panel>

      <More label="Show more: notes by month, timing notes and run details">
        <div className="grid gap-6 xl:grid-cols-2">
          <Panel id="monthly" title="By month" description="Articles per month by the session they count for. The darker part had a guardrail note." provenance={provenance}>
            <MonthlyQuality monthly={q.monthly} />
          </Panel>
          <Panel
            id="timing"
            title="Timing notes (G7)"
            description={`Each article counts for the first EGX session it can affect: before ${q.run.sessionCutoff} Cairo time on a session day, that day; otherwise the next session. An article published after that session's own close is held (red); the others were mapped with a note.`}
            provenance={provenance}
          >
            {q.examples.timing.length ? <ExampleList examples={q.examples.timing.slice(0, 6)} timing /> : <p className="text-dense text-muted-foreground">No timing notes.</p>}
          </Panel>
          <Panel id="run" title="Run details" description="What the run used, for anyone checking it." provenance={provenance} className="xl:col-span-2">
            <dl className="grid gap-x-8 gap-y-2 text-dense sm:grid-cols-2">
              {[
                ["Run id", q.run.runId],
                ["Config", q.run.configVersion],
                ["Output schema", `Unified guardrail output v${q.run.unifiedOutput} · contract ${q.run.schemaVersion}`],
                ["Units checked", `${int(q.units.articles)} article-level (Laya) · ${int(q.units.eventUnits)} LLM event units`],
                ["Company names", `${int(q.run.aliases.usable_aliases)} names and tickers for ${q.run.aliases.companies} companies`],
                ["Trading days", q.run.calendar],
                ["Session cut-off", `${q.run.sessionCutoff} ${q.run.timezone}`],
                ["Correction attempts", q.maxCorrectionAttempts == null ? "—" : `${q.maxCorrectionAttempts} per article, then Reject`],
                ["Laya required", q.run.layaRequired ? "Yes" : "No (team decision pending)"],
                ["Not supplied", q.run.missingReference.length ? q.run.missingReference.map((m) => m.replaceAll("_", " ")).join(", ") : "—"],
              ].map(([k, v]) => (
                <div key={k} className="flex gap-3 border-b border-border/60 py-1.5">
                  <dt className="w-36 shrink-0 text-muted-foreground">{k}</dt>
                  <dd className="min-w-0 text-foreground [overflow-wrap:anywhere]">{v}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 text-caption text-muted-foreground">To run it again and reload the page:</p>
            <pre className="mt-2 overflow-x-auto rounded-md bg-surface-2 p-3 text-[12px]">
              python -X utf8 -m egx_mi.evaluation.guardrail_run{"\n"}python -X utf8 -m egx_mi.models.news_analysis
            </pre>
          </Panel>
        </div>
      </More>
    </div>
  );
}
