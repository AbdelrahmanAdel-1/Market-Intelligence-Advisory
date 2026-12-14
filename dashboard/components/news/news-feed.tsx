import Link from "next/link";
import { ExternalLink } from "lucide-react";
import { Delta } from "@/components/data/delta";
import { RouteChip } from "@/components/data/route-chip";
import type { ArticleWithNlp } from "@/lib/data/schemas";
import { DASH, cairoTime, num, session } from "@/lib/format";
import { EVENT_LABEL, SOURCE_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";

/** One company on an article: ticker, its sentiment (PASS only, else "—") and its route. */
function CompanyChip({ a, ticker }: { a: ArticleWithNlp; ticker: string }) {
  const link = a.companies.find((c) => c.ticker === ticker)!;
  const rec = a.nlp.find((n) => n.ticker === ticker);
  const unverified = link.match !== "verified" && link.match !== "title";
  return (
    <span
      className={cn("inline-flex h-6 items-center gap-1.5 rounded-md border bg-surface-2 pr-1 pl-2 text-[12px]", unverified ? "border-dashed border-border-strong" : "border-border")}
      title={unverified ? "Company link not verified (alias or review match)" : "Company link from the source's tag or the title"}
    >
      <Link href={`/companies/${ticker}`} className="num font-semibold text-foreground hover:text-link">
        {ticker}
      </Link>
      {rec?.route === "PASS" ? (
        <Delta value={rec.score} format={(v) => num(v, 2, true)} className="text-[12px]" label={`${ticker} sentiment`} />
      ) : (
        <span className="text-subtle" aria-label="Not PASS: no sentiment used">
          {DASH}
        </span>
      )}
      {rec && <RouteChip route={rec.route} className="h-[18px] px-1 text-[10px]" />}
    </span>
  );
}

export function NewsItem({ a }: { a: ArticleWithNlp }) {
  const events = [...new Set(a.nlp.filter((n) => n.route === "PASS").map((n) => n.event.type))];
  return (
    <article className="flex flex-col gap-2 py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
        <span className="font-medium text-text-2">{SOURCE_LABEL[a.source]}</span>
        <time dateTime={a.publishedAtUtc} title="Published, Cairo time">
          {cairoTime(a.publishedAtUtc)} Cairo
        </time>
        <span>
          affects <span className="num text-text-2">{session(a.sessionDate)}</span>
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
      <div className="flex flex-wrap items-center gap-1.5">
        {a.companies.length ? (
          a.companies.map((c) => <CompanyChip key={c.ticker} a={a} ticker={c.ticker} />)
        ) : (
          <span className="text-caption text-subtle">No company tag</span>
        )}
        {events.map((e) => (
          <span key={e} className="rounded-sm border border-border px-1.5 text-[11px] leading-5 text-muted-foreground">
            {EVENT_LABEL[e]}
          </span>
        ))}
      </div>
    </article>
  );
}

/** Removable chips for the active filters (plain links: work without JS). */
export function ActiveFilters({ chips }: { chips: { label: string; href: string }[] }) {
  if (!chips.length) return null;
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Active filters">
      {chips.map((c) => (
        <li key={c.label}>
          <Link href={c.href} scroll={false} className="inline-flex h-6 items-center gap-1 rounded-md bg-surface-3 px-2 text-[12px] text-text-2 hover:text-foreground" aria-label={`Remove filter: ${c.label}`}>
            {c.label}
            <span aria-hidden className="text-subtle">
              ×
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function Pagination({ page, pages, href }: { page: number; pages: number; href: (p: number) => string }) {
  if (pages <= 1) return null;
  const nums = [...new Set([1, page - 1, page, page + 1, pages].filter((p) => p >= 1 && p <= pages))].sort((a, b) => a - b);
  const item = "inline-flex h-8 min-w-8 items-center justify-center rounded-md border border-border px-2.5 text-[13px]";
  return (
    <nav aria-label="Pages" className="flex flex-wrap items-center gap-1">
      {page > 1 ? (
        <Link href={href(page - 1)} className={cn(item, "text-text-2 hover:border-border-strong")}>
          Previous
        </Link>
      ) : (
        <span className={cn(item, "text-subtle opacity-60")} aria-disabled="true">
          Previous
        </span>
      )}
      {nums.map((p, i) => (
        <span key={p} className="flex items-center gap-1">
          {i > 0 && p - nums[i - 1] > 1 && <span className="px-1 text-subtle">…</span>}
          <Link href={href(p)} aria-current={p === page ? "page" : undefined} className={cn(item, "num", p === page ? "border-primary/60 bg-surface-3 text-foreground" : "text-text-2 hover:border-border-strong")}>
            {p}
          </Link>
        </span>
      ))}
      {page < pages ? (
        <Link href={href(page + 1)} className={cn(item, "text-text-2 hover:border-border-strong")}>
          Next
        </Link>
      ) : (
        <span className={cn(item, "text-subtle opacity-60")} aria-disabled="true">
          Next
        </span>
      )}
    </nav>
  );
}
