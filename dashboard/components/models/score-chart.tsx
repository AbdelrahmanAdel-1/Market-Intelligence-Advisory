"use client";

import { useMemo } from "react";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LineKey, SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS } from "@/components/charts/series";
import { date, int, monthShort, num } from "@/lib/format";

export type DailyScore = { date: string; period: string; price: number; news: number };

const PRICE = "var(--series-price)";
const SENT = "var(--series-news)";
const SAME = "var(--surface-3)";
const EPS = 1e-9;

type Winner = "price" | "sentiment" | "same";
const winner = (d: DailyScore): Winner => (d.price > d.news + EPS ? "price" : d.news > d.price + EPS ? "sentiment" : "same");

/** Running lead, win counts and month ticks; a plain function so the render stays pure. */
function summarise(daily: DailyScore[]) {
  const wins = { price: 0, sentiment: 0, same: 0 };
  const ticks: string[] = [];
  const seen = new Set<string>();
  const data: (DailyScore & { i: number; w: Winner; lead: number; split: boolean })[] = [];
  let lead = 0;
  for (let i = 0; i < daily.length; i++) {
    const d = daily[i];
    const w = winner(d);
    wins[w] += 1;
    lead += w === "price" ? 1 : w === "sentiment" ? -1 : 0;
    const m = d.date.slice(0, 7);
    if (!seen.has(m) && Number(d.date.slice(8)) <= 12) ticks.push(d.date);
    seen.add(m);
    data.push({ ...d, i, w, lead, split: i > 0 && daily[i - 1].period !== d.period });
  }
  return { data, wins, ticks };
}

/**
 * Which model picked the riskiest 3 better, day by day. The line is a running count: +1 on a day
 * the price model scored higher, −1 when price + sentiment did, unchanged when both scored the same.
 * One series, one axis; the strip below shows every single day.
 */
export function ScoreChart({ daily }: { daily: DailyScore[] }) {
  const { data, wins, ticks } = useMemo(() => summarise(daily), [daily]);
  const splitDay = data.find((d) => d.split)?.date;
  const final = data.at(-1)?.lead ?? 0;

  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: (typeof data)[number] }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={`${date(p.date)} · ${p.period === "final_test" ? "unseen test" : "development"}`}>
        <TooltipRow marker={<SwatchKey color={PRICE} />} label="Price model" value={num(p.price, 2)} />
        <TooltipRow marker={<SwatchKey color={SENT} />} label="Price + sentiment" value={num(p.news, 2)} />
        <TooltipRow label="That day" value={p.w === "same" ? "same top 3 score" : p.w === "price" ? "price model better" : "price + sentiment better"} />
        <TooltipRow label="Price model ahead by" value={`${p.lead} days`} />
      </TooltipCard>
    );
  };

  return (
    <div className="grid gap-4">
      <dl className="grid grid-cols-3 gap-2">
        {([
          ["price", "Price model better", PRICE],
          ["same", "Both the same", SAME],
          ["sentiment", "Price + sentiment better", SENT],
        ] as const).map(([k, label, color]) => (
          <div key={k} className="rounded-md bg-surface-2 px-3 py-2">
            <dt className="flex items-center gap-1.5 text-caption text-muted-foreground"><SwatchKey color={color} />{label}</dt>
            <dd className="num text-[20px] font-semibold text-foreground">{int(wins[k])} <span className="text-caption font-normal text-muted-foreground">days</span></dd>
          </div>
        ))}
      </dl>

      <div>
        <p className="mb-1 flex items-center gap-2 text-caption text-muted-foreground">
          <LineKey series={{ color: PRICE }} /> Days ahead for the price model (wins minus losses, running total). Up = price model winning.
        </p>
        <div className="h-[220px]" role="img" aria-label={`Running count of days won: the price model ends ${final} days ahead. Use the table view for daily scores.`}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--grid)" />
              <XAxis dataKey="date" type="category" ticks={ticks} interval={0} tickFormatter={(d: string) => monthShort(d)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
              <YAxis allowDecimals={false} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} tickFormatter={(v: number) => (v > 0 ? `+${v}` : `${v}`)} />
              <ReferenceLine y={0} stroke="var(--border-strong)" />
              {splitDay && <ReferenceLine x={splitDay} stroke="var(--border-strong)" strokeDasharray="4 3" label={{ value: "unseen test starts", position: "insideTopLeft", fill: "var(--axis)", fontSize: 11 }} />}
              <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
              <Area type="stepAfter" dataKey="lead" stroke={PRICE} strokeWidth={2} fill={PRICE} fillOpacity={0.12} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div>
        <p className="mb-1.5 text-caption text-muted-foreground">Every day, in order: which model scored higher</p>
        <div className="flex h-4 gap-px overflow-hidden rounded-sm" role="img" aria-label={`${wins.price} days price model better, ${wins.same} days the same, ${wins.sentiment} days price + sentiment better`}>
          {data.map((d) => (
            <div key={d.date} title={`${date(d.date)}: ${d.w === "same" ? "same" : d.w === "price" ? "price model better" : "price + sentiment better"}`}
              className={d.split ? "ml-1.5" : undefined} style={{ flex: 1, background: d.w === "price" ? PRICE : d.w === "sentiment" ? SENT : SAME }} />
          ))}
        </div>
        <div className="mt-1 flex justify-between text-caption text-muted-foreground"><span>{date(data[0]?.date)}</span><span>{date(data.at(-1)?.date)}</span></div>
      </div>
    </div>
  );
}

const AVG_FROM = 5;

type AvgRow = { date: string; period: string; price: number | null; news: number | null; dayPrice: number | null; dayNews: number | null; n: number };

/** Running mean within each period (reset when the unseen test starts); a null row keeps the gap. */
function runningAverage(daily: DailyScore[]) {
  const rows: AvgRow[] = [];
  const ends: { period: string; price: number; news: number; days: number }[] = [];
  let sp = 0, sn = 0, n = 0;
  for (let i = 0; i < daily.length; i++) {
    const d = daily[i];
    if (i > 0 && daily[i - 1].period !== d.period) {
      ends.push({ period: daily[i - 1].period, price: sp / n, news: sn / n, days: n });
      rows.push({ date: `gap-${d.date}`, period: "gap", price: null, news: null, dayPrice: null, dayNews: null, n: 0 });
      sp = sn = n = 0;
    }
    sp += d.price; sn += d.news; n += 1;
    const ready = n >= AVG_FROM; // every day counts; the first few points are not drawn because they swing
    rows.push({ date: d.date, period: d.period, price: ready ? sp / n : null, news: ready ? sn / n : null, dayPrice: d.price, dayNews: d.news, n });
  }
  if (n) ends.push({ period: daily.at(-1)!.period, price: sp / n, news: sn / n, days: n });
  return { rows, ends };
}

const PERIOD_NAME = (p: string) => (p === "final_test" ? "Unseen test" : "Development");

/**
 * The overall score as it builds up: each point is the average of every day so far in its period,
 * so the last point of each line is the score reported for that period.
 */
export function AverageChart({ daily }: { daily: DailyScore[] }) {
  const { rows, ends } = useMemo(() => runningAverage(daily), [daily]);
  const ticks = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const r of rows) {
      const m = r.date.slice(0, 7);
      if (r.period !== "gap" && !seen.has(m) && Number(r.date.slice(8)) <= 12) out.push(r.date);
      seen.add(m);
    }
    return out;
  }, [rows]);
  const values = rows.flatMap((r) => (r.price == null || r.news == null ? [] : [r.price, r.news]));
  const lo = Math.floor((Math.min(...values) - 0.02) * 20) / 20;
  const hi = Math.ceil((Math.max(...values) + 0.02) * 20) / 20;
  const split = rows.find((r) => r.period === "final_test")?.date;

  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: AvgRow }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p || p.price == null) return null;
    return (
      <TooltipCard title={`${date(p.date)} · ${PERIOD_NAME(p.period).toLowerCase()}, day ${p.n}`}>
        <TooltipRow marker={<LineKey series={{ color: PRICE }} />} label="Price model, average so far" value={num(p.price, 3)} />
        <TooltipRow marker={<LineKey series={{ color: SENT, dash: "5 3" }} />} label="Price + sentiment, average so far" value={num(p.news, 3)} />
        <TooltipRow label="That day's scores" value={`${num(p.dayPrice, 2)} vs ${num(p.dayNews, 2)}`} />
      </TooltipCard>
    );
  };

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-2"><LineKey series={{ color: PRICE }} /> Price model</span>
        <span className="inline-flex items-center gap-2"><LineKey series={{ color: SENT, dash: "5 3" }} /> Price + sentiment model</span>
      </div>
      <div className="h-[240px]" role="img" aria-label={`Running average score of both models. ${ends.map((e) => `${PERIOD_NAME(e.period)}: price ${num(e.price, 3)}, price + sentiment ${num(e.news, 3)}`).join(". ")}. Use the table view for values.`}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="date" type="category" ticks={ticks} interval={0} tickFormatter={(d: string) => monthShort(d)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
            <YAxis domain={[lo, hi]} tickCount={5} tickFormatter={(v: number) => num(v, 2)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} />
            {split && <ReferenceLine x={split} stroke="var(--border-strong)" strokeDasharray="4 3" label={{ value: "unseen test starts", position: "insideTopLeft", fill: "var(--axis)", fontSize: 11 }} />}
            <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
            <Line type="monotone" dataKey="news" stroke={SENT} strokeWidth={2} strokeDasharray="5 3" dot={false} connectNulls={false} isAnimationActive={false} />
            <Line type="monotone" dataKey="price" stroke={PRICE} strokeWidth={2.5} dot={false} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <dl className="grid gap-2 sm:grid-cols-2">
        {ends.map((e) => (
          <div key={e.period} className="rounded-md bg-surface-2 px-3 py-2">
            <dt className="text-caption text-muted-foreground">{PERIOD_NAME(e.period)}: final average over {e.days} days</dt>
            <dd className="mt-0.5 flex flex-wrap items-baseline gap-x-4 text-dense">
              <span className="inline-flex items-center gap-1.5"><LineKey series={{ color: PRICE }} />Price <span className="num font-semibold text-foreground">{num(e.price, 3)}</span></span>
              <span className="inline-flex items-center gap-1.5"><LineKey series={{ color: SENT, dash: "5 3" }} />Price + sentiment <span className="num font-semibold text-foreground">{num(e.news, 3)}</span></span>
            </dd>
          </div>
        ))}
      </dl>
      <p className="text-caption text-muted-foreground">
        Lines start on the {AVG_FROM}th day of each period: an average of just a few days swings a lot, so those points are left out of the drawing but still count in the score. The line restarts when the unseen test begins, because those days are scored separately.
      </p>
    </div>
  );
}
