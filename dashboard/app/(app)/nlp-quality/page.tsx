import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { TechnicalDetails } from "@/components/data/technical";
import Link from "next/link";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { InShort, More, Term } from "@/components/news-analysis/ux";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { Pagination } from "@/components/news/news-feed";
import { flagLookup } from "@/components/news/poc-feed";
import { CompanyQuality, ConfidenceBars, DecisionStrip, ExampleList, GuardrailList, HeldFilters, HeldList, MonthlyQuality } from "@/components/nlp-quality/guardrail-parts";
import { getGuardrails } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { int, num, pct } from "@/lib/format";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("quality.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;
const HELD_PAGE = 20;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

const HEADER: Provenance = {
  kind: "real",
  note: "The saved quality-check run on the news tone and news events of the 1,803 articles in this prototype. It is imported as it is, not re-run.",
  sources: ["Evaluation Layer v1.9", "JAIS event output", "Laya output", "PostgreSQL"],
};

export default async function NlpQualityPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("quality.title")}
        description={tp("quality.description")}
        provenance={HEADER}
      />
      <Suspense fallback={<PanelSkeleton height={520} />}>
        <Quality searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Quality({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const [result, params] = await Promise.all([getGuardrails(), searchParams]);
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { data: q, provenance } = result;
  const total = q.units.total;
  const all = q.guardrails.flatMap((g) => g.findings.map((f) => ({ ...f, guardrail: g.id })));
  const holds = all.filter((f) => f.holds).sort((a, b) => b.count - a.count);
  const notes = all.filter((f) => !f.holds).sort((a, b) => b.count - a.count);
  const pass = q.decisions.PASS ?? 0;
  const review = q.decisions.REVIEW ?? 0;
  const reject = q.decisions.REJECT ?? 0;
  const off = q.guardrails.filter((g) => g.role === "disabled");
  const disagree = total - q.laya.methodsAgree;
  const info = flagLookup(q.guardrails);
  const list = (items: typeof all) =>
    items.map((n, i) => (
      <span key={n.code}>
        {i > 0 && (i === items.length - 1 ? " and " : ", ")}
        {int(n.count)} × “{n.label}” ({n.guardrail})
      </span>
    ));

  // Held list: filtered and paged on the server, so 887 articles never reach the browser at once.
  const group = ["noEvent", "problem"].includes(one(params.group)) ? one(params.group) : "";
  const reason = holds.some((h) => h.code === one(params.reason)) ? one(params.reason) : "";
  const filtered = q.held.filter((h) => (!group || h.reviewGroup === group) && (!reason || h.codes.includes(reason)));
  const pages = Math.max(1, Math.ceil(filtered.length / HELD_PAGE));
  const page = Math.min(pages, Math.max(1, Number.parseInt(one(params.page), 10) || 1));
  const shown = filtered.slice((page - 1) * HELD_PAGE, page * HELD_PAGE);
  const match = q.run.llmFile;

  return (
    <div className="grid gap-6">
      <p className="-mt-2 text-caption text-muted-foreground">
        Run <span className="num font-medium text-text-2">{q.run.runId}</span> · {q.run.configVersion}
        {q.run.eventModel ? <> · events from {q.run.eventModel}</> : null}
      </p>

      <InShort
        items={[
          <>
            <strong>
              {int(pass)} of {int(total)} articles passed
            </strong>{" "}
            and are approved for the next NLP stage ({int(q.level2)} event-company records). {int(review)} are held for review{reject ? `, ${int(reject)} rejected` : ", none rejected"}.
          </>,
          <>
            Of the {int(review)} held: {int(q.reviewGroups.noEvent)} have no event and the run cannot confirm the AI finished them; {int(q.reviewGroups.problem)} have a problem a check found.{" "}
            <a href="#held" className="font-medium text-link hover:underline">
              See them
            </a>
          </>,
          ...(holds.length ? [<>Most common reasons: {list(holds.slice(0, 4))}.</>] : []),
          <>
            {notes.length ? <>Notes never block an article; the most common: {list(notes.slice(0, 3))}.</> : "No check raised a note."}
            {off.length ? ` ${off.map((g) => g.id).join(", ")} (${off.map((g) => g.name.toLowerCase()).join(", ")}) is switched off in this prototype.` : ""}
          </>,
        ]}
        note={
          <>
            The checks make sure the output is complete, well-formed, consistent and on time. They do not say whether the tone or the event the AI found is <em>right</em>: that needs a set of articles labelled by people.
          </>
        }
      />

      <DecisionStrip decisions={q.decisions} level2={q.level2} level2Articles={q.level2Articles} reviewGroups={q.reviewGroups} total={total} />

      <Panel
        id="held"
        title={`Held for review (${int(q.held.length)})`}
        description={
          <>
            Each article shows why it was held and which step fixes it. In the layer&apos;s correction loop the step that produced the problem redoes its part, then the article is checked again
            {q.maxCorrectionAttempts ? <>; after {int(q.maxCorrectionAttempts)} failed attempts it becomes Reject</> : null}. Until then it is not used.
          </>
        }
        provenance={provenance}
        footnote={
          <Link href="/news?decision=REVIEW" className="font-medium text-link hover:underline">
            Read the held articles in the news feed
          </Link>
        }
      >
        {q.held.length ? (
          <>
            <HeldFilters
              group={group}
              reason={reason}
              groups={[
                { value: "", label: "All", count: q.held.length },
                { value: "noEvent", label: "No event, unconfirmed", count: q.reviewGroups.noEvent },
                { value: "problem", label: "Problem found", count: q.reviewGroups.problem },
              ]}
              reasons={holds.map((h) => ({ value: h.code, label: h.label, guardrail: h.guardrail, count: h.count }))}
              href={(patch) => `/nlp-quality${toQuery({ group, reason, ...patch })}#held`}
            />
            <p className="mt-3 text-caption text-muted-foreground" role="status">
              {filtered.length === q.held.length ? `${int(filtered.length)} articles` : `${int(filtered.length)} of ${int(q.held.length)} articles`}, newest first
              {pages > 1 ? ` · page ${page} of ${pages}` : ""}
            </p>
            <HeldList held={shown} info={info} />
            {pages > 1 && (
              <div className="mt-3">
                <Pagination page={page} pages={pages} href={(p) => `/nlp-quality${toQuery({ group, reason, page: String(p) })}#held`} />
              </div>
            )}
          </>
        ) : (
          <p className="text-dense text-muted-foreground">No article was held.</p>
        )}
      </Panel>

      <Panel
        id="guardrails"
        title="The eight checks"
        description="One row per check: what it looks at, whether a failure can stop an article, and what it found in this run. Counted in articles."
        provenance={provenance}
      >
        <GuardrailList guardrails={q.guardrails} total={total} />
      </Panel>

      <div className="grid gap-6 main-xl:grid-cols-2">
        <Panel
          id="laya"
          title="How sure is the tone reading?"
          description={
            <>
              The tone reading gives each article three probabilities. The highest one is its label. A low top probability, or a small{" "}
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
            Labels: {int(q.laya.labels.positive ?? 0)} positive, {int(q.laya.labels.neutral ?? 0)} neutral, {int(q.laya.labels.negative ?? 0)} negative. These are the AI&apos;s own probabilities, not calibrated accuracy (median margin{" "}
            {q.laya.medianMargin == null ? "—" : num(q.laya.medianMargin, 2)}).
          </p>
        </Panel>

        <Panel
          id="disagree"
          title="When the tone methods disagree"
          description={`Long articles are scored in chunks. The tone reading combines them three ways and uses the length-weighted one. In ${int(disagree)} articles (${pct(disagree / total, 0)}) the three did not agree. G4 notes this; on its own it does not hold the article.`}
          provenance={provenance}
        >
          <ExampleList examples={q.examples.methods.slice(0, 5)} />
        </Panel>
      </div>

      <Panel id="companies" title="By company" description="The 15 companies in this prototype. Click a ticker to read its articles." provenance={provenance}>
        <CompanyQuality companies={q.companies} />
      </Panel>

      <More label="Show more: pass and review by month, timing notes and run details">
        <div className="grid gap-6 main-xl:grid-cols-2">
          <Panel id="monthly" title="By month" description="Articles per month by the session they count for, split into Pass and Review." provenance={provenance}>
            <MonthlyQuality monthly={q.monthly} />
          </Panel>
          <Panel
            id="timing"
            title="Timing notes (G7)"
            description={`Each article counts for the first EGX session it can affect: before ${q.run.sessionCutoff} Cairo time on a session day, that day; otherwise the next session. An article published after that session's own close is held (red); the others were mapped with a note.`}
            provenance={provenance}
          >
            {q.examples.timing.length ? <ExampleList examples={q.examples.timing.slice(0, 6)} timing info={info} /> : <p className="text-dense text-muted-foreground">No timing notes.</p>}
          </Panel>
          <Panel id="run" title="Run details" description="What the run used, for anyone checking it. The technical names are kept here so the run can be traced." provenance={provenance} className="main-xl:col-span-2">
            <TechnicalDetails label="Show the run details">
            <dl className="grid gap-x-8 gap-y-2 text-dense main-sm:grid-cols-2">
              {[
                ["Run id", q.run.runId],
                ["Config", q.run.configVersion],
                ["Output schema", `Unified guardrail output v${q.run.unifiedOutput} · contract ${q.run.schemaVersion}`],
                ["Counted in", `${int(q.units.articles)} articles (checked as ${int(q.units.reports ?? q.units.articles)} units: ${int(q.units.eventUnits)} event-company units plus whole articles)`],
                ["Event model", q.run.eventModel ?? "—"],
                [
                  "Loaded JAIS file",
                  match
                    ? `${int(match.approvedSame)} of ${int(match.approved)} approved articles have the same events as this run; ${int(match.articles - match.same)} held articles differ`
                    : "—",
                ],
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
            </TechnicalDetails>
            <p className="mt-4 text-caption text-muted-foreground">The run was made by the quality-check team and is imported, not re-run. To reload this page from its files:</p>
            <pre className="mt-2 overflow-x-auto rounded-md bg-surface-2 p-3 text-[12px]">python -X utf8 -m egx_mi.models.news_analysis</pre>
          </Panel>
        </div>
      </More>
    </div>
  );
}

function toQuery(values: Record<string, string>): string {
  const qs = new URLSearchParams(Object.entries(values).filter(([, v]) => v)).toString();
  return qs ? `?${qs}` : "";
}
