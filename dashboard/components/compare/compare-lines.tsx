"use client";

import { useMemo } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LineKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, fromTime, niceTicks, toTime } from "@/components/charts/series";
import { COMPANY_STYLE } from "@/lib/compare";
import { DASH, date as fmtDate, monthShort, num, pct } from "@/lib/format";
import { bi } from "@/lib/bi";

export type LineFormat = "rank" | "pct" | "index" | "tone" | "count";

const fmt = (f: LineFormat, v: number | null | undefined) => {
  if (v == null) return DASH;
  if (f === "rank") return `${v}`;
  if (f === "pct") return pct(v);
  if (f === "index") return num(v, 1);
  if (f === "tone") return num(v, 2, true);
  return num(v, 0);
};

/**
 * Up to three companies over one shared time axis (the study's ranked sessions), so every chart on the compare
 * page lines up. Gaps stay gaps (null is never drawn as zero). Each company has its colour, line style and an
 * end label; the table twin carries every value.
 */
export function CompareLines({ dates, tickers, names, styles = COMPANY_STYLE, values, format, domain, label, marker, nullNote, height = 240, step = false, gapDays = 10 }: {
  dates: string[];
  /** Series keys (tickers on the compare page). */
  tickers: string[];
  /** Display names, when they differ from the keys. */
  names?: string[];
  /** Colour and dash per series (default: the compared-company styles). */
  styles?: readonly { color: string; dash?: string }[];
  values: (number | null)[][];
  format: LineFormat;
  /** Shared x-axis range (ISO dates), the same on every chart of the page. */
  domain: [string, string];
  label: string;
  /** A date to mark (the selected prediction day). */
  marker?: string;
  /** What a missing value means, for the tooltip. */
  nullNote?: string;
  height?: number;
  step?: boolean;
  /** Longer jumps between dates are shown as gaps (default 10 days). */
  gapDays?: number;
}) {
  // A jump of more than `gapDays` between two dates is a gap in the data: an empty row breaks the line there.
  const data = useMemo(() => {
    const rows: Record<string, number | string | null>[] = [];
    dates.forEach((d, i) => {
      const t = toTime(d);
      if (i > 0 && t - toTime(dates[i - 1]) > gapDays * 864e5) {
        rows.push(Object.fromEntries([["t", (t + toTime(dates[i - 1])) / 2], ["date", null], ...tickers.map((tk) => [tk, null])]));
      }
      rows.push(Object.fromEntries([["t", t], ["date", d], ...tickers.map((tk, k) => [tk, values[k][i]])]));
    });
    return rows;
  }, [dates, tickers, values, gapDays]);
  const lo = toTime(domain[0]);
  const hi = toTime(domain[1]);
  const ticks = useMemo(() => {
    const out: number[] = [];
    const d = new Date(lo);
    d.setUTCDate(1);
    while (d.getTime() <= hi) {
      if (d.getTime() >= lo) out.push(d.getTime());
      d.setUTCMonth(d.getUTCMonth() + 1);
    }
    return out;
  }, [lo, hi]);
  const all = values.flat().filter((v): v is number => v != null);
  const rank = format === "rank";
  const yTicks = rank ? [1, 5, 10, 15] : niceTicks(Math.min(...all, format === "index" ? 100 : Infinity), Math.max(...all, format === "index" ? 100 : -Infinity), 4);
  // Index of each company's last value in `data` (gap rows included), for the end label.
  const last = tickers.map((t) => {
    for (let i = data.length - 1; i >= 0; i--) if (data[i][t] != null) return i;
    return -1;
  });
  // End labels: spread apart vertically when the lines finish close together (at least 13 px).
  const yLo = rank ? 1 : yTicks[0];
  const ySpan = (rank ? 15 : yTicks.at(-1)!) - yLo || 1;
  const plot = height - 40;
  const pix = (v: number) => (rank ? ((v - yLo) / ySpan) * plot : plot - ((v - yLo) / ySpan) * plot);
  const ends = tickers.map((t, k) => (last[k] >= 0 ? pix(data[last[k]][t] as number) : null));
  const shift = tickers.map(() => 0);
  const order = ends.map((y, k) => ({ y, k })).filter((e): e is { y: number; k: number } => e.y != null).sort((a, b) => a.y - b.y);
  let floor = -Infinity;
  for (const e of order) {
    const y = Math.max(e.y, floor + 13);
    shift[e.k] = y - e.y;
    floor = y;
  }
  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: Record<string, number | string | null> }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p || p.date == null) return null;
    return (
      <TooltipCard title={fmtDate(p.date as string)}>
        {tickers.map((t, k) => (
          <TooltipRow key={t} marker={<LineKey series={styles[k]} />} label={names?.[k] ?? t} value={p[t] == null ? (nullNote ?? DASH) : fmt(format, p[t] as number)} />
        ))}
      </TooltipCard>
    );
  };
  return (
    <div style={{ height }} role="img" aria-label={bi(`${label}. Use the table view for values.`, `${label}. استخدم عرض الجدول لرؤية القيم.`)}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: marker ? 20 : 10, right: Math.max(44, 12 + 7 * Math.max(...(names ?? tickers).map((x) => x.length))), bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="t" type="number" domain={[lo, hi]} ticks={ticks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} minTickGap={12} allowDataOverflow />
          <YAxis
            reversed={rank}
            domain={rank ? [1, 15] : [yTicks[0], yTicks.at(-1)!]}
            ticks={yTicks}
            interval={0}
            tickFormatter={(v: number) => (format === "pct" ? pct(v, 1) : format === "tone" ? num(v, 1, true) : num(v, 0))}
            tick={AXIS.tick}
            stroke="transparent"
            tickLine={false}
            width={format === "pct" ? 44 : 36}
          />
          {format === "index" && <ReferenceLine y={100} stroke="var(--border-strong)" />}
          {format === "tone" && <ReferenceLine y={0} stroke="var(--border-strong)" />}
          {marker && <ReferenceLine x={toTime(marker)} stroke="var(--foreground)" strokeDasharray="3 3" label={{ value: "selected day", position: "top", fill: "var(--axis)", fontSize: 11 }} />}
          <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
          {tickers.map((t, k) => (
            <Line
              key={t}
              type={step ? "stepAfter" : "linear"}
              dataKey={t}
              stroke={styles[k].color}
              strokeDasharray={styles[k].dash}
              strokeWidth={2}
              dot={false}
              connectNulls={false}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface-1)" }}
              isAnimationActive={false}
              label={(props: { index?: number; x?: number | string; y?: number | string }) =>
                props.index === last[k] ? (
                  <text key={`l-${t}`} x={Number(props.x) + 6} y={Number(props.y) + 4 + shift[k]} fontSize={11} fontWeight={600} fill="var(--foreground)">{names?.[k] ?? t}</text>
                ) : (
                  <g key={`n-${t}-${props.index}`} />
                )
              }
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
