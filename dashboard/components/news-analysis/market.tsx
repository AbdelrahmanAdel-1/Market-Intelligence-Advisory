import Link from "next/link";
import { ArrowUpRight, MoveUp } from "lucide-react";
import type { NewsMarket, NewsMeasure, NewsReaction } from "@/lib/data/schemas";
import { DASH, date, int, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ForestRow, ForestScale, PolarityTag } from "./parts";
import { arN, bi } from "@/lib/bi";
import { apiTextIn } from "@/i18n/data-ar";

/** A label from the research payload, in the app language. */
export const api = (s: string): string => (s.endsWith("*") ? `${api(s.slice(0, -1))}*` : bi(s, apiTextIn(s, "ar")));

/** Range and traded value are log ratios to the company's own normal; move and return are fractions. */
const LOG = new Set(["abnormal_range_0", "abnormal_range_1", "abnormal_range_5", "abnormal_volume_0"]);

export function measureText(key: string, v: number | null): string {
  if (v == null) return DASH;
  if (LOG.has(key)) return pct(Math.exp(v) - 1, 0, true);
  return bi(`${num(v * 100, 2, true)} pp`, `${num(v * 100, 2, true)} نقطة مئوية`);
}

function Cell({ k, m }: { k: string; m: NewsMeasure | undefined }) {
  if (!m || m.difference == null) return <td className="px-3 py-2.5 text-end text-muted-foreground">{DASH}</td>;
  const clear = m.low != null && m.high != null && (m.low > 0 || m.high < 0);
  return (
    <td className="px-3 py-2.5 text-end" title={bi(`95% interval ${measureText(k, m.low)} to ${measureText(k, m.high)}`, `النطاق المرجّح (95%) من ${measureText(k, m.low)} إلى ${measureText(k, m.high)}`)}>
      <span className={cn("num inline-flex items-center gap-1.5 text-dense", clear ? "font-semibold text-foreground" : "text-text-2")}>
        <span aria-hidden className={cn("inline-block size-2 rounded-full border-2", clear ? "border-[var(--series-news)] bg-[var(--series-news)]" : "border-[var(--series-bench)]")} />
        {measureText(k, m.difference)}
      </span>
      <span className="num block text-caption text-muted-foreground">{measureText(k, m.low)} {bi("to", "إلى")} {measureText(k, m.high)}</span>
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
            <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Days with…", "أيام فيها…")}</th>
            {measures.map((m) => <th key={m.key} scope="col" className="px-3 py-2 text-end font-medium">{api(m.label)}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.group} className="border-b border-border last:border-0">
              <th scope="row" className="px-3 py-2.5 text-start font-medium text-foreground">
                {groupLabel(r.group)}
                <span className="num block text-caption font-normal text-muted-foreground">{bi(`${int(r.companyDays)} company-days`, `${arN(r.companyDays, "يوم شركة", "أيام شركة", "يوما شركة")}`)}</span>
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
      <span className="inline-flex items-center gap-1.5"><span aria-hidden className="inline-block size-2 rounded-full bg-[var(--series-news)]" /> {bi("Bold, filled: the 95% interval excludes 0", "عريض وممتلئ: النطاق المرجّح (95%) لا يشمل 0")}</span>
      <span className="inline-flex items-center gap-1.5"><span aria-hidden className="inline-block size-2 rounded-full border-2 border-[var(--series-bench)]" /> {bi("Hollow: could be chance", "مفرّغ: قد يكون صدفة")}</span>
      <span>{bi("% = above the company’s normal · pp = percentage points", "% = فوق المعتاد للشركة · نقطة مئوية = فرق بين نسبتين")}</span>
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
            <span className="font-medium text-foreground">{api(r.condition)}</span>
            <span className="num text-caption text-muted-foreground">{pct(r.low, 0)} {bi("to", "إلى")} {pct(r.high, 0)}</span>
          </div>
          <Bar label={bi("Before a jump", "قبل قفزة")} value={r.jumpRate} strong />
          <Bar label={bi("Any company-day", "أي يوم لأي شركة")} value={r.baseRate} />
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
      <span className="num text-end text-dense text-foreground">{pct(value, 0)}</span>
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
              <MoveUp className="size-3.5 text-warn" aria-hidden />{bi(`#${j.rankBefore} → #${j.rank} higher`, `من #${j.rankBefore} إلى #${j.rank} أعلى`)}
            </span>
            <span className="num block text-caption text-muted-foreground">
              {j.articles ? bi(`${j.articles} articles, ${j.negative} negative`, `${arN(j.articles, "مقالة", "مقالات", "مقالتان")}، منها ${j.negative} سلبية`) : bi("no articles", "لا مقالات")}{j.events ? bi(` · ${j.events} events*`, ` · ${arN(j.events, "حدث", "أحداث", "حدثان")}*`) : ""}{j.riskSignals ? bi(`, ${j.riskSignals} risk signals*`, `، ${arN(j.riskSignals, "إشارة خطر", "إشارات خطر", "إشارتا خطر")}*`) : ""}
            </span>
          </div>
          {j.headlines.length ? (
            <ul className="grid gap-1.5">
              {j.headlines.slice(0, 3).map((h) => (
                <li key={h.url} className="flex items-start gap-2 text-dense">
                  <PolarityTag polarity={h.label} className="mt-0.5 w-[4.5rem] shrink-0" />
                  <a href={h.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar line-clamp-1 flex-1 text-start text-text-2 hover:text-link">{h.title}</a>
                  <span className="num shrink-0 text-caption text-muted-foreground">{date(h.date)}</span>
                  <ArrowUpRight className="mt-1 size-3 shrink-0 text-muted-foreground" aria-hidden />
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-dense text-muted-foreground">{bi("No news in the window before this jump: the move came without a headline.", "لا أخبار في الفترة التي سبقت هذه القفزة: جاءت الحركة بلا عنوان.")}</p>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Within-company correlations with their 95% intervals. */
export function CorrelationRows({ rows }: { rows: NewsMarket["correlations"] }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("News and volatility correlations", "الارتباط بين الأخبار والتذبذب")}>
      <table className="w-full min-w-[560px] border-collapse text-body">
        <thead className="border-b border-border text-start text-caption text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 text-start font-medium">{bi("When a company has…", "حين يكون لشركة…")}</th>
            <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Correlation with its volatility", "الارتباط بتذبذبها")}<ForestScale span={0.5} left={bi("opposite −0.5", "عكسي −0.5")} right={bi("together +0.5", "معًا +0.5")} /></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-border last:border-0">
              <th scope="row" className="px-3 py-2.5 text-start font-medium text-foreground">
                {api(r.label)}{r.kind === "llm" && "*"}
                <span className="num block text-caption font-normal text-muted-foreground">{bi(`${int(r.n)} company-weeks`, arN(r.n, "أسبوع شركة", "أسابيع شركة", "أسبوعا شركة"))}</span>
              </th>
              <td className="px-3 py-2.5"><ForestRow value={{ difference: r.r, low: r.low, high: r.high }} span={0.5} unit="" label={api(r.label)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
