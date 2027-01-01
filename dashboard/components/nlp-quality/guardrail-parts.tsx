import Link from "next/link";
import { CircleOff, FileCheck2, Info, MinusCircle, NotebookPen, ShieldAlert, ShieldCheck, ShieldX, TriangleAlert, Wrench } from "lucide-react";
import { PolarityTag } from "@/components/news-analysis/parts";
import { FlagChip, type FlagInfo } from "@/components/news/poc-feed";
import type { GuardrailExample, GuardrailHeld, GuardrailResult, Guardrails } from "@/lib/data/schemas";
import { cairoTime, int, month, pct, session } from "@/lib/format";
import { cn } from "@/lib/utils";

const DECISIONS = [
  { key: "PASS", label: "Pass", icon: ShieldCheck, cls: "text-pos", note: "Approved for use" },
  { key: "REVIEW", label: "Review", icon: ShieldAlert, cls: "text-warn", note: "Held until it is fixed and passes again" },
  { key: "REJECT", label: "Reject", icon: ShieldX, cls: "text-neg", note: "Blocked for good" },
] as const;

/** The three possible outcomes, with how many articles got each; then what Review means and what was approved. */
export function DecisionStrip({
  decisions,
  level2,
  level2Articles,
  reviewGroups,
  total: articles,
}: {
  decisions: Guardrails["decisions"];
  level2: number;
  level2Articles: number | null;
  reviewGroups: Guardrails["reviewGroups"];
  total: number;
}) {
  const total = DECISIONS.reduce((s, d) => s + (decisions[d.key] ?? 0), 0);
  const review = decisions.REVIEW ?? 0;
  return (
    <div className="grid gap-3">
    <div className="grid gap-3 main-sm:grid-cols-2 main-lg:grid-cols-4">
      {DECISIONS.map((d) => (
        <div key={d.key} className="rounded-lg border border-border bg-surface-1 p-4">
          <div className={cn("flex items-center gap-1.5 text-dense font-semibold", d.cls)}>
            <d.icon className="size-4" aria-hidden />
            {d.label}
          </div>
          <div className="num mt-1 text-[28px] leading-9 font-semibold text-foreground">{int(decisions[d.key] ?? 0)}</div>
          <div className="text-caption text-muted-foreground">
            {total ? pct((decisions[d.key] ?? 0) / total, 0) : "—"} · {d.note}
          </div>
        </div>
      ))}
      <div className="rounded-lg border border-border bg-surface-2 p-4">
        <div className="flex items-center gap-1.5 text-dense font-semibold text-foreground">
          <FileCheck2 className="size-4 text-accent-ink" aria-hidden />
          Approved for the next stage
        </div>
        <div className="num mt-1 text-[28px] leading-9 font-semibold text-foreground">{int(level2Articles ?? decisions.PASS ?? 0)}</div>
        <div className="text-caption text-muted-foreground">articles · {int(level2)} approved event-company records</div>
      </div>
    </div>
    {review > 0 && (
      <div className="grid gap-2 rounded-lg border border-border bg-surface-1 p-4 text-dense text-text-2 main-sm:grid-cols-2">
        <p className="flex items-start gap-2">
          <MinusCircle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
          <span>
            <span className="num font-semibold text-foreground">{int(reviewGroups.noEvent)}</span> of the {int(review)} in Review have <strong className="font-medium text-foreground">no event, and the run cannot confirm the AI finished them</strong>. An empty answer may be right or may be a failed run, so they wait for the AI event step to be re-run with its metadata.
          </span>
        </p>
        <p className="flex items-start gap-2">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
          <span>
            <span className="num font-semibold text-foreground">{int(reviewGroups.problem)}</span> have <strong className="font-medium text-foreground">a problem a check found</strong>, such as a quote that does not name the company or a label the quote does not support. Each reason is listed below.
          </span>
        </p>
      </div>
    )}
    <p className="flex items-start gap-2 text-caption text-muted-foreground">
      <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      The price + news tone model elsewhere in the app was trained before this run, on all {int(articles)} articles with their news tone. It has not been retrained on the approved set.
    </p>
    </div>
  );
}

const ROLE: Record<GuardrailResult["role"], { label: string; icon: typeof ShieldX; cls: string }> = {
  blocks: { label: "Can hold", icon: ShieldX, cls: "text-text-2" },
  flags: { label: "Notes only", icon: ShieldAlert, cls: "text-text-2" },
  disabled: { label: "Switched off", icon: CircleOff, cls: "text-subtle" },
  logs: { label: "Records only", icon: NotebookPen, cls: "text-text-2" },
};

/** What this run found for one guardrail, in words. */
function Outcome({ g, total }: { g: GuardrailResult; total: number }) {
  const c = g.counts;
  if (g.role === "disabled")
    return (
      <span className="inline-flex items-center gap-1.5 text-dense text-subtle">
        <CircleOff className="size-4" aria-hidden />
        Not run in this prototype
      </span>
    );
  return (
    <div className="grid gap-1">
      <span className="inline-flex items-center gap-1.5 text-dense font-medium text-pos">
        <ShieldCheck className="size-4" aria-hidden />
        {int(c.passed + c.warning)} passed
      </span>
      {c.warning > 0 && (
        <span className="inline-flex items-center gap-1.5 text-caption text-warn">
          <ShieldAlert className="size-3.5" aria-hidden />
          {int(c.warning)} with a note
        </span>
      )}
      {c.failed > 0 && (
        <span className="inline-flex items-center gap-1.5 text-caption text-neg">
          <ShieldX className="size-3.5" aria-hidden />
          {int(c.failed)} failed
        </span>
      )}
      {c.notEvaluated > 0 && <span className="text-caption text-muted-foreground">{int(c.notEvaluated)} could not be checked</span>}
      {c.error > 0 && <span className="text-caption text-muted-foreground">{int(c.error)} could not run (already held by G1)</span>}
      {c.notApplicable > 0 && c.notApplicable < total && <span className="text-caption text-muted-foreground">{int(c.notApplicable)} had no event to check</span>}
    </div>
  );
}

/** The eight checks: what each one looks at, whether it can block, and what it found in this run. */
export function GuardrailList({ guardrails, total }: { guardrails: GuardrailResult[]; total: number }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Quality checks G1 to G8, scrollable">
      <table className="w-full min-w-[720px] text-dense">
        <caption className="sr-only">Quality checks G1 to G8 with their result on the articles</caption>
        <thead>
          <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
            <th scope="col" className="w-[30%] py-2 pr-4 font-medium">Check</th>
            <th scope="col" className="py-2 pr-4 font-medium">What it looks at</th>
            <th scope="col" className="w-[13%] py-2 pr-4 font-medium">If it fails</th>
            <th scope="col" className="w-[19%] py-2 font-medium">This run</th>
          </tr>
        </thead>
        <tbody>
          {guardrails.map((g) => {
            const role = ROLE[g.role];
            return (
              <tr key={g.id} className="border-b border-border/60 align-top last:border-0">
                <th scope="row" className="py-3 pr-4 text-left font-normal">
                  <span className="num mr-2 inline-flex h-6 min-w-8 items-center justify-center rounded-md bg-surface-3 px-1.5 text-[12px] font-semibold text-foreground">{g.id}</span>
                  <span className="font-medium text-foreground">{g.name}</span>
                  <div className="mt-1 text-caption text-subtle">{g.appliesTo === "every" ? "Every article" : g.appliesTo === "events" ? "Each news event" : "—"}</div>
                </th>
                <td className="py-3 pr-4 text-text-2">
                  {g.checks}
                  {g.findings.length > 0 && (
                    <ul className="mt-2 grid gap-1">
                      {g.findings.map((f) => (
                        <li key={f.code} className="text-caption text-muted-foreground">
                          <span className={cn("num font-semibold", f.holds ? "text-neg" : "text-warn")}>{int(f.count)}</span> × <span className="font-medium text-foreground">{f.label}</span>
                          {f.holds && <span className="text-neg"> (held for review)</span>}: {f.meaning}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
                <td className={cn("py-3 pr-4", role.cls)}>
                  <span className="inline-flex items-center gap-1.5">
                    <role.icon className="size-3.5" aria-hidden />
                    {role.label}
                  </span>
                </td>
                <td className="py-3">
                  <Outcome g={g} total={total} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** How sure Laya was: articles per band of its top probability. HTML bars, so the numbers are always visible. */
export function ConfidenceBars({ bins }: { bins: Guardrails["laya"]["confidence"] }) {
  const max = Math.max(1, ...bins.map((b) => b.count));
  const total = bins.reduce((s, b) => s + b.count, 0);
  return (
    <table className="w-full text-dense">
      <caption className="sr-only">Articles by the tone reading&apos;s top probability</caption>
      <thead>
        <tr className="text-left text-[12px] text-muted-foreground">
          <th scope="col" className="w-24 pb-2 font-medium">Top probability</th>
          <th scope="col" className="pb-2 font-medium">
            <span className="sr-only">Bar</span>
          </th>
          <th scope="col" className="w-24 pb-2 text-right font-medium">Articles</th>
        </tr>
      </thead>
      <tbody>
        {bins.map((b) => (
          <tr key={b.from}>
            <th scope="row" className="num py-1 pr-3 text-left font-normal text-text-2">
              {pct(b.from, 0)}–{pct(b.to, 0)}
            </th>
            <td className="py-1">
              <div className="h-3 rounded-r-[4px] bg-[var(--series-news)]" style={{ width: `${Math.max(1, (b.count / max) * 100)}%` }} />
            </td>
            <td className="num py-1 text-right text-foreground">
              {int(b.count)} <span className="text-caption text-muted-foreground">{pct(b.count / total, 0)}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const TONE_CLS = { positive: "bg-pos", neutral: "bg-[var(--series-bench)]", negative: "bg-neg" } as const;

export function CompanyQuality({ companies }: { companies: Guardrails["companies"] }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Quality-check results by company, scrollable">
      <table className="w-full min-w-[640px] text-dense">
        <caption className="sr-only">Articles, news tone mix and quality-check notes by company</caption>
        <thead>
          <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-medium">Company</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Articles</th>
            <th scope="col" className="py-2 pr-3 font-medium">Tone: positive · neutral · negative</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Passed</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Methods disagree</th>
            <th scope="col" className="py-2 text-right font-medium">Timing notes</th>
          </tr>
        </thead>
        <tbody>
          {companies.map((c) => (
            <tr key={c.ticker} className="border-b border-border/60 last:border-0">
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                <Link href={`/news?company=${c.ticker}`} className="num font-semibold text-foreground hover:text-link">
                  {c.ticker}
                </Link>
                {c.nameEn ? (
                  <span className="ml-2 text-caption text-muted-foreground">{c.nameEn}</span>
                ) : c.nameAr ? (
                  <span dir="rtl" lang="ar" className="ar ml-2 text-caption text-muted-foreground">
                    {c.nameAr}
                  </span>
                ) : null}
              </th>
              <td className="num py-2 pr-3 text-right text-foreground">{int(c.articles)}</td>
              <td className="py-2 pr-3">
                <div className="flex items-center gap-2" title={`Positive ${c.positive}, neutral ${c.neutral}, negative ${c.negative}`}>
                  <div className="flex h-2 w-28 gap-[2px] overflow-hidden rounded-full" aria-hidden>
                    {(["positive", "neutral", "negative"] as const).map((t) => (
                      <span key={t} className={TONE_CLS[t]} style={{ width: `${(c[t] / c.articles) * 100}%` }} />
                    ))}
                  </div>
                  <span className="num text-caption text-muted-foreground">
                    <span className="text-pos">+{c.positive}</span> · {c.neutral} · <span className="text-neg">−{c.negative}</span>
                  </span>
                </div>
              </td>
              <td className="num py-2 pr-3 text-right text-text-2">{pct(c.pass / c.articles, 0)}</td>
              <td className="num py-2 pr-3 text-right text-text-2">
                {int(c.methodsDisagree)} <span className="text-caption text-muted-foreground">{pct(c.methodsDisagree / c.articles, 0)}</span>
              </td>
              <td className="num py-2 text-right text-text-2">{c.timing ? int(c.timing) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function MonthlyQuality({ monthly }: { monthly: Guardrails["monthly"] }) {
  const max = Math.max(1, ...monthly.map((m) => m.articles));
  return (
    <table className="w-full text-dense">
      <caption className="sr-only">Articles per month, split into Pass and Review</caption>
      <thead>
        <tr className="text-left text-[12px] text-muted-foreground">
          <th scope="col" className="w-24 pb-2 font-medium">Month</th>
          <th scope="col" className="pb-2 font-medium">
            <span className="inline-flex items-center gap-3">
              <span className="inline-flex items-center gap-1"><span className="size-2.5 rounded-[2px] bg-pos" aria-hidden />Pass</span>
              <span className="inline-flex items-center gap-1"><span className="size-2.5 rounded-[2px] bg-warn/60" aria-hidden />Review</span>
            </span>
          </th>
          <th scope="col" className="w-16 pb-2 text-right font-medium">Articles</th>
          <th scope="col" className="w-16 pb-2 text-right font-medium">Pass</th>
        </tr>
      </thead>
      <tbody>
        {monthly.map((m) => (
          <tr key={m.month}>
            <th scope="row" className="py-1 pr-3 text-left font-normal text-text-2">{month(`${m.month}-01`)}</th>
            <td className="py-1">
              <div className="flex h-3 gap-[2px]" style={{ width: `${(m.articles / max) * 100}%` }} title={`${m.pass} pass, ${m.review} review`}>
                {m.pass > 0 && <span className="rounded-l-[4px] bg-pos" style={{ width: `${(m.pass / m.articles) * 100}%` }} />}
                {m.articles - m.pass > 0 && <span className="rounded-r-[4px] bg-warn/60" style={{ width: `${((m.articles - m.pass) / m.articles) * 100}%` }} />}
              </div>
            </td>
            <td className="num py-1 text-right text-foreground">{int(m.articles)}</td>
            <td className="num py-1 text-right text-muted-foreground">{pct(m.pass / m.articles, 0)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr className="border-t border-border text-caption">
          <th scope="row" className="pt-2 text-left font-medium text-text-2">Total</th>
          <td />
          <td className="num pt-2 text-right font-medium text-foreground">{int(monthly.reduce((s, m) => s + m.articles, 0))}</td>
          <td className="num pt-2 text-right text-muted-foreground">{int(monthly.reduce((s, m) => s + m.pass, 0))}</td>
        </tr>
      </tfoot>
    </table>
  );
}

const METHOD_LABEL: Record<string, string> = {
  equal_weighted_mean: "Average of chunks",
  token_count_weighted_mean: "Weighted by length (used)",
  majority_vote: "Majority vote",
};

export function ExampleList({ examples, timing, info }: { examples: GuardrailExample[]; timing?: boolean; info?: Record<string, FlagInfo> }) {
  return (
    <ul className="divide-y divide-border/70">
      {examples.map((e) => (
        <li key={`${e.id}-${e.code}`} className="grid gap-1.5 py-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
            <span className="num">{session(e.date)}</span>
            {e.tickers.map((t) => (
              <span key={t} className="num font-semibold text-text-2">
                {t}
              </span>
            ))}
            <span className="ml-auto inline-flex items-center gap-1.5">
              Tone <PolarityTag polarity={e.sentiment} />
            </span>
          </div>
          <a href={e.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar text-right text-[15px] leading-7 text-foreground hover:text-link hover:underline">
            {e.title}
          </a>
          {timing ? (
            <div>
              <FlagChip code={e.code} info={info} />
            </div>
          ) : (
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-muted-foreground">
              {Object.entries(e.methods).map(([m, label]) => (
                <span key={m} className="inline-flex items-center gap-1.5">
                  {METHOD_LABEL[m] ?? m}: <PolarityTag polarity={label} className="text-[11px]" />
                </span>
              ))}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Clock time in Cairo, e.g. "13:30", from an ISO timestamp with an offset. */
function cairoClock(iso: string) {
  return cairoTime(iso).split(", ")[1] ?? iso;
}

const GROUP_LABEL = { noEvent: "No event, unconfirmed", problem: "Problem found" } as const;

/** Filters for the held list: by group and by reason. Plain links, so the list is filtered and paged on the server. */
export function HeldFilters({
  group,
  reason,
  groups,
  reasons,
  href,
}: {
  group: string;
  reason: string;
  groups: { value: string; label: string; count: number }[];
  reasons: { value: string; label: string; guardrail: string; count: number }[];
  href: (patch: Record<string, string>) => string;
}) {
  const chip = (on: boolean) =>
    cn("inline-flex h-7 items-center gap-1.5 rounded-md border px-2 text-[12px] transition-colors", on ? "border-primary/60 bg-surface-3 text-foreground" : "border-border text-text-2 hover:border-border-strong");
  return (
    <div className="grid gap-3">
      <nav aria-label="Held articles by group" className="flex flex-wrap gap-1.5">
        {groups.map((g) => (
          <Link key={g.value || "all"} href={href({ group: g.value, reason: "", page: "" })} scroll={false} aria-current={group === g.value ? "true" : undefined} className={chip(group === g.value)}>
            {g.label} <span className="num text-subtle">{int(g.count)}</span>
          </Link>
        ))}
      </nav>
      <nav aria-label="Held articles by reason" className="flex flex-wrap items-center gap-1.5">
        <span className="text-caption text-muted-foreground">Reason:</span>
        <Link href={href({ reason: "", page: "" })} scroll={false} aria-current={!reason ? "true" : undefined} className={chip(!reason)}>
          Any
        </Link>
        {reasons.map((r) => (
          <Link key={r.value} href={href({ reason: r.value, page: "" })} scroll={false} aria-current={reason === r.value ? "true" : undefined} className={chip(reason === r.value)}>
            <span className="num text-subtle">{r.guardrail}</span>
            {r.label} <span className="num text-subtle">{int(r.count)}</span>
          </Link>
        ))}
      </nav>
    </div>
  );
}

/** The articles the layer held back: why (each reason), and which step fixes them. */
export function HeldList({ held, info }: { held: GuardrailHeld[]; info?: Record<string, FlagInfo> }) {
  if (!held.length) return <p className="py-3 text-dense text-muted-foreground">No held article matches these filters.</p>;
  return (
    <ul className="divide-y divide-border/70">
      {held.map((h) => (
        <li key={h.id} className="grid gap-1.5 py-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
            {h.reviewGroup && <span className="font-medium text-warn">{GROUP_LABEL[h.reviewGroup]}</span>}
            <span className="num">
              Published {cairoTime(h.publishedAt)}
              {h.sessionClose ? <> · session closed {cairoClock(h.sessionClose)}</> : null}
            </span>
            <span className="num">Counts for {session(h.date)}</span>
            {h.tickers.map((t) => (
              <span key={t} className="num font-semibold text-text-2">
                {t}
              </span>
            ))}
            <span className="ml-auto inline-flex items-center gap-1.5">
              Tone <PolarityTag polarity={h.sentiment} />
            </span>
          </div>
          <a href={h.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar text-right text-[15px] leading-7 text-foreground hover:text-link hover:underline">
            {h.title}
          </a>
          <div className="flex flex-wrap items-center gap-1.5">
            {h.codes.map((c) => (
              <FlagChip key={c} code={c} info={info} />
            ))}
            {h.fixedBy && (
              <span className="ml-auto inline-flex items-center gap-1 text-caption text-muted-foreground">
                <Wrench className="size-3.5" aria-hidden /> Fixed by {h.fixedBy}
              </span>
            )}
          </div>
          {h.codes.length > 0 && info && (
            <ul className="grid gap-0.5 text-caption text-muted-foreground">
              {h.codes.map((c) => (info[c]?.meaning ? <li key={c}>{info[c].meaning}</li> : null))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  );
}
