"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useTransition } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDown, ArrowUp } from "lucide-react";
import { Delta } from "@/components/data/delta";
import { date, monthShort, pct, pp } from "@/lib/format";
import { TooltipCard, TooltipRow, LineKey } from "@/components/charts/chart-parts";
import { AXIS, SERIES, SERIES_ORDER, type StrategyKey, fromTime, niceTicks, toTime } from "@/components/charts/series";

export interface Band {
  from: string;
  to: string;
  label: string;
  shaded: boolean;
}

type Point = { date: string; egx30: number; quant: number; news: number };

const SYNC = "model-comparison";
const MARGIN = { top: 20, right: 92, bottom: 0, left: 0 };

/** Month-start ticks that exist in the data: monthly for short spans, quarterly otherwise. */
function quarterTicks(points: { t: number; date: string }[]) {
  const firstOfMonth: { t: number; m: number }[] = [];
  const seen = new Set<string>();
  for (const p of points) {
    const ym = p.date.slice(0, 7);
    if (!seen.has(ym)) {
      seen.add(ym);
      firstOfMonth.push({ t: p.t, m: +p.date.slice(5, 7) });
    }
  }
  if (firstOfMonth.length <= 9) return firstOfMonth.map((x) => x.t);
  const quarters = firstOfMonth.filter((x) => (x.m - 1) % 3 === 0).map((x) => x.t);
  return quarters.length > 10 ? quarters.filter((_, i) => i % 2 === 0) : quarters;
}

/** Bands + as-of rule shared by both time charts. */
function TimeOverlays({ bands, asOf, domain, showLabels }: { bands: Band[]; asOf: string; domain: [number, number]; showLabels: boolean }) {
  const asOfT = toTime(asOf);
  const inRange = asOfT >= domain[0] && asOfT <= domain[1];
  return (
    <>
      {bands.map((b) => (
        <ReferenceArea
          key={b.from}
          x1={Math.max(toTime(b.from), domain[0])}
          x2={Math.min(toTime(b.to), domain[1])}
          fill={b.shaded ? "var(--surface-2)" : "transparent"}
          fillOpacity={1}
          strokeOpacity={0}
          ifOverflow="hidden"
          label={showLabels ? { value: b.label, position: "insideTopLeft", fill: "var(--subtle)", fontSize: 11, offset: 6 } : undefined}
        />
      ))}
      {inRange && (
        <ReferenceLine
          x={asOfT}
          stroke="var(--text-2)"
          strokeWidth={1}
          label={showLabels ? { value: `As of ${date(asOf)}`, position: "top", fill: "var(--muted-foreground)", fontSize: 11 } : undefined}
        />
      )}
    </>
  );
}

function SeriesTooltip({ active, payload, label, asDrawdown }: { active?: boolean; payload?: readonly { payload: Point }[]; label?: number; asDrawdown?: boolean }) {
  if (!active || !payload?.length || label == null) return null;
  const p = payload[0].payload;
  return (
    <TooltipCard title={date(fromTime(label))}>
      {SERIES_ORDER.map((k) => (
        <TooltipRow key={k} marker={<LineKey series={SERIES[k]} />} label={SERIES[k].label} value={pct(p[k], 1, !asDrawdown)} />
      ))}
      <TooltipRow strong label="News effect (Q+NLP − Quant)" value={<Delta value={p.news - p.quant} format={(v) => pp(v)} />} />
    </TooltipCard>
  );
}

/** Direct end labels, dropped (not nudged) when they would collide (dataviz: don't stack). */
function useEndLabels(points: Point[]) {
  return useMemo(() => {
    const last = points.at(-1);
    if (!last) return new Set<StrategyKey>();
    const values = points.flatMap((p) => [p.egx30, p.quant, p.news]);
    const range = Math.max(...values) - Math.min(...values) || 1;
    const keep = new Set<StrategyKey>(["news"]);
    // Priority: news, then quant, then the benchmark.
    for (const k of ["quant", "egx30"] as StrategyKey[]) {
      const clash = [...keep].some((kk) => Math.abs(last[kk] - last[k]) / range < 0.12);
      if (!clash) keep.add(k);
    }
    return keep;
  }, [points]);
}

function EndLabel({ k, index, lastIndex, x, y, value }: { k: StrategyKey; index?: number; lastIndex: number; x?: number | string; y?: number | string; value?: number | string }) {
  if (index !== lastIndex || x == null || y == null || typeof value !== "number") return null;
  return (
    <g>
      <text x={Number(x) + 8} y={Number(y)} dy="0.32em" fontSize={12} fill="var(--foreground)" fontWeight={k === "news" ? 600 : 500} className="num">
        {pct(value, 1, true)}
      </text>
      <text x={Number(x) + 8} y={Number(y) + 14} dy="0.32em" fontSize={11} fill="var(--muted-foreground)">
        {SERIES[k].label}
      </text>
    </g>
  );
}

export function CumulativeChart({ points, bands, asOf, height = 300 }: { points: Point[]; bands: Band[]; asOf: string; height?: number }) {
  const data = useMemo(() => points.map((p) => ({ ...p, t: toTime(p.date) })), [points]);
  const ticks = useMemo(() => quarterTicks(data), [data]);
  const domain: [number, number] = [data[0]?.t ?? 0, data.at(-1)?.t ?? 1];
  const labelled = useEndLabels(points);
  const lastIndex = data.length - 1;
  const yTicks = useMemo(() => {
    const v = points.flatMap((p) => [p.egx30, p.quant, p.news]);
    return niceTicks(Math.min(0, ...v), Math.max(...v));
  }, [points]);

  return (
    <div style={{ height }} role="img" aria-label="Cumulative return of EGX30, Quant-only and Quant+NLP over the selected period. Use the table view for values.">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={MARGIN} syncId={SYNC}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <TimeOverlays bands={bands} asOf={asOf} domain={domain} showLabels />
          <XAxis dataKey="t" type="number" domain={domain} ticks={ticks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
          <YAxis ticks={yTicks} domain={[yTicks[0], yTicks.at(-1)!]} tickFormatter={(v: number) => pct(v, 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={52} />
          <ReferenceLine y={0} stroke="var(--border-strong)" />
          <Tooltip content={(props) => <SeriesTooltip {...(props as object)} />} cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }} isAnimationActive={false} />
          {(["egx30", "quant", "news"] as StrategyKey[]).map((k) => (
            <Line
              key={k}
              dataKey={k}
              name={SERIES[k].label}
              stroke={SERIES[k].color}
              strokeDasharray={SERIES[k].dash}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              dot={false}
              activeDot={{ r: 4, stroke: "var(--surface-1)", strokeWidth: 2 }}
              isAnimationActive={false}
              label={labelled.has(k) ? (p: object) => <EndLabel k={k} lastIndex={lastIndex} {...p} /> : undefined}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DrawdownChart({ points, bands, asOf }: { points: Point[]; bands: Band[]; asOf: string }) {
  const data = useMemo(() => points.map((p) => ({ ...p, t: toTime(p.date) })), [points]);
  const ticks = useMemo(() => quarterTicks(data), [data]);
  const domain: [number, number] = [data[0]?.t ?? 0, data.at(-1)?.t ?? 1];
  const yTicks = useMemo(() => niceTicks(Math.min(...points.flatMap((p) => [p.egx30, p.quant, p.news])), 0, 4), [points]);
  return (
    <div className="h-[200px]" role="img" aria-label="Drawdown from the running peak for each strategy. Use the table view for values.">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ ...MARGIN, top: 8 }} syncId={SYNC}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <TimeOverlays bands={bands} asOf={asOf} domain={domain} showLabels={false} />
          <XAxis dataKey="t" type="number" domain={domain} ticks={ticks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
          <YAxis tickFormatter={(v: number) => pct(v, 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={52} ticks={yTicks} domain={[yTicks[0], 0]} />
          <Tooltip content={(props) => <SeriesTooltip {...(props as object)} asDrawdown />} cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }} isAnimationActive={false} />
          {(["egx30", "quant", "news"] as StrategyKey[]).map((k) => (
            <Area
              key={k}
              dataKey={k}
              name={SERIES[k].label}
              type="linear"
              stroke={SERIES[k].color}
              strokeDasharray={SERIES[k].dash}
              strokeWidth={k === "egx30" ? 1.5 : 2}
              fill={SERIES[k].color}
              fillOpacity={k === "egx30" ? 0 : 0.1}
              dot={false}
              activeDot={{ r: 4, stroke: "var(--surface-1)", strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

type ExcessPoint = { date: string; fold: number; excess: number; news: number; quant: number };

/** Bar with a 4px rounded data-end and a square baseline, for either sign. */
function DivergingBar(props: { x?: number; y?: number; width?: number; height?: number; payload?: ExcessPoint }) {
  const { x = 0, y = 0, width = 0, height = 0, payload } = props;
  if (!payload || width <= 0) return null;
  const h = Math.abs(height);
  const top = height < 0 ? y + height : y;
  const up = payload.excess >= 0;
  const r = Math.min(4, h, width / 2);
  const d = up
    ? `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + width - r} Q${x + width},${top} ${x + width},${top + r} V${top + h} Z`
    : `M${x},${top} V${top + h - r} Q${x},${top + h} ${x + r},${top + h} H${x + width - r} Q${x + width},${top + h} ${x + width},${top + h - r} V${top} Z`;
  return <path d={d} fill={up ? "var(--pos)" : "var(--neg)"} />;
}

export function ExcessBars({ rows, asOf }: { rows: ExcessPoint[]; asOf: string }) {
  const yTicks = useMemo(() => {
    const m = Math.max(...rows.map((r) => Math.abs(r.excess)), 0.005);
    return niceTicks(-m, m, 4);
  }, [rows]);
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();

  const select = (d: string) => {
    const next = new URLSearchParams(params);
    next.set("asof", d);
    start(() => router.replace(`${pathname}?${next.toString()}#rank-movers`, { scroll: false }));
  };

  return (
    <div className={pending ? "opacity-70 transition-opacity" : undefined}>
      <div className="h-[280px]" role="img" aria-label="Per-rebalance excess return of Quant+NLP over Quant-only. Positive bars mean news helped. Use the table view for values and to select a rebalance.">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="date" tickFormatter={(d: string) => monthShort(d)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} interval="preserveStartEnd" minTickGap={16} />
            <YAxis ticks={yTicks} domain={[yTicks[0], yTicks.at(-1)!]} tickFormatter={(v: number) => pp(v, 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={60} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip
              cursor={{ fill: "var(--surface-2)" }}
              isAnimationActive={false}
              content={({ active, payload }) => {
                const p = (payload?.[0] as { payload?: ExcessPoint } | undefined)?.payload;
                if (!active || !p) return null;
                const Icon = p.excess >= 0 ? ArrowUp : ArrowDown;
                return (
                  <TooltipCard title={`Rebalance ${date(p.date)}${p.fold ? `, fold ${p.fold}` : ""}`}>
                    <TooltipRow marker={<LineKey series={SERIES.news} />} label="Quant+NLP" value={pct(p.news, 1, true)} />
                    <TooltipRow marker={<LineKey series={SERIES.quant} />} label="Quant-only" value={pct(p.quant, 1, true)} />
                    <TooltipRow
                      strong
                      label={p.excess >= 0 ? "News helped" : "News hurt"}
                      value={
                        <span className="inline-flex items-center gap-0.5">
                          <Icon className="size-3.5" aria-hidden />
                          {pp(p.excess)}
                        </span>
                      }
                    />
                    <div className="mt-1 text-[11px] text-subtle">{p.date === asOf ? "Selected: rank movers below" : "Click to see rank movers at this date"}</div>
                  </TooltipCard>
                );
              }}
            />
            <Bar
              dataKey="excess"
              maxBarSize={24}
              isAnimationActive={false}
              cursor="pointer"
              onClick={(d: { payload?: ExcessPoint }) => d.payload && select(d.payload.date)}
              shape={(p: object) => <DivergingBar {...p} />}
              background={(p: { x?: number; y?: number; width?: number; height?: number; payload?: ExcessPoint }) =>
                p.payload?.date === asOf ? (
                  <rect x={(p.x ?? 0) - 3} y={p.y} width={(p.width ?? 0) + 6} height={p.height} rx={4} fill="var(--surface-3)" />
                ) : (
                  <g />
                )
              }
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

/** Table twin of the excess chart; each row can select its rebalance (keyboard path for the click). */
export function ExcessTable({ rows, asOf }: { rows: ExcessPoint[]; asOf: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const select = (d: string) => {
    const next = new URLSearchParams(params);
    next.set("asof", d);
    router.replace(`${pathname}?${next.toString()}#rank-movers`, { scroll: false });
  };
  return (
    <table className="w-full text-dense">
      <caption className="sr-only">Per-rebalance holding-period returns and the news effect</caption>
      <thead className="sticky top-0 bg-surface-1">
        <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
          <th scope="col" className="py-2 pr-3 font-medium">Rebalance</th>
          <th scope="col" className="py-2 pr-3 text-right font-medium">Quant+NLP</th>
          <th scope="col" className="py-2 pr-3 text-right font-medium">Quant-only</th>
          <th scope="col" className="py-2 pr-3 text-right font-medium">News effect</th>
          <th scope="col" className="py-2 text-right font-medium"><span className="sr-only">Action</span></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.date} className="border-b border-border/60 last:border-0" aria-current={r.date === asOf ? "date" : undefined}>
            <td className="num py-1.5 pr-3">
              {date(r.date)}
              {r.fold > 0 && <span className="ml-2 text-[12px] text-subtle">Fold {r.fold}</span>}
            </td>
            <td className="num py-1.5 pr-3 text-right">{pct(r.news, 1, true)}</td>
            <td className="num py-1.5 pr-3 text-right">{pct(r.quant, 1, true)}</td>
            <td className="py-1.5 pr-3 text-right">
              <Delta value={r.excess} format={(v) => pp(v)} />
            </td>
            <td className="py-1.5 text-right">
              {r.date === asOf ? (
                <span className="text-[12px] text-muted-foreground">Selected</span>
              ) : (
                <button type="button" onClick={() => select(r.date)} className="text-[12px] font-medium text-link hover:underline">
                  Show movers
                </button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
