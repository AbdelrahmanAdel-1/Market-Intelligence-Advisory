"use client";

import { useMemo } from "react";
import { Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, fromTime, niceTicks, toTime } from "@/components/charts/series";
import type { FeatureGroup } from "@/lib/data/schemas";
import { date, monthShort, num, pct } from "@/lib/format";

export interface Multiple {
  feature: string;
  label: string;
  group: FeatureGroup;
}

const COLOR: Record<FeatureGroup, string> = { news: "var(--series-news)", price: "var(--series-price)" };

/**
 * Small multiples (design-spec §3.2): one line per top feature, shared x (rebalances) and
 * shared y so heights compare across panels; training band shaded; synced crosshair.
 */
export function ImportanceMultiples({
  features,
  rows,
  measure,
  asOf,
}: {
  features: Multiple[];
  rows: { date: string; split: "train" | "test"; values: Record<string, number> }[];
  measure: "shap" | "gain";
  asOf: string;
}) {
  const data = useMemo(() => rows.map((r) => ({ t: toTime(r.date), date: r.date, split: r.split, ...r.values })), [rows]);
  const yTicks = useMemo(() => {
    const max = Math.max(...rows.flatMap((r) => features.map((f) => r.values[f.feature] ?? 0)));
    return niceTicks(0, max, 2);
  }, [rows, features]);
  const trainEnd = data.filter((d) => d.split === "train").at(-1)?.t;
  const domain: [number, number] = [data[0]?.t ?? 0, data.at(-1)?.t ?? 1];
  const fmt = (v: number) => (measure === "gain" ? pct(v, 1) : num(v, 3));
  const yearTicks = data.filter((d) => d.date.slice(5, 7) === "01").map((d) => d.t);
  const asOfT = toTime(asOf);

  return (
    <div className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-4">
      {features.map((f) => {
        const last = rows.at(-1)?.values[f.feature];
        return (
          <figure key={f.feature} className="min-w-0">
            <figcaption className="mb-1 flex items-baseline gap-2">
              <span aria-hidden className="inline-block size-2.5 shrink-0 self-center rounded-[3px]" style={{ background: COLOR[f.group] }} />
              <span className="truncate text-dense font-medium text-text-2">{f.label}</span>
              <span className="num ml-auto text-caption text-muted-foreground">{last != null ? fmt(last) : ""}</span>
            </figcaption>
            <div className="h-[96px]" role="img" aria-label={`${f.label} importance at each rebalance. Use the table view for values.`}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} syncId="importance-multiples">
                  {trainEnd && <ReferenceArea x1={domain[0]} x2={trainEnd} fill="var(--surface-2)" fillOpacity={1} strokeOpacity={0} />}
                  {asOfT >= domain[0] && asOfT <= domain[1] && <ReferenceLine x={asOfT} stroke="var(--text-2)" strokeWidth={1} />}
                  <XAxis dataKey="t" type="number" domain={domain} ticks={yearTicks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={{ ...AXIS.tick, fontSize: 11 }} stroke={AXIS.stroke} tickLine={false} tickMargin={4} height={18} />
                  <YAxis ticks={yTicks} domain={[0, yTicks.at(-1)!]} tickFormatter={(v: number) => (measure === "gain" ? pct(v, 0) : num(v, 2))} tick={{ ...AXIS.tick, fontSize: 11 }} stroke="transparent" tickLine={false} width={36} />
                  <Tooltip
                    isAnimationActive={false}
                    cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }}
                    content={({ active, payload }) => {
                      const p = (payload?.[0] as { payload?: { date: string; split: string } & Record<string, number> } | undefined)?.payload;
                      if (!active || !p) return null;
                      return (
                        <TooltipCard title={`${date(p.date)}${p.split === "train" ? " (training)" : ""}`}>
                          <TooltipRow label={f.label} value={fmt(p[f.feature] as number)} />
                        </TooltipCard>
                      );
                    }}
                  />
                  <Line dataKey={f.feature} stroke={COLOR[f.group]} strokeWidth={2} dot={false} activeDot={{ r: 4, stroke: "var(--surface-1)", strokeWidth: 2 }} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </figure>
        );
      })}
    </div>
  );
}
