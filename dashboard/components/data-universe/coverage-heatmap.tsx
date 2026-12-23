"use client";

import { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import type { CoverageResult } from "@/lib/data/schemas";
import { int, month, monthShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { isArabic } from "./model";

type Mode = "all" | "verified" | "alias";
const MODES: { id: Mode; label: string }[] = [
  { id: "all", label: "All links" },
  { id: "verified", label: "Al Mal tags" },
  { id: "alias", label: "Alias-derived" },
];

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
 * Companies × months heatmap of REAL article counts. Hover shows the split between Al Mal tags
 * and alias-derived links; months after the as-of date are greyed (not known at that date).
 */
export function CoverageHeatmap({ coverage, asOf }: { coverage: CoverageResult; asOf: string }) {
  const [mode, setMode] = useState<Mode>("all");
  const [showAll, setShowAll] = useState(false);
  const [hover, setHover] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  const { months } = coverage;
  const asOfMonth = asOf.slice(0, 7);

  const rows = useMemo(() => {
    const pick = (v: CoverageResult["byCompany"][number], i: number) =>
      mode === "verified" ? v.verified[i] : mode === "alias" ? v.aliasDerived[i] : v.verified[i] + v.aliasDerived[i];
    return coverage.byCompany
      .map((c) => {
        const counts = months.map((_, i) => pick(c, i));
        return { ...c, counts, total: counts.reduce((s, x) => s + x, 0) };
      })
      .filter((c) => c.total > 0)
      .sort((a, b) => b.total - a.total || a.ticker.localeCompare(b.ticker));
  }, [coverage.byCompany, months, mode]);

  const shown = showAll ? rows : rows.slice(0, DEFAULT_ROWS);
  const cols = { gridTemplateColumns: `repeat(${months.length}, minmax(0, 1fr))` };
  const hovered = hover ? shown[hover.r] : null;
  // The as-of month is partial: articles published after the rebalance date fall in it.
  const isFuture = (m: string) => m >= asOfMonth;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <CoverageLegend />
        <div role="group" aria-label="Links counted" className="flex h-8 items-center rounded-md border border-border p-0.5">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              aria-pressed={mode === m.id}
              onClick={() => {
                setMode(m.id);
                setHover(null);
              }}
              className={cn("h-full rounded-[5px] px-2.5 text-[12px] font-medium text-muted-foreground transition-colors hover:text-foreground", mode === m.id && "bg-surface-3 text-foreground")}
            >
              {m.label}
            </button>
          ))}
        </div>
      </div>

      <div ref={frame} className="relative" onMouseLeave={() => setHover(null)}>
        <div className="relative overflow-x-auto">
          <div className="min-w-[660px]" role="group" aria-label={`Articles per company and month (${MODES.find((m) => m.id === mode)!.label.toLowerCase()}); blank cells have no articles. Use the table view for values.`}>
            {shown.map((row, r) => (
              <div key={row.ticker} className="grid grid-cols-[164px_1fr_44px] items-center gap-3 hover:bg-surface-2/60">
                <span className="flex min-w-0 items-baseline gap-2 py-[1px]">
                  <Link href={`/companies/${row.ticker}`} className="num text-dense font-semibold text-foreground hover:text-link hover:underline">
                    {row.ticker}
                  </Link>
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
                      className={cn("h-4 rounded-[2px]", isFuture(months[i]) && "opacity-35", hover?.r === r && hover.c === i && "outline-2 outline-offset-1 outline-foreground")}
                      style={n > 0 ? { background: binColor(n) } : undefined}
                    />
                  ))}
                </div>
                <span className="num text-right text-dense text-text-2">{int(row.total)}</span>
              </div>
            ))}
            {/* month axis: the first month and every January */}
            <div className="mt-1.5 grid grid-cols-[164px_1fr_44px] gap-3">
              <span className="text-[11px] text-subtle">Company</span>
              <div className="grid gap-[2px]" style={cols}>
                {months.map((m, i) => (
                  <span key={m} className="relative text-[11px] whitespace-nowrap text-subtle">
                    {(i === 0 || m.endsWith("-01")) && monthShort(m)}
                    {m === asOfMonth && <span className="absolute top-3.5 left-0 font-medium text-link">As of</span>}
                  </span>
                ))}
              </div>
              <span className="text-right text-[11px] text-subtle">Total</span>
            </div>
          </div>
        </div>
        {hover && hovered && (
          <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full pb-2" style={{ left: hover.x, top: hover.y }}>
            <TooltipCard title={`${hovered.ticker}, ${month(months[hover.c])}`}>
              {mode !== "alias" && <TooltipRow label="Al Mal tags" value={int(hovered.verified[hover.c])} />}
              {mode !== "verified" && <TooltipRow label="Alias-derived (unverified)" value={int(hovered.aliasDerived[hover.c])} />}
              {mode === "all" && <TooltipRow label="Total" value={int(hovered.counts[hover.c])} strong />}
              {isFuture(months[hover.c]) && <div className="mt-1 text-muted-foreground">On or after the as-of date</div>}
            </TooltipCard>
          </div>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-[12px] text-muted-foreground">
        <span className="num">
          Showing {shown.length} of {rows.length} companies with at least one article, sorted by total.
        </span>
        {rows.length > DEFAULT_ROWS && (
          <button type="button" onClick={() => setShowAll((s) => !s)} className="h-8 rounded-md border border-border px-3 font-medium text-text-2 transition-colors hover:border-border-strong hover:text-foreground" aria-expanded={showAll}>
            {showAll ? `Show top ${DEFAULT_ROWS}` : `Show all ${rows.length}`}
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
        Articles per month
        <span className="flex gap-[2px]">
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
        Blank: no articles
      </span>
    </div>
  );
}
