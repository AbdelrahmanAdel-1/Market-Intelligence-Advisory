import Link from "next/link";
import { ExternalLink, ShieldAlert, ShieldCheck, ShieldX } from "lucide-react";
import { PolarityTag } from "@/components/news-analysis/parts";
import type { FeedItem } from "@/lib/data/schemas";
import { cairoTime, pct, session } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Plain names for the guardrail findings an article can carry. `holds`: it stops the article (REVIEW); the rest are notes. */
export const FLAG_LABEL: Record<string, { label: string; guardrail: string; meaning: string; holds?: boolean }> = {
  laya_aggregation_methods_disagree: {
    label: "Laya methods disagree",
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

export function FlagChip({ code }: { code: string }) {
  const f = FLAG_LABEL[code] ?? { label: code, guardrail: "", meaning: "" };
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
    PASS: { icon: ShieldCheck, cls: "border-pos/40 bg-pos-bg text-pos", title: "Passed every guardrail: allowed into the features" },
    REVIEW: { icon: ShieldAlert, cls: "border-warn/40 bg-warn-bg text-warn", title: "Held for review: not used in the features" },
    REJECT: { icon: ShieldX, cls: "border-neg/40 bg-neg-bg text-neg", title: "Rejected: never used" },
  }[decision];
  return (
    <span title={map.title} className={cn("inline-flex h-6 items-center gap-1 rounded-md border px-1.5 text-[11px] font-semibold", map.cls)}>
      <map.icon className="size-3" aria-hidden />
      {decision}
    </span>
  );
}

/** Laya's three probabilities as one thin bar, with the numbers in the tooltip and for screen readers. */
function ToneBar({ a }: { a: FeedItem }) {
  const parts = [
    { key: "positive", value: a.positive, cls: "bg-pos" },
    { key: "neutral", value: a.neutral, cls: "bg-[var(--series-bench)]" },
    { key: "negative", value: a.negative, cls: "bg-neg" },
  ];
  const text = `Positive ${pct(a.positive, 0)}, neutral ${pct(a.neutral, 0)}, negative ${pct(a.negative, 0)}`;
  return (
    <span className="inline-flex items-center gap-2" title={text}>
      <span className="flex h-1.5 w-20 gap-[2px] overflow-hidden rounded-full" aria-hidden>
        {parts.map((p) => (
          <span key={p.key} className={p.cls} style={{ width: `${p.value * 100}%` }} />
        ))}
      </span>
      <span className="num text-caption text-muted-foreground">
        {pct(Math.max(a.positive, a.neutral, a.negative), 0)}
        <span className="sr-only"> sure. {text}</span>
      </span>
    </span>
  );
}

export function FeedArticle({ a, names }: { a: FeedItem; names: Record<string, string> }) {
  return (
    <article className="flex flex-col gap-2 py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
        <span className="font-medium text-text-2">{a.source}</span>
        <time dateTime={a.publishedAt} title="Published, Cairo time">
          {cairoTime(a.publishedAt)} Cairo
        </time>
        <span>
          counts for <span className="num text-text-2">{session(a.date)}</span>
        </span>
        <a href={a.url} target="_blank" rel="noopener noreferrer" className="ml-auto inline-flex items-center gap-1 font-medium text-link hover:underline">
          Open source
          <ExternalLink className="size-3" aria-hidden />
          <span className="sr-only">(opens in a new tab)</span>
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
              title={`Show only ${names[t] ?? t}`}
              className="num inline-flex h-6 items-center rounded-md border border-border bg-surface-2 px-2 text-[12px] font-semibold text-foreground hover:border-border-strong"
            >
              {t}
            </Link>
          ))}
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="text-caption text-subtle">Laya</span>
          <PolarityTag polarity={a.sentiment} />
          <ToneBar a={a} />
        </span>
        <span className="ml-auto flex flex-wrap items-center gap-1.5">
          {a.flags.map((f) => (
            <FlagChip key={f} code={f} />
          ))}
          <DecisionChip decision={a.decision} />
        </span>
      </div>
    </article>
  );
}
