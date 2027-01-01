"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS } from "@/components/charts/series";
import { int, month, monthShort } from "@/lib/format";
import { SOURCE_COLORS } from "./model";
import { bi } from "@/lib/bi";

export interface SourceSeries {
  /** Recharts data key, e.g. "s0". */
  key: string;
  label: string;
}

export type SourceMonth = { month: string } & Record<string, number | string>;

/** Articles per month (Cairo time), stacked by source. */
export function SourceVolume({ data, sources }: { data: SourceMonth[]; sources: SourceSeries[] }) {
  return (
    <div className="h-[220px]" role="img" aria-label={bi("Articles per month by source. Use the table view for values.", "المقالات في كل شهر حسب المصدر. استخدم عرض الجدول للقيم.")}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="month" tickFormatter={(m: string) => monthShort(m)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} interval="preserveStartEnd" minTickGap={24} tickMargin={6} />
          <YAxis tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} tickFormatter={(v: number) => int(v)} />
          <Tooltip
            isAnimationActive={false}
            cursor={{ fill: "var(--surface-2)" }}
            content={({ active, payload }) => {
              const p = (payload?.[0] as { payload?: SourceMonth } | undefined)?.payload;
              if (!active || !p) return null;
              const total = sources.reduce((s, x) => s + Number(p[x.key] ?? 0), 0);
              return (
                <TooltipCard title={month(p.month)}>
                  {sources.map((s, i) => (
                    <TooltipRow key={s.key} marker={<SwatchKey color={SOURCE_COLORS[i % SOURCE_COLORS.length]} />} label={s.label} value={int(Number(p[s.key] ?? 0))} />
                  ))}
                  <TooltipRow label={bi("Total", "المجموع")} value={int(total)} strong />
                </TooltipCard>
              );
            }}
          />
          {sources.map((s, idx) => (
            <Bar
              key={s.key}
              dataKey={s.key}
              stackId="s"
              fill={SOURCE_COLORS[idx % SOURCE_COLORS.length]}
              stroke="var(--surface-1)"
              strokeWidth={idx < sources.length - 1 ? 1 : 0}
              radius={idx === sources.length - 1 ? [3, 3, 0, 0] : 0}
              isAnimationActive={false}
              maxBarSize={18}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
