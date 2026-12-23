"use client";

import { useRef, useState } from "react";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import type { OverviewResult } from "@/lib/data/schemas";
import { DASH, date, int, monthShort, num } from "@/lib/format";

type Heat = OverviewResult["heat"];

/** Diverging coral ↔ neutral ↔ teal, saturating at |0.6| (design-spec §5: validated for CVD). */
export function heatColor(avg: number) {
  const t = Math.min(Math.abs(avg) / 0.6, 1);
  const pole = avg >= 0 ? "var(--div-pos)" : "var(--div-neg)";
  return `color-mix(in oklab, ${pole} ${Math.round(12 + t * 88)}%, var(--div-mid))`;
}

/**
 * Sector × week heat strip. Empty cells are hatched "—" (no PASS news), never the neutral colour:
 * no news ≠ neutral. One shared tooltip follows the hovered cell; the table view has every value.
 */
export function HeatStrip({ heat }: { heat: Heat }) {
  const [hover, setHover] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  const cell = hover ? heat.rows[hover.r].cells[hover.c] : null;
  const weekStart = (i: number) => {
    const end = new Date(`${heat.weeks[i]}T00:00:00Z`).getTime();
    return new Date(end - 6 * 86_400_000).toISOString().slice(0, 10);
  };

  return (
    <div ref={frame} className="relative" onMouseLeave={() => setHover(null)}>
      <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Sentiment heat strip, scrollable">
        <div className="min-w-[640px]" role="img" aria-label="Average PASS sentiment per sector and week; hatched cells have no PASS news. Use the table view for values.">
          {heat.rows.map((row, r) => (
            <div key={row.sector} className="grid grid-cols-[150px_1fr] items-center gap-3">
              <span className="truncate py-[1px] text-dense text-text-2">{row.sector}</span>
              <div className="grid gap-[2px] py-[1px]" style={{ gridTemplateColumns: `repeat(${heat.weeks.length}, minmax(0, 1fr))` }}>
                {row.cells.map((c, i) => (
                  <span
                    key={i}
                    onMouseEnter={(e) => {
                      const box = frame.current?.getBoundingClientRect();
                      const me = e.currentTarget.getBoundingClientRect();
                      setHover({ r, c: i, x: me.left - (box?.left ?? 0) + me.width / 2, y: me.top - (box?.top ?? 0) });
                    }}
                    className={c.avg == null ? "hatch h-6 rounded-[3px] bg-surface-2" : "h-6 rounded-[3px]"}
                    style={c.avg == null ? undefined : { background: heatColor(c.avg) }}
                  />
                ))}
              </div>
            </div>
          ))}
          {/* week axis: label month starts */}
          <div className="mt-1 grid grid-cols-[150px_1fr] gap-3">
            <span />
            <div className="grid gap-[2px]" style={{ gridTemplateColumns: `repeat(${heat.weeks.length}, minmax(0, 1fr))` }}>
              {heat.weeks.map((w, i) => {
                // Label month starts, but not in the last 2 columns (the label would be clipped).
                const newMonth = (i === 0 || w.slice(0, 7) !== heat.weeks[i - 1].slice(0, 7)) && i < heat.weeks.length - 2;
                return (
                  <span key={w} className="text-[11px] whitespace-nowrap text-subtle">
                    {newMonth ? monthShort(w) : ""}
                  </span>
                );
              })}
            </div>
          </div>
        </div>
      </div>
      {hover && cell && (
        <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full pb-2" style={{ left: hover.x, top: hover.y }}>
          <TooltipCard title={`${heat.rows[hover.r].sector}, ${date(weekStart(hover.c))} – ${date(heat.weeks[hover.c])}`}>
            {cell.avg == null ? (
              <div className="text-muted-foreground">No PASS news this week (not neutral)</div>
            ) : (
              <>
                <TooltipRow label="Average sentiment" value={num(cell.avg, 2, true)} />
                <TooltipRow label="PASS records" value={int(cell.count)} />
              </>
            )}
          </TooltipCard>
        </div>
      )}
    </div>
  );
}

export function HeatLegend() {
  const stops = [-0.6, -0.3, 0, 0.3, 0.6];
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[12px] text-muted-foreground">
      <span className="flex items-center gap-2">
        Negative
        <span className="flex gap-[2px]" aria-hidden>
          {stops.map((s) => (
            <span key={s} className="h-3 w-5 rounded-[2px]" style={{ background: heatColor(s) }} />
          ))}
        </span>
        Positive
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="hatch h-3 w-5 rounded-[2px] bg-surface-2" />
        No PASS news ({DASH})
      </span>
    </div>
  );
}
