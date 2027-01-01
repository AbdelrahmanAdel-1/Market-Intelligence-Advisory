import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, Minus, Newspaper } from "lucide-react";
import { RiskLightTag } from "@/components/risk-ranking/risk-light";
import type { PocCompany } from "@/lib/data/schemas";
import { DASH, egp, int, pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { bi } from "@/lib/bi";
import { industryIn } from "@/i18n/data-ar";
import { currentLocale } from "@/lib/locale";

/** Signed change with an arrow, so up/down never depends on colour alone. */
export function Change({ value, className }: { value: number | null; className?: string }) {
  if (value == null) return <span className={cn("text-muted-foreground", className)}>{DASH}</span>;
  const Icon = value > 0.0005 ? ArrowUpRight : value < -0.0005 ? ArrowDownRight : Minus;
  return (
    <span className={cn("num inline-flex items-center gap-0.5 font-medium", value > 0.0005 ? "text-pos" : value < -0.0005 ? "text-neg" : "text-muted-foreground", className)}>
      <Icon className="size-3.5" aria-hidden />
      {pct(value, 1, true)}
    </span>
  );
}

/**
 * Server-rendered SVG sparkline: no chart library, so a grid of 15 cards stays light.
 * Decorative: the numbers next to it carry the meaning.
 */
export function Sparkline({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2) return null;
  const w = 120;
  const h = 32;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const y = (v: number) => (hi === lo ? h / 2 : 2 + (1 - (v - lo) / (hi - lo)) * (h - 4));
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * w).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const up = values.at(-1)! >= values[0];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden className={cn("h-8 w-full overflow-visible", className)}>
      <polyline points={pts} fill="none" strokeWidth={1.75} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" stroke={up ? "var(--pos)" : "var(--neg)"} />
    </svg>
  );
}

/** One company on the list page: everything a first look needs, the rest one click away. */
/** `query` carries the model and date context (for example "?model=b&date=…") to the company page. */
export function CompanyCard({ c, query = "" }: { c: PocCompany; query?: string }) {
  return (
    <Link
      href={`/companies/${c.ticker}${query}`}
      className="group flex min-w-0 flex-col gap-3 rounded-lg border border-border bg-surface-1 p-4 transition-colors hover:border-border-strong hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <span className="num text-[15px] font-semibold text-foreground">{c.ticker}</span>
            <span className="truncate text-caption text-muted-foreground">{industryIn(c.industry, currentLocale())}</span>
          </div>
          <div className="truncate text-dense text-text-2 group-hover:text-foreground">{c.nameEn}</div>
          {c.nameAr && (
            <div dir="rtl" lang="ar" className="ar truncate text-left text-caption text-subtle rtl:text-right">
              {c.nameAr}
            </div>
          )}
        </div>
        {c.light && <RiskLightTag light={c.light} />}
      </div>

      <Sparkline values={c.spark} />

      <dl className="grid grid-cols-3 gap-2 text-dense">
        <div className="min-w-0">
          <dt className="text-caption text-muted-foreground">{bi("Last close", "آخر إغلاق")}</dt>
          <dd className="num truncate text-foreground">{egp(c.lastClose)}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-caption text-muted-foreground">{bi("1 year", "سنة واحدة")}</dt>
          <dd><Change value={c.yearChange} /></dd>
        </div>
        <div className="min-w-0">
          <dt className="text-caption text-muted-foreground">{bi("Volatility rank", "ترتيب التذبذب")}</dt>
          <dd className="num text-foreground">{c.riskRank == null ? DASH : `#${c.riskRank}`}<span className="text-muted-foreground">{bi(" of 15", " من 15")}</span></dd>
        </div>
      </dl>

      <div className="flex items-center gap-1.5 border-t border-border/60 pt-2.5 text-caption text-muted-foreground">
        <Newspaper className="size-3.5" aria-hidden />
        {c.articles ? (
          <span>
            <span className="num text-text-2">{int(c.articles)}</span> {bi("articles", "مقالة")} · <span className="num text-text-2">{pct(c.negativeShare, 0)}</span> {bi("negative", "سلبية")}
          </span>
        ) : (
          <span>{bi("No articles in the study year", "لا مقالات في سنة الدراسة")}</span>
        )}
      </div>
    </Link>
  );
}

export const TONE: Record<"positive" | "neutral" | "negative", { label: string; className: string; sign: string }> = {
  positive: { get label() { return bi("Positive", "إيجابية"); }, className: "bg-pos-bg text-pos", sign: "+" },
  neutral: { get label() { return bi("Neutral", "محايدة"); }, className: "bg-surface-2 text-text-2", sign: "•" },
  negative: { get label() { return bi("Negative", "سلبية"); }, className: "bg-neg-bg text-neg", sign: "−" },
};

export function ToneTag({ tone }: { tone: keyof typeof TONE }) {
  const t = TONE[tone];
  return (
    <span className={cn("inline-flex h-5 items-center gap-1 rounded-sm px-1.5 text-[11px] font-semibold whitespace-nowrap", t.className)}>
      <span aria-hidden>{t.sign}</span>
      {t.label}
    </span>
  );
}
