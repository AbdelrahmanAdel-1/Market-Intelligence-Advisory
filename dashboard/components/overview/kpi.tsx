import { ProvenanceTag } from "@/components/data/provenance";
import type { Interval, Provenance } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";

/**
 * Stat tile (dataviz "Figures"): label, value (proportional figures, not tabular), an optional
 * delta/subline and a small trend. Provenance is per tile, because the KPI row mixes real and
 * illustrative numbers.
 */
export function KpiTile({
  label,
  value,
  sub,
  trend,
  provenance,
  className,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  trend?: React.ReactNode;
  provenance: Provenance;
  className?: string;
}) {
  return (
    <section aria-label={label} className={cn("flex min-w-0 flex-col gap-3 rounded-lg border border-border bg-surface-1 p-4", className)}>
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-caption font-medium text-muted-foreground">{label}</h2>
        <ProvenanceTag provenance={provenance} compact />
      </div>
      <div className="text-[30px] leading-9 font-semibold tracking-[-0.02em] text-foreground">{value}</div>
      {sub && <div className="text-caption text-muted-foreground">{sub}</div>}
      {trend && <div className="mt-auto">{trend}</div>}
    </section>
  );
}

/** Single-series sparkline (no axes; the tile's value is the readout). */
export function Sparkline({ values, color = "var(--series-news)", height = 36, label, baseline }: { values: number[]; color?: string; height?: number; label: string; baseline?: number }) {
  if (values.length < 2) return <div style={{ height }} aria-hidden />;
  const W = 240;
  const min = Math.min(...values, baseline ?? Infinity);
  const max = Math.max(...values, baseline ?? -Infinity);
  const y = (v: number) => height - 3 - ((v - min) / (max - min || 1)) * (height - 6);
  const x = (i: number) => (i / (values.length - 1)) * (W - 6) + 3;
  const d = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" className="block w-full" style={{ height }} role="img" aria-label={label}>
      {baseline != null && <line x1={0} x2={W} y1={y(baseline)} y2={y(baseline)} stroke="var(--grid)" strokeWidth={1} vectorEffect="non-scaling-stroke" />}
      <path d={d} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      <circle cx={x(values.length - 1)} cy={y(values.at(-1)!)} r={3.5} fill={color} stroke="var(--surface-1)" strokeWidth={2} />
    </svg>
  );
}

/** Monthly column spark (counts); the latest month is in the accent, the rest de-emphasised. */
export function SparkColumns({ values, label, height = 36 }: { values: number[]; label: string; height?: number }) {
  const max = Math.max(...values, 1);
  return (
    <div className="flex items-end gap-[2px]" style={{ height }} role="img" aria-label={label}>
      {values.map((v, i) => (
        <span
          key={i}
          className="flex-1 rounded-t-[2px]"
          style={{ height: `${Math.max((v / max) * 100, 3)}%`, background: i === values.length - 1 ? "var(--series-news)" : "var(--seq-2)" }}
        />
      ))}
    </div>
  );
}

/** Tiny interval on a zero line, for the news-edge tile. */
export function MiniCI({ interval, label }: { interval: Interval; label: string }) {
  const m = Math.max(Math.abs(interval.lo), Math.abs(interval.hi), Math.abs(interval.value)) * 1.15 || 0.01;
  const pos = (v: number) => `${((v + m) / (2 * m)) * 100}%`;
  return (
    <div className="relative h-9" role="img" aria-label={label}>
      <span aria-hidden className="absolute inset-x-0 top-1/2 h-px bg-[var(--grid)]" />
      <span aria-hidden className="absolute top-1/2 h-2 -translate-y-1/2 rounded-full bg-series-news/30" style={{ left: pos(interval.lo), width: `calc(${pos(interval.hi)} - ${pos(interval.lo)})` }} />
      <span aria-hidden className="absolute top-1.5 bottom-1.5 w-[1.5px] bg-foreground" style={{ left: pos(0) }} />
      <span aria-hidden className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-series-news ring-2 ring-surface-1" style={{ left: pos(interval.value) }} />
      <span aria-hidden className="absolute bottom-[-2px] -translate-x-1/2 text-[10px] leading-3 text-subtle" style={{ left: pos(0) }}>
        0
      </span>
    </div>
  );
}

/** Thin meter (share of a whole). */
export function Meter({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex h-9 items-center" role="img" aria-label={label}>
      <div className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
        <div className="h-full rounded-full bg-series-news" style={{ width: `${Math.min(Math.max(value, 0), 1) * 100}%` }} />
      </div>
    </div>
  );
}
