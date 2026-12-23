"use client";

import { useState } from "react";
import Link from "next/link";
import { BellRing, FileCheck2, Plus, Trash2, TrendingDown, ArrowUpDown } from "lucide-react";
import { ProvenanceTag } from "@/components/data/provenance";
import { EmptyState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import type { Provenance, WatchSummaries, WatchSummary } from "@/lib/data/schemas";
import { date, num, rankDelta } from "@/lib/format";
import { newId, useAlerts, useWatchlists, type AlertKind, type AlertRule, type Watchlist } from "@/lib/local-store";
import { cn } from "@/lib/utils";
import { rankChange } from "./watchlists-view";

const KINDS: Record<AlertKind, { label: string; icon: typeof BellRing; unit?: string; min?: number; step?: number; defaultThreshold: number }> = {
  "rank-move": { label: "Rank moves", icon: ArrowUpDown, unit: "places or more", min: 1, step: 1, defaultThreshold: 30 },
  "negative-shock": { label: "Negative sentiment shock", icon: TrendingDown, unit: "below −", min: 0.05, step: 0.05, defaultThreshold: 0.8 },
  "new-pass": { label: "New PASS article", icon: FileCheck2, defaultThreshold: 0 },
};

function sentence(rule: AlertRule): string {
  if (rule.kind === "rank-move") return `Rank moves ${rule.threshold} or more places between rebalances`;
  if (rule.kind === "negative-shock") return `Sentiment shock falls below −${num(rule.threshold, 2)}`;
  return "A new PASS article arrives";
}

function scopeLabel(scope: string, lists: Watchlist[]): string {
  if (scope === "all") return "All EGX100 members";
  return lists.find((l) => l.id === scope)?.name ?? "A deleted watchlist";
}

/** Companies the rule would have matched at the as-of rebalance (illustrative data). */
function matches(rule: AlertRule, rows: WatchSummary[], lists: Watchlist[]): { ticker: string; detail: string }[] {
  const scoped = rule.scope === "all" ? rows.filter((r) => r.rank != null) : rows.filter((r) => lists.find((l) => l.id === rule.scope)?.tickers.includes(r.ticker));
  if (rule.kind === "rank-move")
    return scoped
      .filter((r) => Math.abs(rankChange(r) ?? 0) >= rule.threshold)
      .sort((a, b) => Math.abs(rankChange(b)!) - Math.abs(rankChange(a)!))
      .map((r) => ({ ticker: r.ticker, detail: rankDelta(rankChange(r)) }));
  if (rule.kind === "negative-shock")
    return scoped
      .filter((r) => r.sentShock != null && r.sentShock <= -rule.threshold)
      .sort((a, b) => a.sentShock! - b.sentShock!)
      .map((r) => ({ ticker: r.ticker, detail: num(r.sentShock, 2, true) }));
  return scoped.filter((r) => r.passSincePrev > 0).sort((a, b) => b.passSincePrev - a.passSincePrev).map((r) => ({ ticker: r.ticker, detail: `${r.passSincePrev}` }));
}

const PREVIEW_PROVENANCE: Provenance = { kind: "illustrative", note: "Matches use generated ranks, PASS routing and sentiment shocks. Rules are not evaluated on live data in this demo.", sources: [] };

const fieldCls = "h-8 rounded-md border border-border bg-surface-1 px-2.5 text-[13px] text-foreground";

export function AlertsView({ summaries }: { summaries: WatchSummaries }) {
  const [rules, setRules] = useAlerts();
  const { lists } = useWatchlists();
  const update = (id: string, patch: Partial<AlertRule>) => setRules(rules.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  return (
    <div className="grid grid-cols-12 gap-6">
      <section aria-labelledby="rules-title" className="col-span-12 grid content-start gap-4 xl:col-span-8">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="rules-title" className="text-[15px] leading-6 font-semibold text-foreground">
            Rules <span className="num font-normal text-muted-foreground">({rules.length})</span>
          </h2>
          <span className="text-caption text-muted-foreground">
            Previews use the {date(summaries.asOf)} rebalance{summaries.prevAsOf ? `, compared with ${date(summaries.prevAsOf)}` : ""}.
          </span>
        </div>
        {rules.length === 0 && (
          <div className="rounded-lg border border-border bg-surface-1">
            <EmptyState icon={BellRing} title="No alert rules yet">
              Create one with the form. Rules can watch every EGX100 member or one of your watchlists.
            </EmptyState>
          </div>
        )}
        {rules.map((rule) => {
          const K = KINDS[rule.kind];
          const hits = matches(rule, summaries.rows, lists);
          return (
            <article key={rule.id} aria-label={sentence(rule)} className={cn("rounded-lg border border-border bg-surface-1", !rule.enabled && "opacity-70")}>
              <div className="flex flex-wrap items-start gap-x-4 gap-y-3 p-5 pb-4">
                <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-md border border-border bg-surface-2 text-accent-ink">
                  <K.icon className="size-4" />
                </span>
                <div className="min-w-[min(100%,16rem)] flex-1">
                  <h3 className="text-body font-semibold text-foreground">{sentence(rule)}</h3>
                  <p className="text-dense text-muted-foreground">In {scopeLabel(rule.scope, lists)}</p>
                </div>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-dense text-text-2">
                  <label className="flex items-center gap-2">
                    <Checkbox checked={rule.channels.inApp} onCheckedChange={(v) => update(rule.id, { channels: { ...rule.channels, inApp: v === true } })} />
                    In-app
                  </label>
                  <label className="flex items-center gap-2">
                    <Checkbox checked={rule.channels.email} onCheckedChange={(v) => update(rule.id, { channels: { ...rule.channels, email: v === true } })} />
                    Email
                  </label>
                  <label className="flex items-center gap-2 border-l border-border pl-4">
                    <Switch checked={rule.enabled} onCheckedChange={(v) => update(rule.id, { enabled: v })} aria-label={`${rule.enabled ? "Pause" : "Resume"}: ${sentence(rule)}`} />
                    {rule.enabled ? "On" : "Paused"}
                  </label>
                  <Button variant="ghost" size="icon-sm" aria-label={`Delete rule: ${sentence(rule)}`} title="Delete rule" onClick={() => setRules(rules.filter((r) => r.id !== rule.id))}>
                    <Trash2 className="size-4" />
                  </Button>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border px-5 py-3 text-dense">
                <span className="text-muted-foreground">
                  {hits.length === 0 ? "Would not have fired at this rebalance." : `Would have fired for ${hits.length} ${hits.length === 1 ? "company" : "companies"}:`}
                </span>
                {hits.slice(0, 6).map((h) => (
                  <Link key={h.ticker} href={`/companies/${h.ticker}`} className="num inline-flex h-6 items-center gap-1.5 rounded-sm border border-border px-1.5 text-[12px] hover:border-border-strong">
                    <span className="font-semibold text-foreground">{h.ticker}</span>
                    <span className="text-muted-foreground">{h.detail}</span>
                  </Link>
                ))}
                {hits.length > 6 && <span className="num text-[12px] text-muted-foreground">and {hits.length - 6} more</span>}
                <ProvenanceTag provenance={PREVIEW_PROVENANCE} compact className="ml-auto" />
              </div>
            </article>
          );
        })}
      </section>

      <aside className="col-span-12 grid content-start gap-4 xl:col-span-4">
        <NewRule lists={lists} onCreate={(r) => setRules([...rules, r])} />
        <p className="text-caption text-muted-foreground">
          Rules are stored in this browser only, per workspace. They are not evaluated on live data in this demo, and email delivery is not connected.
        </p>
      </aside>
    </div>
  );
}

function NewRule({ lists, onCreate }: { lists: Watchlist[]; onCreate: (rule: AlertRule) => void }) {
  const [kind, setKind] = useState<AlertKind>("rank-move");
  const [threshold, setThreshold] = useState(String(KINDS["rank-move"].defaultThreshold));
  const [scope, setScope] = useState("all");
  const [inApp, setInApp] = useState(true);
  const [email, setEmail] = useState(false);
  const K = KINDS[kind];
  const value = Number(threshold);
  const valid = kind === "new-pass" || (Number.isFinite(value) && value >= (K.min ?? 0) && (kind !== "negative-shock" || value <= 2));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    onCreate({ id: newId(), kind, threshold: kind === "new-pass" ? 0 : kind === "rank-move" ? Math.round(value) : value, scope, channels: { inApp, email }, enabled: true });
  };

  return (
    <form onSubmit={submit} aria-labelledby="new-rule-title" className="rounded-lg border border-border bg-surface-1 p-5">
      <h2 id="new-rule-title" className="text-[15px] leading-6 font-semibold text-foreground">
        New rule
      </h2>
      <div className="mt-4 grid gap-4">
        <div className="grid gap-1.5">
          <label htmlFor="rule-kind" className="text-caption font-medium text-muted-foreground">
            When
          </label>
          <select
            id="rule-kind"
            value={kind}
            onChange={(e) => {
              const k = e.target.value as AlertKind;
              setKind(k);
              setThreshold(String(KINDS[k].defaultThreshold));
            }}
            className={fieldCls}
          >
            {(Object.keys(KINDS) as AlertKind[]).map((k) => (
              <option key={k} value={k}>
                {KINDS[k].label}
              </option>
            ))}
          </select>
        </div>
        {kind !== "new-pass" && (
          <div className="grid gap-1.5">
            <label htmlFor="rule-threshold" className="text-caption font-medium text-muted-foreground">
              {kind === "rank-move" ? "By at least (places)" : "Shock below"}
            </label>
            <span className="flex items-center gap-1.5">
              {kind === "negative-shock" && (
                <span aria-hidden className="num text-body text-text-2">
                  −
                </span>
              )}
              <Input
                id="rule-threshold"
                type="number"
                inputMode="decimal"
                min={K.min}
                max={kind === "negative-shock" ? 2 : undefined}
                step={K.step}
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
                aria-invalid={!valid}
                aria-describedby={kind === "negative-shock" ? "rule-threshold-hint" : undefined}
                className="h-8 w-32"
              />
            </span>
            {kind === "negative-shock" && (
              <span id="rule-threshold-hint" className="text-caption text-muted-foreground">
                A shock is the latest sentiment against its recent average; fires at or below minus this value.
              </span>
            )}
            {!valid && (
              <span className="text-caption text-neg" role="alert">
                {kind === "rank-move" ? "Enter a whole number of 1 or more." : "Enter a value between 0.05 and 2."}
              </span>
            )}
          </div>
        )}
        <div className="grid gap-1.5">
          <label htmlFor="rule-scope" className="text-caption font-medium text-muted-foreground">
            For
          </label>
          <select id="rule-scope" value={scope} onChange={(e) => setScope(e.target.value)} className={fieldCls}>
            <option value="all">All EGX100 members</option>
            {lists.map((l) => (
              <option key={l.id} value={l.id}>
                Watchlist: {l.name}
              </option>
            ))}
          </select>
        </div>
        <fieldset className="grid gap-2">
          <legend className="mb-1.5 text-caption font-medium text-muted-foreground">Notify by</legend>
          <label className="flex items-center gap-2 text-dense text-text-2">
            <Checkbox checked={inApp} onCheckedChange={(v) => setInApp(v === true)} /> In-app
          </label>
          <label className="flex items-center gap-2 text-dense text-text-2">
            <Checkbox checked={email} onCheckedChange={(v) => setEmail(v === true)} /> Email
          </label>
        </fieldset>
        <Button type="submit" disabled={!valid || (!inApp && !email)} className="justify-self-start">
          <Plus className="size-4" aria-hidden /> Add rule
        </Button>
        {!inApp && !email && <span className="text-caption text-muted-foreground">Choose at least one channel.</span>}
      </div>
    </form>
  );
}
