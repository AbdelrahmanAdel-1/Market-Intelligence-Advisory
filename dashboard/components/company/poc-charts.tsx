"use client";

import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Legend, LineKey, SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, fromTime, niceTicks, toTime } from "@/components/charts/series";
import { DASH, egp, int, month, monthShort, num, session } from "@/lib/format";

const PRICE = { color: "var(--series-price)" };
const SENT = { color: "var(--series-news)", dash: "5 3" };
const ACTUAL = { color: "var(--series-bench)", dash: "2 3" };
const POS = "var(--div-pos)";
const NEG = "var(--div-neg)";

function monthTicks(points: { t: number; date: string }[]) {
  const seen = new Set<string>();
  return points.filter((p) => {
    const ym = p.date.slice(0, 7);
    if (seen.has(ym)) return false;
    seen.add(ym);
    return true;
  }).map((p) => p.t);
}

function timeAxis(data: { t: number }[], ticks: number[]) {
  return (
    <XAxis dataKey="t" type="number" domain={[data[0]?.t ?? 0, data.at(-1)?.t ?? 1]} ticks={ticks} interval="preserveStartEnd" tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} minTickGap={16} />
  );
}

type Tip<T> = { active?: boolean; payload?: readonly { payload: T }[] };

/** One series: the adjusted closing price over the POC year. No legend; the title names it. */
export function PriceChart({ prices, height = 260 }: { prices: { date: string; close: number; adjClose: number }[]; height?: number }) {
  const data = useMemo(() => prices.map((p) => ({ ...p, t: toTime(p.date) })), [prices]);
  const ticks = useMemo(() => monthTicks(data), [data]);
  const values = prices.map((p) => p.adjClose);
  const yTicks = niceTicks(Math.min(...values), Math.max(...values), 4);
  const tip = ({ active, payload }: Tip<(typeof data)[number]>) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={session(p.date)}>
        <TooltipRow marker={<LineKey series={PRICE} />} label="Adjusted close" value={egp(p.adjClose)} strong />
        <TooltipRow label="Close as traded" value={egp(p.close)} />
      </TooltipCard>
    );
  };
  return (
    <div style={{ height }} role="img" aria-label="Adjusted closing price over the POC year. Use the table view for values.">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          {timeAxis(data, ticks)}
          <YAxis domain={[yTicks[0], yTicks.at(-1)!]} ticks={yTicks} tickFormatter={(v: number) => num(v, Number.isInteger(v) ? 0 : v < 10 ? 2 : 1)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} />
          <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
          <Line type="linear" dataKey="adjClose" stroke={PRICE.color} strokeWidth={2} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface-1)" }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export type RankPoint = { date: string; price: number | null; sentiment: number | null; actual: number | null };

/** Daily risk rank from both models, and the rank that actually happened. Rank 1 (top) = riskiest. */
export function RankHistoryChart({ history }: { history: RankPoint[] }) {
  const data = useMemo(() => history.map((d) => ({ ...d, t: toTime(d.date) })), [history]);
  const ticks = useMemo(() => monthTicks(data), [data]);
  const rank = (v: number | null) => (v == null ? DASH : `#${v}`);
  const tip = ({ active, payload }: Tip<(typeof data)[number]>) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={session(p.date)}>
        <TooltipRow marker={<LineKey series={PRICE} />} label="Price model" value={rank(p.price)} strong />
        <TooltipRow marker={<LineKey series={SENT} />} label="Price + sentiment model" value={p.sentiment == null ? "not tested this day" : rank(p.sentiment)} />
        <TooltipRow marker={<LineKey series={ACTUAL} />} label="What actually happened" value={p.actual == null ? "not known yet" : rank(p.actual)} />
      </TooltipCard>
    );
  };
  return (
    <div className="flex flex-col gap-3">
      <Legend items={[
        { key: "price", label: "Price model (in use)", marker: <LineKey series={PRICE} /> },
        { key: "sent", label: "Price + sentiment model (tested)", marker: <LineKey series={SENT} /> },
        { key: "act", label: "What actually happened, 20 sessions later", marker: <LineKey series={ACTUAL} /> },
      ]} />
      <div className="h-[260px]" role="img" aria-label="Daily risk rank from the price model and the price plus sentiment model, with the actual rank. Rank 1 is the riskiest. Use the table view for values.">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            {timeAxis(data, ticks)}
            <YAxis reversed domain={[1, 15]} ticks={[1, 5, 10, 15]} interval={0} tickFormatter={(v: number) => `#${v}`} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} />
            <ReferenceArea y1={1} y2={5} fill="var(--neg-bg)" fillOpacity={0.35} />
            <ReferenceArea y1={11} y2={15} fill="var(--pos-bg)" fillOpacity={0.35} />
            <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
            <Line type="stepAfter" dataKey="actual" stroke={ACTUAL.color} strokeDasharray={ACTUAL.dash} strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
            <Line type="stepAfter" dataKey="sentiment" stroke={SENT.color} strokeDasharray={SENT.dash} strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
            <Line type="stepAfter" dataKey="price" stroke={PRICE.color} strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="text-caption text-muted-foreground">Red band: the 5 places expected to swing the most (high risk). Green band: the 5 calmest (low risk).</p>
    </div>
  );
}

export type MonthTone = { month: string; positive: number; neutral: number; negative: number };

/** Articles per month by Laya tone: positive above the line, negative below. Neutral is in the tooltip. */
export function ToneMonthsChart({ months }: { months: MonthTone[] }) {
  const data = useMemo(() => months.map((m) => ({ ...m, down: -m.negative })), [months]);
  const top = Math.max(1, ...months.map((m) => Math.max(m.positive, m.negative)));
  const yTicks = niceTicks(0, top, 3).filter((v) => v > 0);
  const edge = yTicks.at(-1) ?? top;
  const tip = ({ active, payload }: Tip<(typeof data)[number]>) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    const total = p.positive + p.neutral + p.negative;
    return (
      <TooltipCard title={month(`${p.month}-01`)}>
        {total === 0 ? (
          <div className="text-muted-foreground">No articles this month (not neutral)</div>
        ) : (
          <>
            <TooltipRow marker={<SwatchKey color={POS} />} label="Positive" value={int(p.positive)} />
            <TooltipRow label="Neutral" value={int(p.neutral)} />
            <TooltipRow marker={<SwatchKey color={NEG} />} label="Negative" value={int(p.negative)} />
          </>
        )}
      </TooltipCard>
    );
  };
  return (
    <div className="flex flex-col gap-3">
      <Legend items={[
        { key: "pos", label: "Positive articles (above)", marker: <SwatchKey color={POS} /> },
        { key: "neg", label: "Negative articles (below)", marker: <SwatchKey color={NEG} /> },
      ]} />
      <div className="h-[220px]" role="img" aria-label="Articles per month: positive above the line, negative below. Use the table view for values.">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} stackOffset="sign" margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap="20%">
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="month" tickFormatter={(m: string) => monthShort(`${m}-01`)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} interval="preserveStartEnd" minTickGap={8} />
            <YAxis domain={[-edge, edge]} ticks={[...yTicks.map((v) => -v).reverse(), 0, ...yTicks]} tickFormatter={(v: number) => int(Math.abs(v))} tick={AXIS.tick} stroke="transparent" tickLine={false} width={32} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip content={(p) => tip(p as never)} cursor={{ fill: "var(--surface-2)", fillOpacity: 0.6 }} isAnimationActive={false} />
            <Bar dataKey="positive" stackId="t" fill={POS} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="down" stackId="t" fill={NEG} radius={[0, 0, 4, 4]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
