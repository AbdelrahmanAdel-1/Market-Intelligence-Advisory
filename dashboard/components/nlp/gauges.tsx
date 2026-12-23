import { Check, CircleAlert, X } from "lucide-react";
import type { Interval, NlpQualityResult } from "@/lib/data/schemas";
import { num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";

export type QualityMetric = NlpQualityResult["evidence"];
export type Status = "meets" | "borderline" | "below";

/** Judge the whole 95% CI against the threshold, not only the point estimate. */
export function statusOf(i: Interval, threshold: number, comparator: ">=" | "<="): Status {
  const ok = (v: number) => (comparator === ">=" ? v >= threshold : v <= threshold);
  if (ok(i.lo) && ok(i.hi)) return "meets";
  if (!ok(i.lo) && !ok(i.hi)) return "below";
  return "borderline";
}

const STATUS = {
  meets: { label: "Meets", icon: Check, cls: "border-pos/40 bg-pos-bg text-pos", title: "The whole 95% CI satisfies the pass condition" },
  borderline: { label: "Borderline", icon: CircleAlert, cls: "border-warn/40 bg-warn-bg text-warn", title: "The 95% CI straddles the threshold: not yet shown either way" },
  below: { label: "Below", icon: X, cls: "border-neg/40 bg-neg-bg text-neg", title: "The whole 95% CI misses the pass condition" },
} as const;

export function StatusChip({ status }: { status: Status }) {
  const s = STATUS[status];
  const Icon = s.icon;
  return (
    <span title={s.title} className={cn("inline-flex h-6 shrink-0 items-center gap-1 rounded-sm border px-1.5 text-[12px] font-semibold", s.cls)}>
      <Icon className="size-3.5" aria-hidden strokeWidth={2.5} />
      {s.label}
    </span>
  );
}

export const fmtMetric = (v: number, format: string) => (format === "percent" ? pct(v, 1) : num(v, format === "kappa" ? 2 : 3));

/** Domain that shows the CI and the threshold with some room, clipped to [0, 1]. */
function domainFor(i: Interval, threshold: number, format: string): [number, number] {
  if (format === "percent" && Math.max(i.hi, threshold) < 0.2) return [0, Math.max(i.hi, threshold) * 1.6];
  const lo = Math.max(0, Math.min(i.lo, threshold) - 0.1);
  const hi = Math.min(1, Math.max(i.hi, threshold) + 0.1);
  return [lo, hi];
}

/**
 * Gauge row (design-spec §3.7): value, CI whisker, the pass-condition marker and a status chip.
 * The pass side of the track is tinted, so the reader sees which way "good" is.
 */
export function GaugeRow({ label, value, threshold, comparator, format, condition }: { label: string; value: Interval; threshold: number; comparator: ">=" | "<="; format: string; condition: string }) {
  const [a, b] = domainFor(value, threshold, format);
  const pos = (v: number) => `${((Math.min(Math.max(v, a), b) - a) / (b - a)) * 100}%`;
  const status = statusOf(value, threshold, comparator);
  const fmt = (v: number) => fmtMetric(v, format);
  return (
    <div className="grid grid-cols-1 items-center gap-x-4 gap-y-1.5 border-b border-border/60 py-3 last:border-0 sm:grid-cols-[minmax(0,180px)_minmax(0,1fr)_auto]">
      <div className="min-w-0">
        <div className="text-dense font-medium text-text-2">{label}</div>
        <div className="text-caption text-muted-foreground">{condition}</div>
      </div>
      <div className="min-w-0">
        {/* threshold label sits above its marker; the value and CI are read on the right */}
        <div className="num relative h-4 text-[11px]">
          <span className="absolute -translate-x-1/2 font-medium whitespace-nowrap text-accent-ink" style={{ left: pos(threshold) }}>
            {comparator === ">=" ? "≥" : "≤"} {fmt(threshold)}
          </span>
        </div>
        <div
          className="relative h-7"
          role="img"
          aria-label={`${label}: ${fmt(value.value)}, 95% CI ${fmt(value.lo)} to ${fmt(value.hi)}; pass condition ${comparator === ">=" ? "at least" : "at most"} ${fmt(threshold)}; ${STATUS[status].label}`}
        >
          {/* track with the pass side tinted */}
          <span aria-hidden className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-surface-3" />
          <span
            aria-hidden
            className="absolute top-1/2 h-1.5 -translate-y-1/2 bg-pos/20"
            style={comparator === ">=" ? { left: pos(threshold), right: 0, borderRadius: "0 9999px 9999px 0" } : { left: 0, width: pos(threshold), borderRadius: "9999px 0 0 9999px" }}
          />
          {/* CI whisker + point */}
          <span aria-hidden className="absolute top-1/2 h-[2px] -translate-y-1/2 bg-foreground/70" style={{ left: pos(value.lo), width: `calc(${pos(value.hi)} - ${pos(value.lo)})` }} />
          <span aria-hidden className="absolute top-1/2 h-2.5 w-[2px] -translate-y-1/2 bg-foreground/70" style={{ left: pos(value.lo) }} />
          <span aria-hidden className="absolute top-1/2 h-2.5 w-[2px] -translate-y-1/2 bg-foreground/70" style={{ left: pos(value.hi) }} />
          <span aria-hidden className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-foreground ring-2 ring-surface-1" style={{ left: pos(value.value) }} />
          {/* threshold marker */}
          <span aria-hidden className="absolute top-0 bottom-0 w-0 border-l-2 border-dashed border-primary" style={{ left: pos(threshold) }} />
        </div>
      </div>
      <div className="flex items-center gap-3 sm:justify-end">
        <div className="text-right">
          <div className="num text-[15px] font-semibold text-foreground">{fmt(value.value)}</div>
          <div className="num text-[11px] text-muted-foreground">
            {fmt(value.lo)} – {fmt(value.hi)}
          </div>
        </div>
        <StatusChip status={status} />
      </div>
    </div>
  );
}

/** G1–G8 pass rates: horizontal bars from a zero baseline, gate names in plain words. */
export function GateBars({ gates }: { gates: NlpQualityResult["gates"] }) {
  const worst = Math.min(...gates.map((g) => g.passRate));
  return (
    <ul className="flex flex-col gap-2">
      {gates.map((g) => (
        <li key={g.id} className="grid grid-cols-[minmax(0,150px)_1fr_52px] items-center gap-3" title={g.description}>
          <span className="truncate text-dense text-text-2">
            <span className="num mr-1.5 text-muted-foreground">{g.id}</span>
            {g.label}
          </span>
          <span className="relative h-4 rounded-r-[4px]" aria-hidden>
            <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: `${g.passRate * 100}%`, background: g.passRate === worst ? "var(--warn)" : "var(--seq-4)" }} />
          </span>
          <span className="num text-right text-caption text-foreground">{pct(g.passRate, 1)}</span>
        </li>
      ))}
    </ul>
  );
}

const ROUTE_STYLE = {
  PASS: { color: "var(--div-pos)", icon: Check, label: "PASS" },
  REVIEW: { color: "var(--warn)", icon: CircleAlert, label: "REVIEW" },
  REJECT: { color: "var(--neg)", icon: X, label: "REJECT" },
} as const;
export const ROUTE_COLORS = { PASS: ROUTE_STYLE.PASS.color, REVIEW: ROUTE_STYLE.REVIEW.color, REJECT: ROUTE_STYLE.REJECT.color };

export function RouteLegend() {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-muted-foreground" aria-label="Legend">
      {(Object.keys(ROUTE_STYLE) as (keyof typeof ROUTE_STYLE)[]).map((k) => {
        const s = ROUTE_STYLE[k];
        const Icon = s.icon;
        return (
          <li key={k} className="flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2.5 rounded-[3px]" style={{ background: s.color }} />
            <Icon className="size-3" aria-hidden />
            {s.label}
            {k !== "PASS" && <span className="text-subtle">(excluded)</span>}
          </li>
        );
      })}
    </ul>
  );
}

/** Tall segmented 100% bar for the overall route split (labels inside only when they fit). */
export function RouteSplit({ total }: { total: NlpQualityResult["routes"]["total"] }) {
  const n = total.PASS + total.REVIEW + total.REJECT || 1;
  return (
    <div className="flex h-7 gap-[2px]" role="img" aria-label={`PASS ${pct(total.PASS / n, 0)}, REVIEW ${pct(total.REVIEW / n, 0)}, REJECT ${pct(total.REJECT / n, 0)} of ${n} records`}>
      {(["PASS", "REVIEW", "REJECT"] as const).map((k) => {
        const share = total[k] / n;
        return (
          <span key={k} className={cn("flex items-center rounded-[4px] pl-2 text-[12px] font-semibold", k === "PASS" ? "text-[#0e0e14]" : "text-on-series")} style={{ width: `${share * 100}%`, background: ROUTE_STYLE[k].color }}>
            {share >= 0.08 && <span className="num">{pct(share, 0)}</span>}
          </span>
        );
      })}
    </div>
  );
}
