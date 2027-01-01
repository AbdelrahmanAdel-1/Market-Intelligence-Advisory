"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowUpDown, BellRing, FileText, Plus, ShieldAlert, Trash2, TrendingDown, type LucideIcon } from "lucide-react";
import { EmptyState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import type { PocDaily } from "@/lib/data/schemas";
import { int, session } from "@/lib/format";
import { listName, newId, useAlerts, useWatchlists, type AlertKind, type AlertRule, type Watchlist } from "@/lib/local-store";
import { MODELS, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { KIND_TEXT, hitsFor, sentence, type AlertHit } from "@/lib/watch";
import { bi } from "@/lib/bi";
import { tradingDays } from "@/i18n/data-ar";

const KINDS: Record<AlertKind, { icon: LucideIcon; min?: number; max?: number; step?: number; defaultThreshold: number }> = {
  "high-risk": { icon: ShieldAlert, defaultThreshold: 0 },
  "rank-move": { icon: ArrowUpDown, min: 1, max: 14, step: 1, defaultThreshold: 4 },
  "negative-news": { icon: TrendingDown, min: 0.05, max: 1, step: 0.05, defaultThreshold: 0.5 },
  "new-article": { icon: FileText, defaultThreshold: 0 },
};

const HISTORY_PAGE = 12;
const fieldCls = "h-8 rounded-md border border-border bg-surface-1 px-2.5 text-[13px] text-foreground";

function scopeLabel(scope: string, lists: Watchlist[]): string {
  if (scope === "all") return bi("All 15 companies", "كل الشركات الخمس عشرة");
  const list = lists.find((l) => l.id === scope);
  return list ? bi(`Watchlist: ${listName(list)}`, `قائمة المتابعة: ${listName(list)}`) : bi("A deleted watchlist", "قائمة متابعة محذوفة");
}

function scopeTickers(scope: string, lists: Watchlist[], daily: PocDaily): Set<string> {
  if (scope === "all") return new Set(daily.companies.map((c) => c.ticker));
  return new Set(lists.find((l) => l.id === scope)?.tickers ?? []);
}

export function AlertsView({ daily, model }: { daily: PocDaily; model: ModelKey }) {
  const [rules, setRules] = useAlerts();
  const { lists } = useWatchlists();
  const update = (id: string, patch: Partial<AlertRule>) => setRules(rules.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  const hits = useMemo(() => new Map(rules.map((r) => [r.id, hitsFor(r, daily, scopeTickers(r.scope, lists, daily))])), [rules, lists, daily]);
  const last = daily.dates.at(-1)!;

  return (
    <div className="grid grid-cols-12 gap-6">
      <div className="col-span-12 grid content-start gap-6 main-xl:col-span-8">
        <section aria-labelledby="rules-title" className="grid content-start gap-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="rules-title" className="text-[15px] leading-6 font-semibold text-foreground">
              {bi("Your rules", "قواعدك")} <span className="num font-normal text-muted-foreground">({rules.length})</span>
            </h2>
            <span className="text-caption text-muted-foreground">{bi(`Checked on every trading day from ${session(daily.dates[0])} to ${session(last)}. Volatility rules use ${MODELS[model].name}, on consecutive trading days that both have a prediction.`, `تُفحص في كل يوم تداول من ${session(daily.dates[0])} إلى ${session(last)}. قواعد التذبذب تستخدم ${MODELS[model].name}، في يومي تداول متتاليين لكل منهما توقع.`)}</span>
          </div>
          {rules.length === 0 && (
            <div className="rounded-lg border border-border bg-surface-1">
              <EmptyState icon={BellRing} title={bi("No alert rules yet", "لا قواعد تنبيه بعد")}>{bi("Create one with the form. A rule can watch all 15 companies or one of your watchlists.", "أنشئ قاعدة بالنموذج. يمكن أن تراقب القاعدة كل الشركات الخمس عشرة أو إحدى قوائم متابعتك.")}</EmptyState>
            </div>
          )}
          {rules.map((rule) => {
            const K = KINDS[rule.kind];
            const h = hits.get(rule.id) ?? [];
            const sessions = new Set(h.map((x) => x.date)).size;
            const latest = h.length ? h.filter((x) => x.date === h[0].date) : [];
            return (
              <article key={rule.id} aria-label={sentence(rule)} className={cn("rounded-lg border border-border bg-surface-1", !rule.enabled && "opacity-70")}>
                <div className="flex flex-wrap items-start gap-x-4 gap-y-3 p-4">
                  <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-md border border-border bg-surface-2 text-accent-ink"><K.icon className="size-4" /></span>
                  <div className="min-w-[min(100%,16rem)] flex-1">
                    <h3 className="text-body font-semibold text-foreground">{sentence(rule)}</h3>
                    <p className="text-dense text-muted-foreground">{scopeLabel(rule.scope, lists)}</p>
                  </div>
                  <div className="flex items-center gap-3 text-dense text-text-2">
                    <label className="flex items-center gap-2">
                      <Switch checked={rule.enabled} onCheckedChange={(v) => update(rule.id, { enabled: v })} aria-label={`${rule.enabled ? bi("Pause", "إيقاف مؤقت") : bi("Resume", "استئناف")}: ${sentence(rule)}`} />
                      {rule.enabled ? bi("On", "مفعّلة") : bi("Paused", "متوقفة")}
                    </label>
                    <Button variant="ghost" size="icon-sm" aria-label={bi(`Delete rule: ${sentence(rule)}`, `احذف القاعدة: ${sentence(rule)}`)} title={bi("Delete rule", "حذف القاعدة")}
                      onClick={() => window.confirm(bi(`Delete the rule “${sentence(rule)}”?`, `حذف القاعدة «${sentence(rule)}»؟`)) && setRules(rules.filter((r) => r.id !== rule.id))}>
                      <Trash2 className="size-4" />
                    </Button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border px-4 py-2.5 text-dense">
                  {h.length === 0 ? (
                    <span className="text-muted-foreground">{bi("Would not have fired during the study year.", "لم تكن لتنطلق خلال سنة الدراسة.")}</span>
                  ) : (
                    <>
                      <span className="text-muted-foreground">
                        {bi(`Fired on ${int(sessions)} ${sessions === 1 ? "trading day" : "trading days"}. Latest, ${session(h[0].date)}:`, `انطلقت في ${tradingDays(int(sessions))}. آخرها ${session(h[0].date)}:`)}
                      </span>
                      {latest.slice(0, 5).map((x) => <HitChip key={x.ticker} hit={x} />)}
                      {latest.length > 5 && <span className="num text-[12px] text-muted-foreground">{bi(`and ${latest.length - 5} more`, `و${latest.length - 5} غيرها`)}</span>}
                    </>
                  )}
                </div>
              </article>
            );
          })}
        </section>

        <History rules={rules.filter((r) => r.enabled)} hits={hits} />
      </div>

      <aside className="col-span-12 grid content-start gap-4 main-xl:col-span-4">
        <NewRule lists={lists} onCreate={(r) => setRules([...rules, r])} />
        <p className="text-caption text-muted-foreground">
          {bi("Rules are stored in this browser only. The app replays them on the study year; it does not watch the market live or send emails.", "تُحفظ القواعد في هذا المتصفح فقط. يعيد التطبيق تشغيلها على سنة الدراسة؛ ولا يراقب السوق مباشرة ولا يرسل رسائل بريد.")}
        </p>
      </aside>
    </div>
  );
}

function HitChip({ hit }: { hit: AlertHit }) {
  return (
    <Link href={`/companies/${hit.ticker}`} className="num inline-flex h-6 items-center justify-center gap-1.5 rounded-sm border border-border px-1.5 text-[12px] hover:border-border-strong">
      <span className="font-semibold text-foreground">{hit.ticker}</span>
      <span className="text-muted-foreground">{hit.detail}</span>
    </Link>
  );
}

/** Every firing of the active rules, newest session first, a page of sessions at a time. */
function History({ rules, hits }: { rules: AlertRule[]; hits: Map<string, AlertHit[]> }) {
  const [shown, setShown] = useState(HISTORY_PAGE);
  const names = new Map(rules.map((r) => [r.id, sentence(r)]));
  const bySession = new Map<string, AlertHit[]>();
  for (const r of rules) for (const h of hits.get(r.id) ?? []) bySession.set(h.date, [...(bySession.get(h.date) ?? []), h]);
  const sessions = [...bySession.keys()].sort().reverse();
  return (
    <section aria-labelledby="history-title" className="rounded-lg border border-border bg-surface-1">
      <header className="px-5 pt-4">
        <h2 id="history-title" className="text-[15px] leading-6 font-semibold text-foreground">{bi("Alert history", "سجل التنبيهات")}</h2>
        <p className="mt-0.5 text-dense text-muted-foreground">{bi("What your active rules would have flagged, day by day, newest first.", "ما كانت قواعدك المفعّلة ستنبّه إليه، يومًا بيوم، الأحدث أولًا.")}</p>
      </header>
      <div className="p-5 pt-3">
        {sessions.length === 0 ? (
          <p className="text-dense text-muted-foreground">{rules.length ? bi("None of your active rules would have fired.", "لم تكن أي من قواعدك المفعّلة لتنطلق.") : bi("Turn on a rule to see its history.", "فعّل قاعدة لترى سجلها.")}</p>
        ) : (
          <>
            <ol className="divide-y divide-border/60">
              {sessions.slice(0, shown).map((d) => (
                <li key={d} className="grid gap-2 py-3 first:pt-0 main-sm:grid-cols-[150px_1fr]">
                  <span className="num text-dense font-medium text-foreground">{session(d)}</span>
                  <ul className="grid gap-1.5">
                    {rules.map((r) => {
                      const own = bySession.get(d)!.filter((h) => h.ruleId === r.id);
                      if (!own.length) return null;
                      return (
                        <li key={r.id} className="flex flex-wrap items-center gap-1.5 text-dense">
                          <span className="me-1 text-muted-foreground">{names.get(r.id)}</span>
                          {own.map((h) => <HitChip key={h.ticker} hit={h} />)}
                        </li>
                      );
                    })}
                  </ul>
                </li>
              ))}
            </ol>
            <div className="mt-3 flex flex-wrap items-center gap-3 text-caption text-muted-foreground">
              <span>{bi(`Showing ${int(Math.min(shown, sessions.length))} of ${int(sessions.length)} trading days with alerts.`, `عرض ${int(Math.min(shown, sessions.length))} من ${int(sessions.length)} يوم تداول فيه تنبيهات.`)}</span>
              {shown < sessions.length && <Button variant="outline" size="sm" onClick={() => setShown(shown + HISTORY_PAGE)}>{bi("Show more", "اعرض المزيد")}</Button>}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function NewRule({ lists, onCreate }: { lists: Watchlist[]; onCreate: (rule: AlertRule) => void }) {
  const [kind, setKind] = useState<AlertKind>("high-risk");
  const [threshold, setThreshold] = useState(String(KINDS["high-risk"].defaultThreshold));
  const [scope, setScope] = useState("all");
  const K = KINDS[kind];
  const needsValue = K.min != null;
  const value = Number(threshold);
  // Our own check decides (noValidate): the browser's step message would be English in Arabic mode (bug hunt round 2).
  const valid = !needsValue || (Number.isFinite(value) && value >= K.min! && value <= K.max! && (kind !== "rank-move" || Number.isInteger(value)));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    onCreate({ id: newId(), kind, threshold: !needsValue ? 0 : kind === "rank-move" ? Math.round(value) : value, scope, enabled: true });
  };

  return (
    <form onSubmit={submit} noValidate aria-labelledby="new-rule-title" className="rounded-lg border border-border bg-surface-1 p-5">
      <h2 id="new-rule-title" className="text-[15px] leading-6 font-semibold text-foreground">{bi("New rule", "قاعدة جديدة")}</h2>
      <div className="mt-4 grid gap-4">
        <div className="grid gap-1.5">
          <label htmlFor="rule-kind" className="text-caption font-medium text-muted-foreground">{bi("Alert me when", "نبّهني عندما")}</label>
          <select id="rule-kind" value={kind} onChange={(e) => { const k = e.target.value as AlertKind; setKind(k); setThreshold(String(KINDS[k].defaultThreshold)); }} className={fieldCls}>
            {(Object.keys(KINDS) as AlertKind[]).map((k) => <option key={k} value={k}>{KIND_TEXT[k].label}</option>)}
          </select>
          <span className="text-caption text-muted-foreground">{KIND_TEXT[kind].hint}</span>
        </div>
        {needsValue && (
          <div className="grid gap-1.5">
            <label htmlFor="rule-threshold" className="text-caption font-medium text-muted-foreground">{kind === "rank-move" ? bi("By at least (places)", "بمقدار لا يقل عن (مراكز)") : bi("Tone at or below", "النبرة عند أو أقل من")}</label>
            <span className="flex items-center gap-1.5" dir="ltr">
              {kind === "negative-news" && <span aria-hidden className="num text-body text-text-2">−</span>}
              <Input id="rule-threshold" type="number" inputMode="decimal" min={K.min} max={K.max} step={K.step} value={threshold} onChange={(e) => setThreshold(e.target.value)} aria-invalid={!valid} className="h-8 w-32" />
            </span>
            {!valid && (
              <span className="text-caption text-neg" role="alert">
                {kind === "rank-move" ? bi("Enter a whole number from 1 to 14.", "أدخل عددًا صحيحًا من 1 إلى 14.") : bi("Enter a value from 0.05 to 1.", "أدخل قيمة من 0.05 إلى 1.")}
              </span>
            )}
          </div>
        )}
        <div className="grid gap-1.5">
          <label htmlFor="rule-scope" className="text-caption font-medium text-muted-foreground">{bi("For", "على")}</label>
          <select id="rule-scope" value={scope} onChange={(e) => setScope(e.target.value)} className={fieldCls}>
            <option value="all">{bi("All 15 companies", "كل الشركات الخمس عشرة")}</option>
            {lists.map((l) => <option key={l.id} value={l.id}>{bi(`Watchlist: ${listName(l)}`, `قائمة المتابعة: ${listName(l)}`)}</option>)}
          </select>
        </div>
        <Button type="submit" disabled={!valid} className="justify-self-start">
          <Plus className="size-4" aria-hidden /> {bi("Add rule", "أضف القاعدة")}
        </Button>
      </div>
    </form>
  );
}
