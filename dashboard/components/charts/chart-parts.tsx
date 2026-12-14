import { cn } from "@/lib/utils";
import type { SeriesStyle } from "./series";

/** Line key: a short stroke in the series color (dashed for the benchmark). Text stays in text ink. */
export function LineKey({ series, className }: { series: Pick<SeriesStyle, "color" | "dash">; className?: string }) {
  return (
    <svg width="18" height="8" viewBox="0 0 18 8" aria-hidden className={cn("shrink-0", className)}>
      <line x1="1" y1="4" x2="17" y2="4" stroke={series.color} strokeWidth="2" strokeLinecap="round" strokeDasharray={series.dash} />
    </svg>
  );
}

export function SwatchKey({ color, className }: { color: string; className?: string }) {
  return <span aria-hidden className={cn("inline-block size-2.5 shrink-0 rounded-[3px]", className)} style={{ background: color }} />;
}

/** Legend row, always present for ≥ 2 series (dataviz rule). */
export function Legend({ items, className }: { items: { key: string; label: React.ReactNode; marker: React.ReactNode }[]; className?: string }) {
  return (
    <ul className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted-foreground", className)} aria-label="Legend">
      {items.map((it) => (
        <li key={it.key} className="flex items-center gap-1.5">
          {it.marker}
          <span>{it.label}</span>
        </li>
      ))}
    </ul>
  );
}

/** Tooltip surface shared by every chart. */
export function TooltipCard({ title, children, className }: { title?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("min-w-[180px] rounded-md border border-border bg-popover px-3 py-2 text-[12px] leading-5 text-popover-foreground shadow-[var(--shadow-pop)]", className)}>
      {title && <div className="mb-1 font-medium text-foreground">{title}</div>}
      {children}
    </div>
  );
}

export function TooltipRow({ marker, label, value, strong }: { marker?: React.ReactNode; label: React.ReactNode; value: React.ReactNode; strong?: boolean }) {
  return (
    <div className={cn("flex items-center gap-2", strong && "mt-1 border-t border-border pt-1 font-medium text-foreground")}>
      {marker}
      <span className="text-muted-foreground">{label}</span>
      <span className="num ml-auto pl-3 text-foreground">{value}</span>
    </div>
  );
}
