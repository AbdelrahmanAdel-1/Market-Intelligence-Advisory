import Link from "next/link";
import { Check, Clock, Sparkles, TriangleAlert } from "lucide-react";
import type { AblationArm, NewsValue } from "@/lib/data/schemas";
import { DASH, int, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ForestRow, ForestScale } from "./parts";

const HORIZON: Record<number, string> = { 1: "Next session", 5: "Next 5 sessions", 20: "Next 20 sessions" };

/** The LLM-event version of the residual test, grouped by outcome window. */
export function LlmResidualTable({ rows }: { rows: NewsValue["llmResidual"] }) {
  const tests = [...new Set(rows.map((r) => r.test))];
  const horizons = [...new Set(rows.map((r) => r.sessions))].sort((a, b) => a - b);
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="LLM event features against the model's errors">
      <table className="w-full min-w-[760px] border-collapse text-body">
        <thead className="border-b border-border text-left text-caption text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Outcome window</th>
            {tests.map((t) => <th key={t} scope="col" className="px-3 py-2 font-medium">{t}<ForestScale /></th>)}
          </tr>
        </thead>
        <tbody>
          {horizons.map((h) => (
            <tr key={h} className="border-b border-border last:border-0">
              <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">{HORIZON[h] ?? `${h} sessions`}</th>
              {tests.map((t) => {
                const r = rows.find((x) => x.sessions === h && x.test === t);
                return <td key={t} className="px-3 py-2.5">{r ? <ForestRow value={r} label={`${HORIZON[h]}, ${t}`} /> : DASH}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One ablation run: the price model (M0) against versions with sentiment features added. */
export function AblationRun({ run }: { run: NewsValue["ablation"]["runs"][number] }) {
  const finals = new Map(run.finalTest.map((a) => [a.arm, a]));
  const chosenIsBase = run.chosen === "M0";
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-dense font-semibold text-foreground">{run.label}</h3>
        <span className={cn("inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-[12px] font-medium", chosenIsBase ? "border-border text-text-2" : "border-[var(--series-news)] text-foreground")}>
          {chosenIsBase ? "Kept the price model" : <><Check className="size-3.5" aria-hidden /> Adopted {run.chosen}</>}
        </span>
      </div>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${run.label}: ablation results`}>
        <table className="w-full min-w-[720px] border-collapse text-body">
          <thead className="border-b border-border text-left text-caption text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">Version</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Score, development</th>
              <th scope="col" className="px-3 py-2 font-medium">Gain over the price model, development<ForestScale span={0.03} left="worse" right="better" /></th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Score, unseen test</th>
            </tr>
          </thead>
          <tbody>
            {run.development.map((a) => <ArmRow key={a.arm} arm={a} final={finals.get(a.arm)} passing={run.passing.includes(a.arm)} chosen={a.arm === run.chosen} />)}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ArmRow({ arm, final, passing, chosen }: { arm: AblationArm; final: AblationArm | undefined; passing: boolean; chosen: boolean }) {
  const base = arm.arm === "M0";
  return (
    <tr className={cn("border-b border-border last:border-0", chosen && "bg-surface-2")}>
      <th scope="row" className="px-3 py-2 text-left font-normal">
        <span className="num font-semibold text-foreground">{arm.arm}</span>
        <span className="ml-2 text-dense text-muted-foreground">{base ? "Prices only" : arm.arm.startsWith("M") ? `+ ${arm.added}` : arm.added}</span>
        {passing && <span className="ml-2 inline-flex items-center gap-0.5 text-[12px] font-medium text-foreground"><Check className="size-3.5" aria-hidden /> passed the rule</span>}
      </th>
      <td className="num px-3 py-2 text-right text-foreground">{num(arm.ndcgAt3, 3)}</td>
      <td className="px-3 py-2">{base ? <span className="text-caption text-muted-foreground">the baseline</span> : <ForestRow value={arm} span={0.03} unit="NDCG@3" format={(v) => num(v, 3, true)} label={`${arm.arm} gain`} />}</td>
      <td className="num px-3 py-2 text-right">
        <span className="text-foreground">{final ? num(final.ndcgAt3, 3) : DASH}</span>
        {final && !base && final.difference != null && <span className="block text-caption text-muted-foreground">{num(final.difference, 3, true)} vs prices only</span>}
      </td>
    </tr>
  );
}

const FLAG = {
  negative: { label: "Negative news", icon: TriangleAlert, tone: "text-[var(--div-neg)]" },
  pending: { label: "Pending events*", icon: Clock, tone: "text-warn" },
  positive: { label: "Strong positive events*", icon: Sparkles, tone: "text-[var(--div-pos)]" },
} as const;

export function FlagChip({ kind }: { kind: keyof typeof FLAG }) {
  const { label, icon: Icon, tone } = FLAG[kind];
  return (
    <span className="inline-flex items-center gap-1 rounded-sm border border-border px-1.5 py-0.5 text-[12px] font-medium text-foreground">
      <Icon className={cn("size-3.5", tone)} aria-hidden />
      {label}
    </span>
  );
}

/** The latest window: each company's volatility rank with any news flag raised beside it. */
export function ScreeningTable({ screening }: { screening: NewsValue["screening"] }) {
  const rows = [...screening.rows].sort((a, b) => a.rank - b.rank);
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Risk and opportunity screen">
      <table className="w-full min-w-[820px] border-collapse text-body">
        <thead className="border-b border-border text-left text-caption text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Volatility rank</th>
            <th scope="col" className="px-3 py-2 font-medium">Company</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Articles</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Negative share</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Pending*</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Strong positive*</th>
            <th scope="col" className="px-3 py-2 font-medium">Flags raised</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const flags = [r.flagNegative && "negative", r.flagPending && "pending", r.flagPositive && "positive"].filter(Boolean) as (keyof typeof FLAG)[];
            return (
              <tr key={r.ticker} className="border-b border-border last:border-0">
                <td className="num px-3 py-2 text-muted-foreground">#{r.rank}</td>
                <td className="px-3 py-2"><Link href={`/news-analysis/${r.ticker}`} className="num font-semibold text-link hover:underline">{r.ticker}</Link></td>
                <td className="num px-3 py-2 text-right">{r.articles ? int(r.articles) : DASH}</td>
                <td className="num px-3 py-2 text-right">{r.negativeShare == null ? DASH : pct(r.negativeShare, 0)}</td>
                <td className="num px-3 py-2 text-right">{int(r.pendingEvents)}</td>
                <td className="num px-3 py-2 text-right">{int(r.positiveStrong)}</td>
                <td className="px-3 py-2">
                  {flags.length ? <span className="flex flex-wrap gap-1.5">{flags.map((f) => <FlagChip key={f} kind={f} />)}</span> : <span className="text-caption text-muted-foreground">none</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
