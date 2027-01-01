"use client";

import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Legend, LineKey, SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, fromTime, niceTicks, toTime } from "@/components/charts/series";
import { egp, int, month, monthShort, num, session } from "@/lib/format";
import { bi } from "@/lib/bi";

const PRICE = { color: "var(--series-price)" };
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
        <TooltipRow marker={<LineKey series={PRICE} />} label={bi("Adjusted close", "الإغلاق المعدّل")} value={egp(p.adjClose)} strong />
        <TooltipRow label={bi("Close as traded", "الإغلاق كما جرى تداوله")} value={egp(p.close)} />
      </TooltipCard>
    );
  };
  return (
    <div style={{ height }} role="img" aria-label={bi("Adjusted closing price over the study year. Use the table view for values.", "سعر الإغلاق المعدّل خلال سنة الدراسة. استخدم عرض الجدول لرؤية القيم.")}>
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
          <div className="text-muted-foreground">{bi("No articles this month (not neutral)", "لا مقالات في هذا الشهر (ليس محايدًا)")}</div>
        ) : (
          <>
            <TooltipRow marker={<SwatchKey color={POS} />} label={bi("Positive", "إيجابية")} value={int(p.positive)} />
            <TooltipRow label={bi("Neutral", "محايدة")} value={int(p.neutral)} />
            <TooltipRow marker={<SwatchKey color={NEG} />} label={bi("Negative", "سلبية")} value={int(p.negative)} />
          </>
        )}
      </TooltipCard>
    );
  };
  return (
    <div className="flex flex-col gap-3">
      <Legend items={[
        { key: "pos", label: bi("Positive articles (above)", "مقالات إيجابية (فوق)"), marker: <SwatchKey color={POS} /> },
        { key: "neg", label: bi("Negative articles (below)", "مقالات سلبية (تحت)"), marker: <SwatchKey color={NEG} /> },
      ]} />
      <div className="h-[220px]" role="img" aria-label={bi("Articles per month: positive above the line, negative below. Use the table view for values.", "المقالات في كل شهر: الإيجابية فوق الخط والسلبية تحته. استخدم عرض الجدول لرؤية القيم.")}>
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
