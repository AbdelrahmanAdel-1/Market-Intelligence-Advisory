"use client";

import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LineKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS } from "@/components/charts/series";
import type { NlpQualityResult } from "@/lib/data/schemas";
import { int, monthShort, num, pct } from "@/lib/format";
import { ROUTE_COLORS } from "./gauges";

const BEFORE = { color: "var(--series-bench)", dash: "4 3" };
const AFTER = { color: "var(--series-news)" };

/** Reliability diagram: accuracy per confidence bin against the diagonal, before and after calibration. */
export function Reliability({ bins }: { bins: NlpQualityResult["calibration"]["bins"] }) {
  const data = bins.filter((b) => b.count > 0); // empty bins have no accuracy to plot
  return (
    <div className="h-[260px]" role="img" aria-label="Reliability diagram: observed accuracy against confidence, before and after calibration, with the perfect-calibration diagonal. Use the table view for values.">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 16, left: 0 }}>
          <CartesianGrid stroke="var(--grid)" />
          <XAxis
            dataKey="confidence"
            type="number"
            domain={[0, 1]}
            ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
            tickFormatter={(v: number) => num(v, 1)}
            tick={AXIS.tick}
            stroke={AXIS.stroke}
            tickLine={false}
            label={{ value: "Confidence", position: "insideBottom", offset: -10, fill: "var(--muted-foreground)", fontSize: 12 }}
          />
          <YAxis domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} tickFormatter={(v: number) => num(v, 1)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} />
          <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--border-strong)" strokeDasharray="2 3" label={{ value: "perfect", position: "insideTopLeft", fill: "var(--subtle)", fontSize: 11 }} />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: "var(--border-strong)" }}
            content={({ active, payload }) => {
              const p = (payload?.[0] as { payload?: (typeof data)[number] } | undefined)?.payload;
              if (!active || !p) return null;
              return (
                <TooltipCard title={`Confidence bin ${num(p.confidence - 0.05, 1)}–${num(p.confidence + 0.05, 1)}`}>
                  <TooltipRow marker={<LineKey series={BEFORE} />} label="Accuracy, before" value={pct(p.before, 0)} />
                  <TooltipRow marker={<LineKey series={AFTER} />} label="Accuracy, after" value={pct(p.after, 0)} />
                  <TooltipRow label="Records" value={int(p.count)} />
                </TooltipCard>
              );
            }}
          />
          <Line dataKey="before" stroke={BEFORE.color} strokeDasharray={BEFORE.dash} strokeWidth={2} dot={{ r: 3, fill: BEFORE.color, strokeWidth: 0 }} isAnimationActive={false} />
          <Line dataKey="after" stroke={AFTER.color} strokeWidth={2} dot={{ r: 4, fill: AFTER.color, stroke: "var(--surface-1)", strokeWidth: 2 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

const PLOT_LEFT = 40;
const PLOT_RIGHT = 12;

/**
 * Risk–coverage curve with a movable τ. The slider is the keyboard path; clicking the chart picks
 * the nearest τ. The readout shows what that confidence threshold would give.
 */
export function RiskCoverage({ curve, tau: configured, target }: { curve: NlpQualityResult["riskCoverage"]["curve"]; tau: number; target: number }) {
  const points = useMemo(() => [...curve].sort((a, b) => a.tau - b.tau), [curve]);
  const start = Math.max(0, points.findIndex((p) => Math.abs(p.tau - configured) < 1e-9));
  const [i, setI] = useState(start);
  const sel = points[i];
  const byCoverage = useMemo(() => [...points].sort((a, b) => a.coverage - b.coverage), [points]);
  const meets = sel.precision >= target;

  return (
    <div className="flex flex-col gap-3">
      <div
        className="h-[220px] cursor-crosshair"
        role="img"
        aria-label="Risk (1 − precision) against coverage as the confidence threshold τ changes. Use the slider to move τ."
        onClick={(e) => {
          // Map the click to coverage over the plot area (y-axis 40px on the left, 12px right margin).
          const r = e.currentTarget.getBoundingClientRect();
          const cov = (e.clientX - r.left - PLOT_LEFT) / (r.width - PLOT_LEFT - PLOT_RIGHT);
          if (cov < -0.02 || cov > 1.02) return;
          let best = 0;
          points.forEach((p, j) => {
            if (Math.abs(p.coverage - cov) < Math.abs(points[best].coverage - cov)) best = j;
          });
          setI(best);
        }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={byCoverage}
            margin={{ top: 8, right: PLOT_RIGHT, bottom: 16, left: 0 }}
          >
            <CartesianGrid stroke="var(--grid)" />
            <XAxis
              dataKey="coverage"
              type="number"
              domain={[0, 1]}
              ticks={[0, 0.25, 0.5, 0.75, 1]}
              tickFormatter={(v: number) => pct(v, 0)}
              tick={AXIS.tick}
              stroke={AXIS.stroke}
              tickLine={false}
              label={{ value: "Coverage (share of records kept)", position: "insideBottom", offset: -10, fill: "var(--muted-foreground)", fontSize: 12 }}
            />
            <YAxis dataKey="risk" domain={[0, "auto"]} tickFormatter={(v: number) => pct(v, 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={PLOT_LEFT} />
            <ReferenceLine y={1 - target} stroke="var(--primary)" strokeDasharray="4 3" label={{ value: `risk at precision ${num(target, 2)}`, position: "insideTopRight", fill: "var(--accent-ink)", fontSize: 11 }} />
            <Tooltip
              isAnimationActive={false}
              cursor={{ stroke: "var(--border-strong)" }}
              content={({ active, payload }) => {
                const p = (payload?.[0] as { payload?: (typeof points)[number] } | undefined)?.payload;
                if (!active || !p) return null;
                return (
                  <TooltipCard title={`τ = ${num(p.tau, 3)}`}>
                    <TooltipRow label="Coverage" value={pct(p.coverage, 1)} />
                    <TooltipRow label="Precision" value={num(p.precision, 3)} />
                    <div className="mt-1 text-[11px] text-subtle">Click to select</div>
                  </TooltipCard>
                );
              }}
            />
            <Line dataKey="risk" stroke="var(--series-news)" strokeWidth={2} dot={false} isAnimationActive={false} />
            <ReferenceDot x={sel.coverage} y={sel.risk} r={6} fill="var(--series-news)" stroke="var(--surface-1)" strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="grid grid-cols-1 items-center gap-3 sm:grid-cols-[1fr_auto]">
        <label className="flex items-center gap-3 text-dense">
          <span className="w-14 shrink-0 text-muted-foreground">τ</span>
          <input
            type="range"
            min={0}
            max={points.length - 1}
            step={1}
            value={i}
            onChange={(e) => setI(Number(e.target.value))}
            aria-valuetext={`τ ${num(sel.tau, 3)}, coverage ${pct(sel.coverage, 1)}, precision ${num(sel.precision, 3)}`}
            className="w-full accent-[var(--primary)]"
          />
        </label>
        <button type="button" onClick={() => setI(start)} className="justify-self-start text-[12px] font-medium text-link hover:underline sm:justify-self-end" disabled={i === start}>
          Reset to configured τ = {num(configured, 2)}
        </button>
      </div>
      <dl className="grid grid-cols-2 gap-3 rounded-md border border-border bg-surface-2/50 p-3 sm:grid-cols-4" aria-live="polite">
        {[
          ["τ", num(sel.tau, 3)],
          ["Coverage", pct(sel.coverage, 1)],
          ["Precision, G6 only", num(sel.precision, 3)],
          ["Risk", pct(sel.risk, 1)],
        ].map(([k, v]) => (
          <div key={k}>
            <dt className="text-caption text-muted-foreground">{k}</dt>
            <dd className="num text-[15px] font-semibold text-foreground">{v}</dd>
          </div>
        ))}
      </dl>
      <p className="text-caption text-muted-foreground">
        {meets
          ? `With the confidence gate alone at τ = ${num(sel.tau, 3)}, precision reaches ${num(target, 2)} while keeping ${pct(sel.coverage, 0)} of records.`
          : `With the confidence gate alone at τ = ${num(sel.tau, 3)}, precision is below ${num(target, 2)}; a higher τ trades coverage for precision.`}{" "}
        Point estimates; the gauge below carries the CI for the full PASS route at the configured τ.
      </p>
    </div>
  );
}

/** Monthly route mix as stacked columns (counts), with a 2px surface gap between segments. */
export function MonthlyRoutes({ monthly }: { monthly: NlpQualityResult["routes"]["monthly"] }) {
  return (
    <div className="h-[200px]" role="img" aria-label="Records per month by route. Use the table view for values.">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={monthly} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="month" tickFormatter={(m: string) => monthShort(m)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} interval="preserveStartEnd" minTickGap={24} tickMargin={6} />
          <YAxis tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} />
          <Tooltip
            isAnimationActive={false}
            cursor={{ fill: "var(--surface-2)" }}
            content={({ active, payload }) => {
              const p = (payload?.[0] as { payload?: (typeof monthly)[number] } | undefined)?.payload;
              if (!active || !p) return null;
              const n = p.PASS + p.REVIEW + p.REJECT;
              return (
                <TooltipCard title={monthShort(p.month)}>
                  {(["PASS", "REVIEW", "REJECT"] as const).map((k) => (
                    <TooltipRow key={k} label={k} value={`${int(p[k])} (${pct(n ? p[k] / n : 0, 0)})`} />
                  ))}
                </TooltipCard>
              );
            }}
          />
          {(["PASS", "REVIEW", "REJECT"] as const).map((k, idx) => (
            <Bar key={k} dataKey={k} stackId="r" fill={ROUTE_COLORS[k]} stroke="var(--surface-1)" strokeWidth={idx === 2 ? 0 : 1} radius={idx === 2 ? [3, 3, 0, 0] : 0} isAnimationActive={false} maxBarSize={18} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
