import Link from "next/link";
import { ArabicSource } from "@/components/news/arabic-source";
import { ExternalLink, ShieldAlert, ShieldCheck, ShieldX } from "lucide-react";
import { PolarityTag } from "@/components/news-analysis/parts";
import type { FeedItem, Guardrails } from "@/lib/data/schemas";
import { cairoTime, pct, session } from "@/lib/format";
import { cn } from "@/lib/utils";
import { arN, bi } from "@/lib/bi";
import { FINDING_AR, SOURCE_AR } from "@/i18n/data-ar";

export type FlagInfo = { label: string; guardrail: string; meaning: string; holds?: boolean };

/**
 * Plain names for the guardrail findings, from the run itself (each guardrail's findings carry their label, meaning
 * and whether they hold an article), so a new code never shows as a raw id. FLAG_LABEL fills any gap.
 */
export function flagLookup(guardrails: Guardrails["guardrails"] | undefined): Record<string, FlagInfo> {
  const out: Record<string, FlagInfo> = { ...FLAG_LABEL };
  for (const g of guardrails ?? []) for (const f of g.findings) out[f.code] = { label: f.label, guardrail: g.id, meaning: f.meaning, holds: f.holds };
  return localized(out);
}

/** The same table in the reader's language: Arabic names by finding code, English (from the run) otherwise. */
function localized(out: Record<string, FlagInfo>): Record<string, FlagInfo> {
  for (const [code, f] of Object.entries(out)) {
    const ar = FINDING_AR[code];
    if (ar) out[code] = { ...f, label: bi(f.label, ar.label), meaning: bi(f.meaning, ar.meaning) };
  }
  return out;
}

/** Fallback names for the guardrail findings an article can carry. `holds`: it stops the article (REVIEW); the rest are notes. */
export const FLAG_LABEL: Record<string, FlagInfo> = {
  laya_aggregation_methods_disagree: {
    label: "Tone methods disagree",
    guardrail: "G4",
    meaning: "The article was scored in chunks and the three ways of combining them gave different labels.",
  },
  calendar_uncertain: { label: "Session day unverified", guardrail: "G7", meaning: "Falls on a weekday with no observed session that is not a verified holiday." },
  published_after_session_close: { label: "After the close", guardrail: "G7", meaning: "Published after that day's session had closed, before the 14:30 cut-off." },
  effective_date_later_than_calendar: {
    label: "Moved to the next session",
    guardrail: "G7",
    meaning: "Published after that day's early close (13:30 in Ramadan), so it counts for the next session. Later is safe: no look-ahead.",
  },
  effective_date_after_close: {
    label: "Mapped to a closed session",
    guardrail: "G7",
    meaning: "Published after its session's own close (13:30 in Ramadan) but mapped to that session. Held until the session date is corrected.",
    holds: true,
  },
};

export function FlagChip({ code, info }: { code: string; info?: Record<string, FlagInfo> }) {
  const f = (info ?? localized({ ...FLAG_LABEL }))[code] ?? { label: code.replaceAll("_", " "), guardrail: "", meaning: "" };
  const Icon = f.holds ? ShieldX : ShieldAlert;
  return (
    <span
      title={f.meaning}
      className={cn(
        "inline-flex h-6 items-center gap-1 rounded-md border px-1.5 text-[11px] font-medium",
        f.holds ? "border-neg/40 bg-neg-bg text-neg" : "border-warn/40 bg-warn-bg text-warn",
      )}
    >
      <Icon className="size-3" aria-hidden />
      {f.guardrail && <span className="num">{f.guardrail}</span>}
      {f.label}
    </span>
  );
}

export function DecisionChip({ decision }: { decision: FeedItem["decision"] }) {
  const map = {
    PASS: { icon: ShieldCheck, cls: "border-pos/40 bg-pos-bg text-pos", label: bi("Pass", "مقبول"), title: bi("Passed the quality checks: approved for use", "اجتاز فحوصات الجودة: معتمد للاستخدام") },
    REVIEW: { icon: ShieldAlert, cls: "border-warn/40 bg-warn-bg text-warn", label: bi("Review", "يحتاج مراجعة"), title: bi("Held for review: not used until it is fixed and passes", "معلَّق للمراجعة: لا يُستخدم حتى يُصحَّح ويجتاز الفحوص") },
    REJECT: { icon: ShieldX, cls: "border-neg/40 bg-neg-bg text-neg", label: bi("Reject", "مرفوض"), title: bi("Rejected: never used", "مرفوض: لا يُستخدم أبدًا") },
  }[decision];
  return (
    <span title={map.title} className={cn("inline-flex h-6 items-center gap-1 rounded-md border px-1.5 text-[11px] font-semibold", map.cls)}>
      <map.icon className="size-3" aria-hidden />
      {map.label}
    </span>
  );
}

/** Why an article was held (each reason as a chip), then its notes folded into one chip so the row stays readable. */
export function ArticleFlags({ flags, decision, info }: { flags: string[]; decision: FeedItem["decision"]; info: Record<string, FlagInfo> }) {
  const holding = decision === "PASS" ? [] : flags.filter((f) => info[f]?.holds);
  const notes = flags.filter((f) => !holding.includes(f));
  const noteText = notes.map((f) => info[f]?.label ?? f.replaceAll("_", " ")).join(" · ");
  return (
    <>
      {holding.map((f) => (
        <FlagChip key={f} code={f} info={info} />
      ))}
      {notes.length > 0 && (
        <span title={noteText} className="inline-flex h-6 items-center gap-1 rounded-md border border-border px-1.5 text-[11px] font-medium text-muted-foreground">
          {bi(`+${notes.length} ${notes.length === 1 ? "note" : "notes"}`, `+${arN(notes.length, "ملاحظة", "ملاحظات", "ملاحظتان")}`)}
          <span className="sr-only">: {noteText}</span>
        </span>
      )}
    </>
  );
}

/** Laya's three probabilities as one thin bar, with the numbers in the tooltip and for screen readers. */
function ToneBar({ a }: { a: FeedItem }) {
  const parts = [
    { key: "positive", value: a.positive, cls: "bg-pos" },
    { key: "neutral", value: a.neutral, cls: "bg-[var(--series-bench)]" },
    { key: "negative", value: a.negative, cls: "bg-neg" },
  ];
  const text = bi(`Positive ${pct(a.positive, 0)}, neutral ${pct(a.neutral, 0)}, negative ${pct(a.negative, 0)}`, `إيجابي ${pct(a.positive, 0)}، محايد ${pct(a.neutral, 0)}، سلبي ${pct(a.negative, 0)}`);
  return (
    <span className="inline-flex items-center gap-2" title={text}>
      <span className="flex h-1.5 w-20 gap-[2px] overflow-hidden rounded-full" aria-hidden>
        {parts.map((p) => (
          <span key={p.key} className={p.cls} style={{ width: `${p.value * 100}%` }} />
        ))}
      </span>
      <span className="num text-caption text-muted-foreground">
        {pct(Math.max(a.positive, a.neutral, a.negative), 0)}
        <span className="sr-only">{bi(" sure. ", " ثقة. ")}{text}</span>
      </span>
    </span>
  );
}

export function FeedArticle({ a, names, info = localized({ ...FLAG_LABEL }) }: { a: FeedItem; names: Record<string, string>; info?: Record<string, FlagInfo> }) {
  return (
    <article className="flex flex-col gap-2 py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
        <span className="font-medium text-text-2">{bi(a.source, SOURCE_AR[a.source] ?? a.source)}</span>
        <ArabicSource />
        <time dateTime={a.publishedAt} title={bi("Published, Cairo time", "وقت النشر بتوقيت القاهرة")}>
          {bi(`${cairoTime(a.publishedAt)} Cairo`, `${cairoTime(a.publishedAt)} القاهرة`)}
        </time>
        <span>
          {bi("counts for ", "يُحتسب ليوم ")}<span className="num text-text-2">{session(a.date)}</span>
        </span>
        <a href={a.url} target="_blank" rel="noopener noreferrer" className="ms-auto inline-flex items-center gap-1 font-medium text-link hover:underline">
          {bi("Open source", "افتح المصدر")}
          <ExternalLink className="size-3" aria-hidden />
          <span className="sr-only">{bi("(opens in a new tab)", "(يُفتح في علامة تبويب جديدة)")}</span>
        </a>
      </div>
      <h3 dir="rtl" lang="ar" className="ar text-right text-[16px] leading-7 font-medium text-foreground">
        <a href={a.url} target="_blank" rel="noopener noreferrer" className="hover:text-link hover:underline">
          {a.title}
        </a>
      </h3>
      {a.excerpt && (
        <p dir="rtl" lang="ar" className="ar line-clamp-2 text-right text-body text-muted-foreground">
          {a.excerpt}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <span className="flex flex-wrap gap-1.5">
          {a.tickers.map((t) => (
            <Link
              key={t}
              href={`/news?company=${t}`}
              scroll={false}
              title={bi(`Show only ${names[t] ?? t}`, `اعرض ${names[t] ?? t} فقط`)}
              className="num inline-flex h-6 items-center rounded-md border border-border bg-surface-2 px-2 text-[12px] font-semibold text-foreground hover:border-border-strong"
            >
              {t}
            </Link>
          ))}
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="text-caption text-subtle">{bi("Tone", "النبرة")}</span>
          <PolarityTag polarity={a.sentiment} />
          <ToneBar a={a} />
        </span>
        <span className="ms-auto flex flex-wrap items-center gap-1.5">
          <ArticleFlags flags={a.flags} decision={a.decision} info={info} />
          <DecisionChip decision={a.decision} />
        </span>
      </div>
    </article>
  );
}
