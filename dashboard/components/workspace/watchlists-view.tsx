"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowDown, ArrowUp, ListPlus, Minus, Pencil, Plus, Star, Trash2, X } from "lucide-react";
import { Change, ToneTag } from "@/components/company/poc-parts";
import { EmptyState } from "@/components/data/states";
import { Sparkline } from "@/components/overview/kpi";
import { RiskLightTag } from "@/components/risk-ranking/risk-light";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { PocDaily, RiskLight } from "@/lib/data/schemas";
import { DASH, num, session } from "@/lib/format";
import { newId, toggleTicker, useSelectedWatchlist, useWatchlists } from "@/lib/local-store";
import { MODELS, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { HIGH_RISK_PLACES, riskierBy, rowAt, type WatchRow } from "@/lib/watch";

const TONE_CUT = 0.2;

export function lightOf(rank: number | null, companies = 15): RiskLight | null {
  if (rank == null) return null;
  return (["red", "yellow", "green"] as const)[Math.min(2, Math.floor(((rank - 1) * 3) / companies))];
}

export function toneOf(net: number): "positive" | "neutral" | "negative" {
  return net >= TONE_CUT ? "positive" : net <= -TONE_CUT ? "negative" : "neutral";
}

export function WatchlistsView({ daily, index, model }: { daily: PocDaily; index: number; model: ModelKey }) {
  const { lists, setLists } = useWatchlists();
  const [selected, setSelected] = useSelectedWatchlist();
  const [mode, setMode] = useState<"idle" | "create" | "rename">("idle");
  const [draft, setDraft] = useState("");
  const all = daily.companies.map((c) => rowAt(c, daily.dates, index));
  const byTicker = new Map(all.map((r) => [r.ticker, r]));
  const current = lists.find((l) => l.id === selected) ?? lists[0] ?? null;
  const asOf = daily.dates[index];
  const prev = index > 0 ? daily.dates[index - 1] : null;

  const submitName = (e: React.FormEvent) => {
    e.preventDefault();
    const name = draft.trim();
    if (!name) return;
    if (mode === "create") {
      const id = newId();
      setLists([...lists, { id, name, tickers: [] }]);
      setSelected(id);
    } else if (mode === "rename" && current) {
      setLists(lists.map((l) => (l.id === current.id ? { ...l, name } : l)));
    }
    setMode("idle");
    setDraft("");
  };

  const remove = () => {
    if (!current || !window.confirm(`Delete the list “${current.name}”? This cannot be undone.`)) return;
    setLists(lists.filter((l) => l.id !== current.id));
    setSelected(null);
  };

  const rows = current ? current.tickers.map((t) => byTicker.get(t)).filter((r): r is WatchRow => r != null) : [];
  const high = rows.filter((r) => r.rank != null && r.rank <= HIGH_RISK_PLACES).length;
  const negative = rows.filter((r) => r.net != null && toneOf(r.net) === "negative").length;
  const withNews = rows.filter((r) => r.articles > 0).length;

  return (
    <div className="grid grid-cols-1 gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <nav aria-label="Watchlists" className="flex flex-wrap gap-1">
          {lists.map((l) => (
            <button
              key={l.id}
              type="button"
              aria-current={current?.id === l.id ? "true" : undefined}
              onClick={() => {
                setSelected(l.id);
                setMode("idle");
              }}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-[13px] font-medium transition-colors",
                current?.id === l.id ? "border-primary/60 bg-surface-3 text-foreground" : "border-border text-muted-foreground hover:border-border-strong hover:text-foreground",
              )}
            >
              {l.name}
              <span className="num text-[12px] text-subtle">{l.tickers.length}</span>
            </button>
          ))}
        </nav>
        {mode === "idle" ? (
          <Button variant="outline" onClick={() => { setMode("create"); setDraft(""); }}>
            <Plus className="size-4" aria-hidden /> New list
          </Button>
        ) : (
          <form onSubmit={submitName} className="flex items-center gap-2">
            <label htmlFor="list-name" className="sr-only">{mode === "create" ? "New list name" : "List name"}</label>
            <Input id="list-name" autoFocus value={draft} maxLength={40} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setMode("idle")} placeholder="List name" className="h-8 w-48" autoComplete="off" />
            <Button type="submit" disabled={!draft.trim()}>{mode === "create" ? "Create" : "Save"}</Button>
            <Button type="button" variant="ghost" onClick={() => setMode("idle")}>Cancel</Button>
          </form>
        )}
      </div>

      <section aria-labelledby="list-title" className="rounded-lg border border-border bg-surface-1">
        {current ? (
          <>
            <header className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 pt-4">
              <div className="min-w-[min(100%,14rem)] flex-1">
                <h2 id="list-title" className="text-[15px] leading-6 font-semibold text-foreground">{current.name}</h2>
                <p className="mt-0.5 text-dense text-muted-foreground">
                  After the close of {session(asOf)}{prev ? <>; changes are against {session(prev)}</> : ", the first ranked session"}.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <AddCompany rows={all} have={current.tickers} onAdd={(t) => setLists(toggleTicker(lists, current.id, t)[0])} />
                <Button variant="ghost" size="icon" aria-label={`Rename ${current.name}`} title="Rename" onClick={() => { setMode("rename"); setDraft(current.name); }}>
                  <Pencil className="size-4" />
                </Button>
                <Button variant="ghost" size="icon" aria-label={`Delete ${current.name}`} title="Delete list" onClick={remove}>
                  <Trash2 className="size-4" />
                </Button>
              </div>
            </header>
            <div className="p-5 pt-4">
              {rows.length === 0 ? (
                <EmptyState icon={Star} title="No companies in this list yet" className="py-10">
                  Add one with the button above, or press Ctrl K, type a ticker and choose “Add to {current.name}”.
                </EmptyState>
              ) : (
                <>
                  <ul className="mb-4 flex flex-wrap gap-2 text-dense" aria-label="This session at a glance">
                    <Glance value={high} total={rows.length} text="in the high volatility group" />
                    <Glance value={withNews} total={rows.length} text="with news this session" />
                    <Glance value={negative} total={rows.length} text="with negative news" tone={negative ? "neg" : undefined} />
                  </ul>
                  <WatchTable rows={rows} model={model} onRemove={(t) => setLists(toggleTicker(lists, current.id, t)[0])} />
                </>
              )}
            </div>
          </>
        ) : (
          <EmptyState icon={ListPlus} title="No watchlists yet" action={<Button onClick={() => setMode("create")}><Plus className="size-4" aria-hidden /> New list</Button>}>
            Create a list to follow some of the 15 companies.
          </EmptyState>
        )}
      </section>
      <p className="text-caption text-muted-foreground">
        Lists are stored in this browser only; other people and devices don&apos;t see them. Pick another session above to see the list on that day.
      </p>
    </div>
  );
}

function Glance({ value, total, text, tone }: { value: number; total: number; text: string; tone?: "neg" }) {
  return (
    <li className="inline-flex items-center gap-1.5 rounded-md border border-border/70 px-2.5 py-1">
      <span className={cn("num font-semibold", tone === "neg" ? "text-neg" : "text-foreground")}>{value}</span>
      <span className="text-muted-foreground">of {total} {text}</span>
    </li>
  );
}

function RankMove({ by }: { by: number | null }) {
  if (by == null) return <span className="num text-subtle">{DASH}</span>;
  if (by === 0) return <span className="num inline-flex items-center gap-0.5 text-muted-foreground"><Minus className="size-3.5" aria-hidden />same</span>;
  const riskier = by > 0;
  const Icon = riskier ? ArrowUp : ArrowDown;
  return (
    <span className="num inline-flex items-center gap-0.5 whitespace-nowrap text-foreground">
      <Icon className="size-3.5" aria-hidden />
      {Math.abs(by)} {riskier ? "higher" : "lower"}
    </span>
  );
}

function WatchTable({ rows, model, onRemove }: { rows: WatchRow[]; model: ModelKey; onRemove: (ticker: string) => void }) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[820px] text-dense">
        <caption className="sr-only">Companies in this watchlist with price trend, volatility group, rank change, news tone and last article</caption>
        <thead>
          <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-medium">Company</th>
            <th scope="col" className="w-[130px] py-2 pr-3 font-medium">Price, last 60 sessions</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Change</th>
            <th scope="col" className="py-2 pr-3 font-medium">Volatility group</th>
            <th scope="col" className="py-2 pr-3 font-medium">Since last session</th>
            <th scope="col" className="py-2 pr-3 font-medium">News this session</th>
            <th scope="col" className="py-2 pr-3 font-medium">Last article</th>
            <th scope="col" className="py-2 font-medium"><span className="sr-only">Remove</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const first = r.closes[0];
            const last = r.closes.at(-1);
            const change = first != null && last != null && first > 0 ? last / first - 1 : null;
            const light = lightOf(r.rank);
            return (
              <tr key={r.ticker} className="border-b border-border/60 last:border-0">
                <th scope="row" className="py-2 pr-3 text-left font-normal">
                  <Link href={`/companies/${r.ticker}`} className="num font-semibold text-foreground hover:text-link hover:underline">{r.ticker}</Link>
                  <span className="ml-2 text-muted-foreground">{r.name}</span>
                </th>
                <td className="py-2 pr-3">
                  <Sparkline values={r.closes} height={28} color="var(--series-price)" label={`${r.ticker} adjusted price over the last ${r.closes.length} sessions`} />
                </td>
                <td className="py-2 pr-3 text-right"><Change value={change} /></td>
                <td className="py-2 pr-3">
                  {light && r.rank != null ? (
                    <span className="inline-flex items-center gap-2 whitespace-nowrap"><RiskLightTag light={light} /><span className="num text-text-2">#{r.rank}</span></span>
                  ) : (
                    <span className="text-subtle">Not ranked</span>
                  )}
                </td>
                <td className="py-2 pr-3"><RankMove by={riskierBy(r)} /></td>
                <td className="py-2 pr-3">
                  {r.net == null ? (
                    <span className="text-subtle" title="No articles this session (not the same as neutral)">{DASH}</span>
                  ) : (
                    <span className="inline-flex items-center gap-2 whitespace-nowrap">
                      <ToneTag tone={toneOf(r.net)} />
                      <span className="num text-caption text-muted-foreground">{num(r.net, 2, true)} · {r.articles}</span>
                    </span>
                  )}
                </td>
                <td className="num py-2 pr-3 whitespace-nowrap text-text-2">{r.lastNews ? session(r.lastNews) : <span className="text-subtle">None yet</span>}</td>
                <td className="py-2 text-right">
                  <Button variant="ghost" size="icon-sm" aria-label={`Remove ${r.ticker}`} title="Remove" onClick={() => onRemove(r.ticker)}>
                    <X className="size-4" />
                  </Button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-3 text-caption text-muted-foreground">
        Volatility group and rank come from {MODELS[model].name}: its place among the 15 for expected price swings over the next 20 sessions. News tone is Laya&apos;s net tone (positive minus negative) and the number of articles; “—” means no news that session, or no prediction by this model.
      </p>
    </div>
  );
}

function AddCompany({ rows, have, onAdd }: { rows: WatchRow[]; have: string[]; onAdd: (ticker: string) => void }) {
  const [open, setOpen] = useState(false);
  const options = rows.filter((r) => !have.includes(r.ticker)).sort((a, b) => a.ticker.localeCompare(b.ticker));
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" disabled={options.length === 0}>
          <Plus className="size-4" aria-hidden /> Add company
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-0">
        <Command>
          <CommandInput placeholder="Ticker or name…" />
          <CommandList>
            <CommandEmpty>No company matches.</CommandEmpty>
            {options.map((r) => (
              <CommandItem key={r.ticker} value={`${r.ticker} ${r.name} ${r.nameAr ?? ""}`} onSelect={() => { onAdd(r.ticker); setOpen(false); }}>
                <span className="num w-12 shrink-0 font-semibold">{r.ticker}</span>
                <span className="truncate">{r.name}</span>
                <span className="ml-auto truncate pl-2 text-[12px] text-subtle">{r.industry}</span>
              </CommandItem>
            ))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
