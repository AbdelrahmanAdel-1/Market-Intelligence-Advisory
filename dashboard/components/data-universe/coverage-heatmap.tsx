"use client";

import { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import type { NewsCoverage } from "@/lib/data/schemas";
import { int, month, monthShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { isArabic } from "./model";
import { bi } from "@/lib/bi";

/** Sequential indigo bins (design-spec §5). Zero is never binned: zero months stay blank. */
export const COVERAGE_BINS = [
  { min: 1, label: "1", color: "var(--seq-1)" },
  { min: 2, label: "2–3", color: "var(--seq-2)" },
  { min: 4, label: "4–6", color: "var(--seq-3)" },
  { min: 7, label: "7–11", color: "var(--seq-4)" },
  { min: 12, label: "12+", color: "var(--seq-5)" },
];
const binColor = (n: number) => [...COVERAGE_BINS].reverse().find((b) => n >= b.min)?.color;

const DEFAULT_ROWS = 25;

/**
 * Companies × months heatmap of REAL article counts from article_companies (one count per
 * article and company). Months of the POC study year are marked on the axis.
 */
export function CoverageHeatmap({ coverage, poc, linkable }: { coverage: NewsCoverage; poc: { from: string; to: string }; linkable: string[] }) {
  const [showAll, setShowAll] = useState(false);
  const [hover, setHover] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  const { months } = coverage;
  const pocFrom = poc.from.slice(0, 7);
  const pocTo = poc.to.slice(0, 7);
  const inPoc = (m: string) => m >= pocFrom && m <= pocTo;

  const rows = useMemo(() => coverage.byCompany.filter((c) => c.total > 0).map((c) => ({ ...c, name: c.name ?? "" })), [coverage.byCompany]);

  const shown = showAll ? rows : rows.slice(0, DEFAULT_ROWS);
  const cols = { gridTemplateColumns: `repeat(${months.length}, minmax(0, 1fr))` };
  const hovered = hover ? shown[hover.r] : null;

  return (
    <div>
      <div className="mb-3">
        <CoverageLegend />
      </div>

      <div ref={frame} className="relative" onMouseLeave={() => setHover(null)}>
        <div className="relative overflow-x-auto" dir="ltr">
          <div className="min-w-[660px]" role="group" aria-label={bi("Articles per company and month; blank cells have no articles. Use the table view for values.", "المقالات لكل شركة وشهر؛ الخلايا الفارغة بلا مقالات. استخدم عرض الجدول للقيم.")}>
            {shown.map((row, r) => (
              <div key={row.companyId} className="grid grid-cols-[164px_1fr_44px] items-center gap-3 hover:bg-surface-2/60">
                <span className="flex min-w-0 items-baseline gap-2 py-[1px]">
                  {linkable.includes(row.ticker) ? (
                    <Link href={`/companies/${row.ticker}`} className="tap num text-dense font-semibold text-foreground hover:text-link hover:underline">
                      {row.ticker}
                    </Link>
                  ) : (
                    <span className="tap num text-dense font-semibold text-foreground">{row.ticker}</span>
                  )}
                  <span className={cn("truncate text-[12px] text-muted-foreground", isArabic(row.name) && "ar")} dir={isArabic(row.name) ? "rtl" : undefined} lang={isArabic(row.name) ? "ar" : undefined} title={row.name}>
                    {row.name}
                  </span>
                </span>
                <div className="grid gap-[2px] py-[1px]" style={cols}>
                  {row.counts.map((n, i) => (
                    <span
                      key={months[i]}
                      onMouseEnter={(e) => {
                        const box = frame.current?.getBoundingClientRect();
                        const me = e.currentTarget.getBoundingClientRect();
                        setHover({ r, c: i, x: me.left - (box?.left ?? 0) + me.width / 2, y: me.top - (box?.top ?? 0) });
                      }}
                      className={cn("h-4 rounded-[2px]", hover?.r === r && hover.c === i && "outline-2 outline-offset-1 outline-foreground")}
                      style={n > 0 ? { background: binColor(n) } : undefined}
                    />
                  ))}
                </div>
                <span className="num text-right text-dense text-text-2">{int(row.total)}</span>
              </div>
            ))}
            {/* month axis: the first month and every January */}
            <div className="mt-1.5 grid grid-cols-[164px_1fr_44px] gap-3">
              <span className="text-[11px] text-subtle">{bi("Company", "الشركة")}</span>
              <div className="grid gap-[2px]" style={cols}>
                {months.map((m, i) => (
                  <span key={m} className="relative text-[11px] whitespace-nowrap text-subtle">
                    {(i === 0 || m.endsWith("-01")) && monthShort(m)}
                    {m === pocFrom && <span className="absolute top-3.5 left-0 font-medium text-link">{bi("Study year", "سنة الدراسة")}</span>}
                  </span>
                ))}
              </div>
              <span className="text-right text-[11px] text-subtle">{bi("Total", "المجموع")}</span>
            </div>
          </div>
        </div>
        {hover && hovered && (
          <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full pb-2" style={{ left: hover.x, top: hover.y }}>
            <TooltipCard title={`${hovered.ticker}, ${month(months[hover.c])}`}>
              <TooltipRow label={bi("Articles", "المقالات")} value={int(hovered.counts[hover.c])} strong />
              {inPoc(months[hover.c]) && <div className="mt-1 text-muted-foreground">{bi("In the study year", "ضمن سنة الدراسة")}</div>}
            </TooltipCard>
          </div>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-[12px] text-muted-foreground">
        <span className="num">
          {bi(`Showing ${shown.length} of ${rows.length} companies with at least one article, sorted by total.`, `عرض ${shown.length} من ${rows.length} شركة لها مقال واحد على الأقل، مرتبة حسب المجموع.`)}
        </span>
        {rows.length > DEFAULT_ROWS && (
          <button type="button" onClick={() => setShowAll((s) => !s)} className="h-8 rounded-md border border-border px-3 font-medium text-text-2 transition-colors hover:border-border-strong hover:text-foreground" aria-expanded={showAll}>
            {showAll ? bi(`Show top ${DEFAULT_ROWS}`, `اعرض أعلى ${DEFAULT_ROWS}`) : bi(`Show all ${rows.length}`, `اعرض الكل (${rows.length})`)}
          </button>
        )}
      </div>
    </div>
  );
}

export function CoverageLegend() {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[12px] text-muted-foreground">
      <span className="flex items-center gap-2">
        {bi("Articles per month", "المقالات في الشهر")}
        <span className="flex gap-[2px]" dir="ltr">
          {COVERAGE_BINS.map((b) => (
            <span key={b.min} className="flex flex-col items-center gap-0.5">
              <span aria-hidden className="h-3 w-7 rounded-[2px]" style={{ background: b.color }} />
              <span className="num text-[11px]">{b.label}</span>
            </span>
          ))}
        </span>
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-7 rounded-[2px] border border-dashed border-border-strong" />
        {bi("Blank: no articles", "فارغ: لا مقالات")}
      </span>
    </div>
  );
}
