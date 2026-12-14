"use client";

import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LineKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, fromTime, niceTicks, SERIES, toTime } from "@/components/charts/series";
import { DASH, date, monthShort, num, session } from "@/lib/format";

type SentPoint = { date: string; avg: number | null; trend: number | null; shock: number | null };

function quarterTicks(ts: { t: number; date: string }[]) {
  const seen = new Set<string>();
  const out: number[] = [];
  for (const p of ts) {
    const ym = p.date.slice(0, 7);
    if (!seen.has(ym) && (+p.date.slice(5, 7) - 1) % 3 === 0) {
      seen.add(ym);
      out.push(p.t);
    }
  }
  return out.length > 8 ? out.filter((_, i) => i % 2 === 0) : out;
}

const AVG = { color: "var(--series-news)" };
const TREND = { color: "var(--accent-light)", dash: "4 3" };

/**
 * Sentiment dynamics. avg and trend share a [−1, 1] scale; shock is a z-score, so it gets its own
 * chart below (no dual axes). Gaps are real gaps: connectNulls is off and the tooltip says so.
 */
export function SentimentDynamics({ points }: { points: SentPoint[] }) {
  const data = useMemo(() => points.map((p) => ({ ...p, t: toTime(p.date) })), [points]);
  const ticks = useMemo(() => quarterTicks(data), [data]);
  const domain: [number, number] = [data[0]?.t ?? 0, data.at(-1)?.t ?? 1];
  const shockTicks = useMemo(() => {
    const m = Math.max(1, ...points.map((p) => Math.abs(p.shock ?? 0)));
    return niceTicks(-m, m, 4);
  }, [points]);

  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: SentPoint }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={session(p.date)}>
        {p.avg == null ? (
          <div className="text-muted-foreground">No PASS news in the window (not neutral)</div>
        ) : (
          <>
            <TooltipRow marker={<LineKey series={AVG} />} label="Average, 20 sessions" value={num(p.avg, 2, true)} />
            <TooltipRow marker={<LineKey series={TREND} />} label="Trend vs prior 40" value={p.trend == null ? DASH : num(p.trend, 2, true)} />
            <TooltipRow label="Shock (z)" value={p.shock == null ? DASH : num(p.shock, 2, true)} />
          </>
        )}
      </TooltipCard>
    );
  };

  const x = (
    <XAxis dataKey="t" type="number" domain={domain} ticks={ticks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
  );

  return (
    <div className="flex flex-col gap-1">
      <div className="h-[180px]" role="img" aria-label="Sentiment average and trend over time; gaps mean no PASS news. Use the table view for values.">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} syncId="company-sent">
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            {x}
            <YAxis domain={[-1, 1]} ticks={[-1, -0.5, 0, 0.5, 1]} tickFormatter={(v: number) => num(v, 1, v !== 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
            <Line dataKey="avg" stroke={AVG.color} strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
            <Line dataKey="trend" stroke={TREND.color} strokeDasharray={TREND.dash} strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="text-caption text-muted-foreground">Shock: last 5 sessions vs the 60-session norm (z-score)</div>
      <div className="h-[100px]" role="img" aria-label="Sentiment shock over time as bars above and below zero">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }} syncId="company-sent" barCategoryGap={0}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            {x}
            <YAxis ticks={shockTicks} domain={[shockTicks[0], shockTicks.at(-1)!]} tickFormatter={(v: number) => num(v, 0, v > 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip content={(p) => tip(p as never)} cursor={{ fill: "var(--surface-2)" }} isAnimationActive={false} />
            <Bar dataKey="shock" isAnimationActive={false}>
              {data.map((d) => (
                <Cell key={d.t} fill={(d.shock ?? 0) >= 0 ? "var(--div-pos)" : "var(--div-neg)"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

type RankPoint = { date: string; rankQuant: number | null; rankNews: number | null; members: number };

/** Rank history: step lines, rank 1 at the top, portfolio band shaded; gaps = not a member. */
export function RankHistory({ points, k, asOf }: { points: RankPoint[]; k: number; asOf: string }) {
  const data = useMemo(() => points.map((p) => ({ ...p, t: toTime(p.date) })), [points]);
  const maxMembers = Math.max(...points.map((p) => p.members), k);
  const domain: [number, number] = [data[0]?.t ?? 0, data.at(-1)?.t ?? 1];
  const yearTicks = data.filter((d) => d.date.slice(5, 7) === "01").map((d) => d.t);
  const asOfT = toTime(asOf);
  return (
    <div className="h-[240px]" role="img" aria-label="Rank at each rebalance with and without news; rank 1 is the top. Use the table view for values.">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <ReferenceArea y1={1} y2={k} fill="var(--tint-violet)" fillOpacity={1} strokeOpacity={0} />
          <XAxis dataKey="t" type="number" domain={domain} ticks={yearTicks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
          <YAxis reversed domain={[1, Math.ceil(maxMembers / 10) * 10]} ticks={[1, 20, 40, 60, 80, 100].filter((t) => t <= maxMembers + 9)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={32} />
          {asOfT >= domain[0] && asOfT <= domain[1] && <ReferenceLine x={asOfT} stroke="var(--text-2)" />}
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: "var(--border-strong)" }}
            content={({ active, payload }) => {
              const p = (payload?.[0] as { payload?: RankPoint } | undefined)?.payload;
              if (!active || !p) return null;
              return (
                <TooltipCard title={`Rebalance ${date(p.date)}`}>
                  {p.rankNews == null ? (
                    <div className="text-muted-foreground">Not an EGX100 member at this date</div>
                  ) : (
                    <>
                      <TooltipRow marker={<LineKey series={SERIES.news} />} label="Rank, +news" value={`${p.rankNews} of ${p.members}`} />
                      <TooltipRow marker={<LineKey series={SERIES.quant} />} label="Rank, quant" value={`${p.rankQuant} of ${p.members}`} />
                    </>
                  )}
                </TooltipCard>
              );
            }}
          />
          <Line type="stepAfter" dataKey="rankQuant" stroke={SERIES.quant.color} strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
          <Line type="stepAfter" dataKey="rankNews" stroke={SERIES.news.color} strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} activeDot={{ r: 4, stroke: "var(--surface-1)", strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
