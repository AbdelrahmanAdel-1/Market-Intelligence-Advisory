"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useTransition, type MouseEvent } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDown, ArrowUp } from "lucide-react";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, niceTicks } from "@/components/charts/series";
import type { RankingDailyMetric } from "@/lib/data/schemas";
import { date } from "@/lib/format";
import { fmt } from "./format";

/** "2022-01-04" → "4 Jan" (axis label; the year is in the panel title). */
const dayLabel = (iso: string) => date(iso).split(" ").slice(0, 2).join(" ");

/**
 * Clicking or tapping anywhere in a chart opens the nearest day's ranked list below (same URL
 * param the date picker uses). The day comes from the click's x position against the marks
 * (`data-day`), not from Recharts' hover state: a tap, or a click without a hover first, has no
 * active tooltip.
 */
function useDayPicker() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const onClick = (e: MouseEvent<HTMLDivElement>) => {
    let day: string | undefined;
    let nearest = Infinity;
    e.currentTarget.querySelectorAll<SVGElement>("[data-day]").forEach((mark) => {
      const box = mark.getBoundingClientRect();
      const distance = Math.abs(box.left + box.width / 2 - e.clientX);
      if (distance < nearest) {
        nearest = distance;
        day = mark.dataset.day;
      }
    });
    if (!day) return;
    const next = new URLSearchParams(params);
    next.set("date", day);
    start(() => router.replace(`${pathname}?${next.toString()}#ranked-list`, { scroll: false }));
  };
  return { onClick, pending };
}

/** Daily NDCG@3 (primary metric), one series on a fixed 0–1 axis. */
export function NdcgDailyChart({ daily, selected }: { daily: RankingDailyMetric[]; selected: string }) {
  const { onClick, pending } = useDayPicker();
  return (
    <div className={pending ? "opacity-70 transition-opacity" : undefined}>
      <div className="h-[240px] cursor-pointer" role="img" aria-label="Daily NDCG at 3 for the selected round, from 0 to 1. Use the table view for values and to open a date." onClick={onClick}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={daily} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="date" tickFormatter={dayLabel} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} interval="preserveStartEnd" minTickGap={20} />
            <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v: number) => v.toFixed(2)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={44} />
            {daily.some((d) => d.date === selected) && <ReferenceLine x={selected} stroke="var(--border-strong)" strokeDasharray="3 3" />}
            <Tooltip
              cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const p = (payload?.[0] as { payload?: RankingDailyMetric } | undefined)?.payload;
                if (!active || !p) return null;
                return (
                  <TooltipCard title={date(p.date)}>
                    <TooltipRow label="NDCG@3" value={fmt.ndcg(p.ndcgAt3)} strong />
                    <TooltipRow label="NDCG@5" value={fmt.ndcg(p.ndcgAt5)} />
                    <TooltipRow label="NDCG@10" value={fmt.ndcg(p.ndcgAt10)} />
                    <TooltipRow label="RankIC" value={fmt.corr(p.rankIc)} />
                    <div className="mt-1 text-[11px] text-subtle">{p.date === selected ? "Ranked list shown below" : "Click to see this day's ranked list"}</div>
                  </TooltipCard>
                );
              }}
            />
            <Line
              dataKey="ndcgAt3"
              name="NDCG@3"
              stroke="var(--series-price)"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              isAnimationActive={false}
              dot={(p: { cx?: number; cy?: number; index?: number; payload?: RankingDailyMetric }) =>
                p.cx == null || p.cy == null || !p.payload ? (
                  <g key={`dot-${p.index}`} />
                ) : (
                  <circle key={`dot-${p.index}`} data-day={p.payload.date} cx={p.cx} cy={p.cy} r={4} fill="var(--series-price)" stroke="var(--surface-1)" strokeWidth={2} />
                )
              }
              activeDot={{ r: 6, stroke: "var(--surface-1)", strokeWidth: 2 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

type SpreadPoint = RankingDailyMetric & { value: number };

/** Bar with a 4px rounded data-end and a square baseline, for either sign. */
function DivergingBar(props: { x?: number; y?: number; width?: number; height?: number; payload?: SpreadPoint }) {
  const { x = 0, y = 0, width = 0, height = 0, payload } = props;
  if (!payload || width <= 0) return null;
  const h = Math.abs(height);
  const top = height < 0 ? y + height : y;
  const up = payload.value >= 0;
  const r = Math.min(4, h, width / 2);
  const d = up
    ? `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + width - r} Q${x + width},${top} ${x + width},${top + r} V${top + h} Z`
    : `M${x},${top} V${top + h - r} Q${x},${top + h} ${x + r},${top + h} H${x + width - r} Q${x + width},${top + h} ${x + width},${top + h - r} V${top} Z`;
  return <path d={d} data-day={payload.date} fill={up ? "var(--pos)" : "var(--neg)"} />;
}

/** Daily top-3 minus bottom-3 realized risk-adjusted return. Above zero = the top 3 did better. */
export function SpreadDailyBars({ daily, selected }: { daily: RankingDailyMetric[]; selected: string }) {
  const { onClick, pending } = useDayPicker();
  const data: SpreadPoint[] = useMemo(() => daily.map((d) => ({ ...d, value: d.spreadTarget })), [daily]);
  const yTicks = useMemo(() => {
    const m = Math.max(...data.map((d) => Math.abs(d.value)), 0.01);
    return niceTicks(-m, m, 4);
  }, [data]);
  return (
    <div className={pending ? "opacity-70 transition-opacity" : undefined}>
      <div className="h-[240px] cursor-pointer" role="img" aria-label="Daily spread: realized risk-adjusted return of the top 3 minus the bottom 3. Bars above zero mean the top 3 did better. Use the table view for values and to open a date." onClick={onClick}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 12, right: 12, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="date" tickFormatter={dayLabel} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} interval="preserveStartEnd" minTickGap={20} />
            <YAxis ticks={yTicks} domain={[yTicks[0], yTicks.at(-1)!]} tickFormatter={(v: number) => fmt.riskAdj(v)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={56} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip
              cursor={{ fill: "var(--surface-2)" }}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const p = (payload?.[0] as { payload?: SpreadPoint } | undefined)?.payload;
                if (!active || !p) return null;
                const Icon = p.value >= 0 ? ArrowUp : ArrowDown;
                return (
                  <TooltipCard title={date(p.date)}>
                    <TooltipRow
                      strong
                      label={p.value >= 0 ? "Top 3 did better" : "Top 3 did worse"}
                      value={
                        <span className="inline-flex items-center gap-0.5">
                          <Icon className="size-3.5" aria-hidden />
                          {fmt.spreadTarget(p.value)}
                        </span>
                      }
                    />
                    <TooltipRow label="Tie-aware spread" value={fmt.spreadTarget(p.spreadTargetTieAware)} />
                    <TooltipRow label="Spread (return)" value={fmt.spreadReturn(p.spreadReturn)} />
                    {(p.top3BoundaryTie || p.bottom3BoundaryTie) && <div className="mt-1 text-[11px] text-warn">A score tie crosses the top/bottom-3 boundary</div>}
                    <div className="mt-1 text-[11px] text-subtle">{p.date === selected ? "Ranked list shown below" : "Click to see this day's ranked list"}</div>
                  </TooltipCard>
                );
              }}
            />
            <Bar
              dataKey="value"
              maxBarSize={28}
              isAnimationActive={false}
              shape={(p: object) => <DivergingBar {...p} />}
              background={(p: { x?: number; y?: number; width?: number; height?: number; payload?: SpreadPoint }) =>
                p.payload?.date === selected ? <rect x={(p.x ?? 0) - 3} y={p.y} width={(p.width ?? 0) + 6} height={p.height} rx={4} fill="var(--surface-3)" /> : <g />
              }
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
