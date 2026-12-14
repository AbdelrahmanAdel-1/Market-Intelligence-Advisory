"use client";

import { useState } from "react";
import Link from "next/link";
import { ListPlus, Pencil, Plus, Star, Trash2, X } from "lucide-react";
import { Delta } from "@/components/data/delta";
import { EmptyState } from "@/components/data/states";
import { Sparkline } from "@/components/overview/kpi";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { WatchSummaries, WatchSummary } from "@/lib/data/schemas";
import { DASH, date, int, rankDelta, session } from "@/lib/format";
import { newId, toggleTicker, useWatchlists } from "@/lib/local-store";
import { cn } from "@/lib/utils";
import { WORKSPACES } from "@/components/shell/top-bar-menus";
import { isArabic } from "@/components/data-universe/model";

/** Positive = moved up the ranking since the previous rebalance; null when either rank is missing. */
export const rankChange = (r: WatchSummary) => (r.rank != null && r.rankPrev != null ? r.rankPrev - r.rank : null);

export function WatchlistsView({ summaries }: { summaries: WatchSummaries }) {
  const { workspace, lists, setLists } = useWatchlists();
  const [selected, setSelected] = useState<string | null>(null);
  const [mode, setMode] = useState<"idle" | "create" | "rename">("idle");
  const [draft, setDraft] = useState("");
  const byTicker = new Map(summaries.rows.map((r) => [r.ticker, r]));
  const current = lists.find((l) => l.id === selected) ?? lists[0] ?? null;
  const wsName = WORKSPACES.find((w) => w.id === workspace)?.name ?? "this workspace";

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

  const rows = current ? current.tickers.map((t) => byTicker.get(t)).filter((r): r is WatchSummary => r != null) : [];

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
          <Button
            variant="outline"
            onClick={() => {
              setMode("create");
              setDraft("");
            }}
          >
            <Plus className="size-4" aria-hidden /> New list
          </Button>
        ) : (
          <form onSubmit={submitName} className="flex items-center gap-2">
            <label htmlFor="list-name" className="sr-only">
              {mode === "create" ? "New list name" : "List name"}
            </label>
            <Input
              id="list-name"
              autoFocus
              value={draft}
              maxLength={40}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && setMode("idle")}
              placeholder="List name"
              className="h-8 w-48"
              autoComplete="off"
            />
            <Button type="submit" disabled={!draft.trim()}>
              {mode === "create" ? "Create" : "Save"}
            </Button>
            <Button type="button" variant="ghost" onClick={() => setMode("idle")}>
              Cancel
            </Button>
          </form>
        )}
      </div>

      <section aria-labelledby="list-title" className="rounded-lg border border-border bg-surface-1">
        {current ? (
          <>
            <header className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 pt-4">
              <div className="min-w-[min(100%,14rem)] flex-1">
                <h2 id="list-title" className="text-[15px] leading-6 font-semibold text-foreground">
                  {current.name}
                </h2>
                <p className="mt-0.5 text-dense text-muted-foreground">
                  At the {date(summaries.asOf)} rebalance{summaries.prevAsOf ? `; changes are since ${date(summaries.prevAsOf)}` : ", the first in the sample"}.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <AddCompany rows={summaries.rows} have={current.tickers} onAdd={(t) => setLists(toggleTicker(lists, current.id, t)[0])} />
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Rename ${current.name}`}
                  title="Rename"
                  onClick={() => {
                    setMode("rename");
                    setDraft(current.name);
                  }}
                >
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
                <WatchTable rows={rows} members={summaries.members} onRemove={(t) => setLists(toggleTicker(lists, current.id, t)[0])} />
              )}
            </div>
          </>
        ) : (
          <EmptyState
            icon={ListPlus}
            title="No watchlists in this workspace"
            action={
              <Button onClick={() => setMode("create")}>
                <Plus className="size-4" aria-hidden /> New list
              </Button>
            }
          >
            Create a list to follow companies across rebalances.
          </EmptyState>
        )}
      </section>
      <p className="text-caption text-muted-foreground">
        Lists for {wsName} are stored in this browser only. Switching workspace switches lists; other people and devices don’t see them.
      </p>
    </div>
  );
}

function WatchTable({ rows, members, onRemove }: { rows: WatchSummary[]; members: number; onRemove: (ticker: string) => void }) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[720px] text-dense">
        <caption className="sr-only">Companies in this watchlist with price trend, rank, rank change, PASS news and last article</caption>
        <thead>
          <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-medium">Company</th>
            <th scope="col" className="w-[140px] py-2 pr-4 font-medium">Price, 60 sessions</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Rank (Quant+NLP)</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Change</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">PASS news since last</th>
            <th scope="col" className="py-2 pr-3 font-medium">Last article</th>
            <th scope="col" className="py-2 font-medium">
              <span className="sr-only">Remove</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const first = r.closes[0];
            const last = r.closes.at(-1);
            const up = first != null && last != null && last >= first;
            return (
              <tr key={r.ticker} className="border-b border-border/60 last:border-0">
                <th scope="row" className="py-2 pr-3 text-left font-normal">
                  <Link href={`/companies/${r.ticker}`} className="num font-semibold text-foreground hover:text-link hover:underline">
                    {r.ticker}
                  </Link>
                  <span className={cn("ml-2 text-muted-foreground", isArabic(r.name) && "ar")} dir={isArabic(r.name) ? "rtl" : undefined} lang={isArabic(r.name) ? "ar" : undefined}>
                    {r.name}
                  </span>
                </th>
                <td className="py-2 pr-4">
                  <Sparkline values={r.closes} height={28} color="var(--series-price)" label={`${r.ticker} closing price over the last ${r.closes.length} sessions, ${up ? "up" : "down"}`} />
                </td>
                <td className="num py-2 pr-3 text-right">
                  {r.rank == null ? (
                    <span className="text-subtle" title="Not an EGX100 member at this rebalance">
                      Not ranked
                    </span>
                  ) : (
                    <>
                      <span className="font-semibold text-foreground">{r.rank}</span>
                      <span className="text-muted-foreground"> of {members}</span>
                    </>
                  )}
                </td>
                <td className="py-2 pr-3 text-right">
                  <Delta value={rankChange(r)} format={rankDelta} label="Rank change since the previous rebalance" />
                </td>
                <td className="num py-2 pr-3 text-right text-text-2">{r.passSincePrev > 0 ? int(r.passSincePrev) : <span className="text-subtle">{DASH}</span>}</td>
                <td className="num py-2 pr-3 whitespace-nowrap text-text-2">{r.lastNewsSession ? session(r.lastNewsSession) : <span className="text-subtle">No articles yet</span>}</td>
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
    </div>
  );
}

function AddCompany({ rows, have, onAdd }: { rows: WatchSummary[]; have: string[]; onAdd: (ticker: string) => void }) {
  const [open, setOpen] = useState(false);
  const options = rows.filter((r) => !have.includes(r.ticker)).sort((a, b) => a.ticker.localeCompare(b.ticker));
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline">
          <Plus className="size-4" aria-hidden /> Add company
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-0">
        <Command>
          <CommandInput placeholder="Ticker or name…" />
          <CommandList>
            <CommandEmpty>No company matches.</CommandEmpty>
            {options.map((r) => (
              <CommandItem
                key={r.ticker}
                value={`${r.ticker} ${r.name} ${r.nameAr ?? ""}`}
                onSelect={() => {
                  onAdd(r.ticker);
                  setOpen(false);
                }}
              >
                <span className="num w-12 shrink-0 font-semibold">{r.ticker}</span>
                <span className="truncate">{r.name}</span>
              </CommandItem>
            ))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
