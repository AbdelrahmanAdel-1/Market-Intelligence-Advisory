import Link from "next/link";
import { ArrowUpRight, MoveUp } from "lucide-react";
import type { NewsMarket, NewsMeasure, NewsReaction } from "@/lib/data/schemas";
import { DASH, date, int, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ForestRow, ForestScale, PolarityTag } from "./parts";

/** Range and traded value are log ratios to the company's own normal; move and return are fractions. */
const LOG = new Set(["abnormal_range_0", "abnormal_range_1", "abnormal_range_5", "abnormal_volume_0"]);

export function measureText(key: string, v: number | null): string {
  if (v == null) return DASH;
  if (LOG.has(key)) return pct(Math.exp(v) - 1, 0, true);
  return `${num(v * 100, 2, true)} pp`;
}

function Cell({ k, m }: { k: string; m: NewsMeasure | undefined }) {
  if (!m || m.difference == null) return <td className="px-3 py-2.5 text-right text-muted-foreground">{DASH}</td>;
  const clear = m.low != null && m.high != null && (m.low > 0 || m.high < 0);
  return (
    <td className="px-3 py-2.5 text-right" title={`95% interval ${measureText(k, m.low)} to ${measureText(k, m.high)}`}>
      <span className={cn("num inline-flex items-center gap-1.5 text-dense", clear ? "font-semibold text-foreground" : "text-text-2")}>
        <span aria-hidden className={cn("inline-block size-2 rounded-full border-2", clear ? "border-[var(--series-news)] bg-[var(--series-news)]" : "border-[var(--series-bench)]")} />
        {measureText(k, m.difference)}
      </span>
      <span className="num block text-caption text-muted-foreground">{measureText(k, m.low)} to {measureText(k, m.high)}</span>
    </td>
  );
}

/** Groups of company-days against days with no news, on each market measure. */
export function ReactionTable({ rows, measures, caption, groupLabel }: { rows: NewsReaction[]; measures: NewsMarket["measures"]; caption: string; groupLabel: (g: string) => React.ReactNode }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full min-w-[920px] border-collapse text-body">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-border text-caption text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 text-left font-medium">Days with…</th>
            {measures.map((m) => <th key={m.key} scope="col" className="px-3 py-2 text-right font-medium">{m.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.group} className="border-b border-border last:border-0">
              <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">
                {groupLabel(r.group)}
                <span className="num block text-caption font-normal text-muted-foreground">{int(r.companyDays)} company-days</span>
              </th>
              {measures.map((m) => <Cell key={m.key} k={m.key} m={r.measures[m.key]} />)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ReactionKey() {
  return (
    <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-muted-foreground">
      <span className="inline-flex items-center gap-1.5"><span aria-hidden className="inline-block size-2 rounded-full bg-[var(--series-news)]" /> Bold, filled: the 95% interval excludes 0</span>
      <span className="inline-flex items-center gap-1.5"><span aria-hidden className="inline-block size-2 rounded-full border-2 border-[var(--series-bench)]" /> Hollow: could be chance</span>
      <span>% = above the company&apos;s normal · pp = percentage points</span>
    </p>
  );
}

/** How often each kind of news was present before a risk jump, against an ordinary company-day. */
export function JumpRates({ rates }: { rates: NewsMarket["jumpRates"] }) {
  return (
    <ul className="grid gap-4">
      {rates.map((r) => (
        <li key={r.condition} className="grid gap-1.5">
          <div className="flex items-baseline justify-between gap-3 text-dense">
            <span className="font-medium text-foreground">{r.condition}</span>
            <span className="num text-caption text-muted-foreground">{pct(r.low, 0)} to {pct(r.high, 0)}</span>
          </div>
          <Bar label="Before a jump" value={r.jumpRate} strong />
          <Bar label="Any company-day" value={r.baseRate} />
        </li>
      ))}
    </ul>
  );
}

function Bar({ label, value, strong = false }: { label: string; value: number | null; strong?: boolean }) {
  return (
    <div className="grid grid-cols-[7.5rem_1fr_3rem] items-center gap-2 text-caption">
      <span className="text-muted-foreground">{label}</span>
      <div className="h-2 rounded-full bg-surface-2">
        <div className="h-2 rounded-full" style={{ width: `${(value ?? 0) * 100}%`, background: strong ? "var(--series-news)" : "var(--series-bench)" }} />
      </div>
      <span className="num text-right text-dense text-foreground">{pct(value, 0)}</span>
    </div>
  );
}

/** The jumps themselves, each with the headlines from the window before it. */
export function JumpList({ jumps }: { jumps: NewsMarket["jumps"] }) {
  return (
    <ul className="divide-y divide-border">
      {jumps.map((j) => (
        <li key={`${j.ticker}-${j.date}`} className="grid gap-2 py-3 first:pt-0 main-md:grid-cols-[13rem_1fr]">
          <div className="text-dense">
            <div className="flex items-center gap-2">
              <Link href={`/news-analysis/${j.ticker}`} className="num font-semibold text-link hover:underline">{j.ticker}</Link>
              <span className="text-caption text-muted-foreground">{date(j.date)}</span>
            </div>
            <span className="num mt-0.5 inline-flex items-center gap-1 text-foreground">
              <MoveUp className="size-3.5 text-warn" aria-hidden />#{j.rankBefore} → #{j.rank} higher
            </span>
            <span className="num block text-caption text-muted-foreground">
              {j.articles ? `${j.articles} articles, ${j.negative} negative` : "no articles"}{j.events ? ` · ${j.events} events*` : ""}{j.riskSignals ? `, ${j.riskSignals} risk signals*` : ""}
            </span>
          </div>
          {j.headlines.length ? (
            <ul className="grid gap-1.5">
              {j.headlines.slice(0, 3).map((h) => (
                <li key={h.url} className="flex items-start gap-2 text-dense">
                  <PolarityTag polarity={h.label} className="mt-0.5 w-[4.5rem] shrink-0" />
                  <a href={h.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar line-clamp-1 flex-1 text-right text-text-2 hover:text-link">{h.title}</a>
                  <span className="num shrink-0 text-caption text-muted-foreground">{date(h.date)}</span>
                  <ArrowUpRight className="mt-1 size-3 shrink-0 text-muted-foreground" aria-hidden />
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-dense text-muted-foreground">No news in the window before this jump: the move came without a headline.</p>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Within-company correlations with their 95% intervals. */
export function CorrelationRows({ rows }: { rows: NewsMarket["correlations"] }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="News and volatility correlations">
      <table className="w-full min-w-[560px] border-collapse text-body">
        <thead className="border-b border-border text-left text-caption text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">When a company has…</th>
            <th scope="col" className="px-3 py-2 font-medium">Correlation with its volatility<ForestScale span={0.5} left="opposite −0.5" right="together +0.5" /></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-border last:border-0">
              <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">
                {r.label}{r.kind === "llm" && "*"}
                <span className="num block text-caption font-normal text-muted-foreground">{int(r.n)} company-weeks</span>
              </th>
              <td className="px-3 py-2.5"><ForestRow value={{ difference: r.r, low: r.low, high: r.high }} span={0.5} unit="" label={r.label} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
