import { AlertTriangle, BadgeCheck, CircleDashed } from "lucide-react";
import type { DataQualityReport } from "@/lib/data/schemas";
import { int, pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SOURCE_COLORS } from "./model";

const SOURCE_KEY: Record<string, keyof typeof SOURCE_COLORS> = { "Amwal Al Ghad": "amwal", "Al Mal": "almal" };

/** A 100% bar split by source, scaled to `scale` (the raw record count). */
function SourceBar({ bySource, scale }: { bySource: Record<string, number>; scale: number }) {
  return (
    <div aria-hidden className="flex h-3 overflow-hidden rounded-[3px] bg-surface-2">
      {Object.entries(bySource).map(([src, n]) => (
        <span key={src} className="h-full border-r border-surface-1 last:border-0" style={{ width: `${(n / scale) * 100}%`, background: SOURCE_KEY[src] ? SOURCE_COLORS[SOURCE_KEY[src]] : "var(--subtle)" }} />
      ))}
    </div>
  );
}

function sourceText(bySource: Record<string, number>) {
  return Object.entries(bySource)
    .map(([src, n]) => `${src} ${int(n)}`)
    .join(", ");
}

/** Raw records → unique articles, one step per rule in scripts/prepare_data.py. */
export function DedupFunnel({ r }: { r: DataQualityReport }) {
  const steps = [
    { label: "Dropped: no publication date", detail: "Al Mal pages that returned HTTP 400", n: r.droppedMissingDate },
    { label: "Merged: Al Mal re-scrapes of the same URL", detail: "Identical bodies; their company tags are unioned", n: r.urlDuplicatesMerged },
    { label: "Removed: exact duplicate bodies", detail: "Same SHA-256 of the body text", n: r.bodyHashDuplicatesRemoved },
  ];
  return (
    <ol className="grid gap-4">
      <li>
        <div className="flex items-baseline justify-between gap-3">
          <span className="font-medium text-text-2">Raw records</span>
          <span className="num text-lead font-semibold text-foreground">{int(r.rawRecords)}</span>
        </div>
        <div className="mt-1.5">
          <SourceBar bySource={r.rawBySource} scale={r.rawRecords} />
        </div>
        <div className="num mt-1 text-caption text-muted-foreground">{sourceText(r.rawBySource)}</div>
      </li>
      {steps.map((s) => (
        <li key={s.label} className="flex items-baseline justify-between gap-3 border-l-2 border-border pl-3">
          <span>
            <span className="block text-dense text-text-2">{s.label}</span>
            <span className="block text-caption text-muted-foreground">{s.detail}</span>
          </span>
          <span className="num text-dense font-medium whitespace-nowrap text-neg">−{int(s.n)}</span>
        </li>
      ))}
      <li className="border-t border-border pt-3">
        <div className="flex items-baseline justify-between gap-3">
          <span className="font-medium text-foreground">Unique articles</span>
          <span className="num text-lead font-semibold text-foreground">{int(r.uniqueArticles)}</span>
        </div>
        <div className="mt-1.5">
          <SourceBar bySource={r.uniqueBySource} scale={r.rawRecords} />
        </div>
        <div className="num mt-1 text-caption text-muted-foreground">
          {sourceText(r.uniqueBySource)}. {int(r.emptyBodyArticles)} have an empty body and show the title only.
        </div>
      </li>
    </ol>
  );
}

type Trust = "verified" | "review" | "unverified";
const MATCH_LEVELS: Record<string, { label: string; detail: string; trust: Trust }> = {
  tag_archive_heading_verified: { label: "Tag archive heading", detail: "Listed on the company's Al Mal tag page", trust: "verified" },
  title_match: { label: "Title match", detail: "Company named in the headline", trust: "verified" },
  title_match_candidate_review: { label: "Title match, candidate", detail: "Possible headline match", trust: "review" },
  body_mention_boundary_unconfirmed_review: { label: "Body mention", detail: "Word boundary not confirmed", trust: "review" },
  alias_derived_unverified: { label: "Alias dictionary", detail: "Amwal Al Ghad, matched on Al Mal's queries", trust: "unverified" },
};
const TRUST = {
  verified: { label: "Verified", icon: BadgeCheck, className: "bg-pos-bg text-pos" },
  review: { label: "Review", icon: AlertTriangle, className: "bg-warn-bg text-warn" },
  unverified: { label: "Unverified", icon: CircleDashed, className: "border border-dashed border-border-strong text-muted-foreground" },
} as const;

function TrustChip({ trust }: { trust: Trust }) {
  const t = TRUST[trust];
  return (
    <span className={cn("inline-flex h-5 items-center gap-1 rounded-sm px-1.5 text-[11px] font-medium whitespace-nowrap", t.className)}>
      <t.icon className="size-3" aria-hidden />
      {t.label}
    </span>
  );
}

export function MatchLevels({ r }: { r: DataQualityReport }) {
  const entries = Object.entries(r.companyLinksByMatchLevel).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((s, [, n]) => s + n, 0);
  const max = Math.max(...entries.map(([, n]) => n));
  return (
    <div>
      <ul className="grid gap-3">
        {entries.map(([key, n]) => {
          const m = MATCH_LEVELS[key] ?? { label: key.replace(/_/g, " "), detail: "", trust: "review" as const };
          return (
            <li key={key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
              <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="text-dense font-medium text-text-2">{m.label}</span>
                <TrustChip trust={m.trust} />
                <span className="w-full text-caption text-muted-foreground">{m.detail}</span>
              </span>
              <span className="num text-right text-dense">
                <span className="font-semibold text-foreground">{int(n)}</span>
                <span className="ml-1.5 text-muted-foreground">{pct(n / total, 0)}</span>
              </span>
              <span aria-hidden className="col-span-2 h-2 rounded-r-[3px] bg-surface-2">
                <span className="block h-full rounded-r-[3px]" style={{ width: `${(n / max) * 100}%`, background: "var(--seq-4)" }} />
              </span>
            </li>
          );
        })}
      </ul>
      <p className="num mt-4 text-caption text-muted-foreground">
        {int(total)} article–company links across {int(r.articlesWithCompanies)} articles and {int(r.distinctCompanies)} companies. {int(r.aliasLinksAdded)} alias links came from a dictionary of {int(r.aliasDictionarySize)} names.
      </p>
    </div>
  );
}

const BODY_STATUS: Record<string, string> = {
  primary_article_body_extracted_quality_unverified: "Body extracted, quality unverified",
  short_or_partial_body_review: "Short or partial body (review)",
  http_400: "HTTP 400, no page",
};
const QUALITY_FLAG: Record<string, string> = {
  article_end_boundary_not_observed: "Article end boundary not observed",
  short_body_under_100_words: "Body under 100 words",
  body_under_150_words_review: "Body under 150 words (review)",
  related_section_separated: "Related-links section separated",
  trafilatura_fallback_review: "Fallback extractor used (review)",
  high_link_density_review: "High link density (review)",
};

/** Counts with their share of a stated base, so every number says what it was counted over. */
export function CountList({ counts, labels, base, caption }: { counts: Record<string, number>; labels: Record<string, string>; base: number; caption: string }) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  return (
    <table className="w-full text-dense">
      <caption className="mb-2 text-left text-caption text-muted-foreground">{caption}</caption>
      <tbody>
        {entries.map(([key, n]) => (
          <tr key={key} className="border-b border-border/60 last:border-0">
            <th scope="row" className="py-1.5 pr-3 text-left font-normal text-text-2">
              {labels[key] ?? key.replace(/_/g, " ")}
            </th>
            <td className="num py-1.5 pr-3 text-right font-medium text-foreground">{int(n)}</td>
            <td className="num w-14 py-1.5 text-right text-muted-foreground">{pct(n / base, n / base < 0.01 ? 2 : 0)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export { BODY_STATUS, QUALITY_FLAG };
