"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS } from "@/components/charts/series";
import { int, month, monthShort } from "@/lib/format";
import { SOURCE_COLORS } from "./model";


export interface SourceMonth {
  month: string;
  amwal: number;
  almal: number;
}

export function SourceVolume({ data, asOf }: { data: SourceMonth[]; asOf: string }) {
  const asOfMonth = asOf.slice(0, 7);
  const future = (m: string) => m >= asOfMonth;
  return (
    <div className="h-[220px]" role="img" aria-label="Unique articles per month by source. Use the table view for values.">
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
              return (
                <TooltipCard title={month(p.month)}>
                  <TooltipRow marker={<SwatchKey color={SOURCE_COLORS.almal} />} label="Al Mal" value={int(p.almal)} />
                  <TooltipRow marker={<SwatchKey color={SOURCE_COLORS.amwal} />} label="Amwal Al Ghad" value={int(p.amwal)} />
                  <TooltipRow label="Total" value={int(p.amwal + p.almal)} strong />
                  {future(p.month) && <div className="mt-1 text-muted-foreground">On or after the as-of date</div>}
                </TooltipCard>
              );
            }}
          />
          {(["amwal", "almal"] as const).map((k, idx) => (
            <Bar key={k} dataKey={k} stackId="s" fill={SOURCE_COLORS[k]} stroke="var(--surface-1)" strokeWidth={idx === 0 ? 1 : 0} radius={idx === 1 ? [3, 3, 0, 0] : 0} isAnimationActive={false} maxBarSize={18}>
              {data.map((d) => (
                <Cell key={d.month} fillOpacity={future(d.month) ? 0.35 : 1} />
              ))}
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
