"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { stepOf, type HeatGrid } from "@/lib/heatmap";
import { date as fmtDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const SEQ = ["var(--seq-1)", "var(--seq-2)", "var(--seq-3)", "var(--seq-4)", "var(--seq-5)"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export type CellLink = { href: string; label: string } | null;
export type HeatUnit = "pct" | "rank" | "places";

export function formatHeat(unit: HeatUnit, v: number): string {
  if (unit === "pct") return `${(v * 100).toFixed(1)}%`;
  if (unit === "rank") return v.toFixed(1);
  return `${v.toFixed(1)} places`;
}

/**
 * Companies (rows) by EGX week (columns), one sequential colour scale (light = low, dark = high), never
 * green/red. Every cell has its value in a tooltip and an accessible name; empty cells are hatched, not
 * coloured as zero. The grid takes one Tab stop: arrow keys move between cells, Enter opens the cell.
 */
export function Heatmap({
  grid,
  edges,
  unit,
  invert = false,
  valueLabel,
  links,
  compact = false,
  caption,
}: {
  grid: HeatGrid;
  edges: number[];
  unit: HeatUnit;
  /** true when a smaller value should be darker (rank 1 = expected most volatile) */
  invert?: boolean;
  valueLabel: string;
  /** [ticker][week] where a cell leads, or null */
  links?: CellLink[][];
  compact?: boolean;
  caption: string;
}) {
  const format = (v: number) => formatHeat(unit, v);
  const [focus, setFocus] = useState<[number, number]>([0, Math.max(0, grid.weeks.length - 1)]);
  const [hover, setHover] = useState<[number, number] | null>(null);
  const refs = useRef<Map<string, HTMLElement>>(new Map());
  const rows = grid.tickers.length;
  const cols = grid.weeks.length;
  const cell = compact ? 11 : 16;
  const gap = compact ? 1 : 2;

  const colour = (v: number | null) => {
    if (v == null) return null;
    const s = stepOf(v, edges);
    return SEQ[invert ? SEQ.length - 1 - s : s];
  };

  const move = (r: number, c: number) => {
    const nr = Math.min(rows - 1, Math.max(0, r));
    const nc = Math.min(cols - 1, Math.max(0, c));
    setFocus([nr, nc]);
    refs.current.get(`${nr}-${nc}`)?.focus();
  };

  const onKey = (e: React.KeyboardEvent, r: number, c: number) => {
    const map: Record<string, [number, number]> = {
      ArrowUp: [r - 1, c], ArrowDown: [r + 1, c], ArrowLeft: [r, c - 1], ArrowRight: [r, c + 1],
      Home: [r, 0], End: [r, cols - 1], PageUp: [0, c], PageDown: [rows - 1, c],
    };
    const to = map[e.key];
    if (to) {
      e.preventDefault();
      move(to[0], to[1]);
    }
  };

  const shown = hover ?? null;
  const monthStarts = grid.weeks.map((w, i) => (i === 0 || w.start.slice(5, 7) !== grid.weeks[i - 1].start.slice(5, 7) ? i : -1));

  return (
    <div className="grid gap-2">
      <div className="overflow-x-auto pb-1">
        <div role="grid" aria-label={caption} aria-rowcount={rows} aria-colcount={cols} className="inline-grid" style={{ gridTemplateColumns: `${compact ? 44 : 52}px repeat(${cols}, ${cell}px)`, gap }}>
          <div role="row" className="contents">
            <span role="columnheader" className="sr-only">Company</span>
            {grid.weeks.map((w, c) => (
              <span key={w.start} role="columnheader" aria-label={`Week of ${fmtDate(w.start)}`} className="relative h-4 text-[10px] leading-4 text-muted-foreground">
                {monthStarts[c] >= 0 && <span aria-hidden className="absolute left-0 whitespace-nowrap">{MONTHS[Number(w.start.slice(5, 7)) - 1]}</span>}
              </span>
            ))}
          </div>
          {grid.tickers.map((t, r) => (
            <div role="row" key={t} className="contents">
              <span role="rowheader" className={cn("num truncate pr-1 font-medium text-text-2", compact ? "text-[10px] leading-[11px]" : "text-[11.5px] leading-4")}>{t}</span>
              {grid.weeks.map((w, c) => {
                const v = grid.values[r][c];
                const fill = colour(v);
                const target = links?.[r]?.[c] ?? null;
                const name = `${t}, week of ${fmtDate(w.start)}: ${v == null ? "no value" : `${valueLabel} ${format(v)}`}${target ? `. ${target.label}` : ""}`;
                const tab = focus[0] === r && focus[1] === c ? 0 : -1;
                const common = {
                  ref: (el: HTMLElement | null) => {
                    if (el) refs.current.set(`${r}-${c}`, el);
                    else refs.current.delete(`${r}-${c}`);
                  },
                  tabIndex: tab,
                  "aria-label": name,
                  onKeyDown: (e: React.KeyboardEvent) => onKey(e, r, c),
                  onFocus: () => {
                    setFocus([r, c]);
                    setHover([r, c]);
                  },
                  onMouseEnter: () => setHover([r, c]),
                  onMouseLeave: () => setHover(null),
                  className: cn(
                    "block rounded-[2px] shadow-[inset_0_0_0_1px_color-mix(in_oklab,var(--foreground)_7%,transparent)] outline-offset-1 transition-transform duration-100 motion-safe:hover:scale-125 focus-visible:outline-2 focus-visible:outline-foreground",
                    v == null && "hatch bg-surface-2",
                  ),
                  style: { width: cell, height: cell, backgroundColor: fill ?? undefined },
                };
                return (
                  <span role="gridcell" key={w.start} aria-selected={undefined}>
                    {target ? <Link href={target.href} {...common} /> : <span {...common} />}
                  </span>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="flex min-h-5 flex-wrap items-center justify-between gap-x-4 gap-y-1 text-caption text-muted-foreground">
        <p aria-live="polite" className="num min-w-0">
          {shown ? (
            <>
              <span className="font-semibold text-foreground">{grid.tickers[shown[0]]}</span>, week of {fmtDate(grid.weeks[shown[1]].start)}:{" "}
              {grid.values[shown[0]][shown[1]] == null ? "no value" : <span className="font-semibold text-foreground">{format(grid.values[shown[0]][shown[1]]!)}</span>}
            </>
          ) : (
            <>Point at or tab to a cell to read its value.</>
          )}
        </p>
        <Legend edges={edges} unit={unit} invert={invert} />
      </div>
    </div>
  );
}

export function Legend({ edges, unit, invert }: { edges: number[]; unit: HeatUnit; invert?: boolean }) {
  if (edges.length < 2) return null;
  const format = (v: number) => formatHeat(unit, v);
  const colours = invert ? [...SEQ].reverse() : SEQ;
  const bands = SEQ.map((_, i) => `${format(edges[i])} to ${format(edges[i + 1])}`);
  return (
    <span className="flex flex-wrap items-center gap-1.5" aria-label={`Colour scale in five bands of about equal size: ${bands.join("; ")}. Lighter is ${invert ? "higher" : "lower"}.`}>
      <span className="num">{format(edges[0])}</span>
      <span className="flex" aria-hidden>
        {colours.map((c, i) => <span key={c} title={bands[i]} className="h-2.5 w-5 first:rounded-l-sm last:rounded-r-sm" style={{ backgroundColor: c }} />)}
      </span>
      <span className="num">{format(edges[edges.length - 1])}</span>
      <span className="ms-2 inline-flex items-center gap-1"><span className="hatch inline-block size-2.5 rounded-[2px] bg-surface-2" aria-hidden />no value</span>
    </span>
  );
}
