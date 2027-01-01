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
import { listName, newId, toggleTicker, useSelectedWatchlist, useWatchlists } from "@/lib/local-store";
import { MODELS, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { HIGH_RISK_PLACES, riskierBy, rowAt, type WatchRow } from "@/lib/watch";
import { bi } from "@/lib/bi";
import { industryIn } from "@/i18n/data-ar";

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
    if (!current || !window.confirm(bi(`Delete the list “${listName(current)}”? This cannot be undone.`, `حذف القائمة «${listName(current)}»؟ لا يمكن التراجع عن ذلك.`))) return;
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
        <nav aria-label={bi("Watchlists", "قوائم المتابعة")} className="flex flex-wrap gap-1">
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
              {listName(l)}
              <span className="num text-[12px] text-subtle">{l.tickers.length}</span>
            </button>
          ))}
        </nav>
        {mode === "idle" ? (
          <Button variant="outline" onClick={() => { setMode("create"); setDraft(""); }}>
            <Plus className="size-4" aria-hidden /> {bi("New list", "قائمة جديدة")}
          </Button>
        ) : (
          <form onSubmit={submitName} className="flex items-center gap-2">
            <label htmlFor="list-name" className="sr-only">{mode === "create" ? bi("New list name", "اسم القائمة الجديدة") : bi("List name", "اسم القائمة")}</label>
            <Input id="list-name" autoFocus value={draft} maxLength={40} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setMode("idle")} placeholder={bi("List name", "اسم القائمة")} className="h-8 w-48" autoComplete="off" />
            <Button type="submit" disabled={!draft.trim()}>{mode === "create" ? bi("Create", "إنشاء") : bi("Save", "حفظ")}</Button>
            <Button type="button" variant="ghost" onClick={() => setMode("idle")}>{bi("Cancel", "إلغاء")}</Button>
          </form>
        )}
      </div>

      <section aria-labelledby="list-title" className="rounded-lg border border-border bg-surface-1">
        {current ? (
          <>
            <header className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 pt-4">
              <div className="min-w-[min(100%,14rem)] flex-1">
                <h2 id="list-title" className="text-[15px] leading-6 font-semibold text-foreground">{listName(current)}</h2>
                <p className="mt-0.5 text-dense text-muted-foreground">
                  {prev
                    ? bi(`After the close of ${session(asOf)}; changes are against ${session(prev)}.`, `بعد إغلاق ${session(asOf)}؛ والتغييرات مقارنة بـ${session(prev)}.`)
                    : bi(`After the close of ${session(asOf)}, the first ranked trading day.`, `بعد إغلاق ${session(asOf)}، أول يوم تداول له ترتيب.`)}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <AddCompany rows={all} have={current.tickers} onAdd={(t) => setLists(toggleTicker(lists, current.id, t)[0])} />
                <Button variant="ghost" size="icon" aria-label={bi(`Rename ${listName(current)}`, `أعد تسمية ${listName(current)}`)} title={bi("Rename", "إعادة التسمية")} onClick={() => { setMode("rename"); setDraft(current.name); }}>
                  <Pencil className="size-4" />
                </Button>
                <Button variant="ghost" size="icon" aria-label={bi(`Delete ${listName(current)}`, `احذف ${listName(current)}`)} title={bi("Delete list", "حذف القائمة")} onClick={remove}>
                  <Trash2 className="size-4" />
                </Button>
              </div>
            </header>
            <div className="p-5 pt-4">
              {rows.length === 0 ? (
                <EmptyState icon={Star} title={bi("No companies in this list yet", "لا شركات في هذه القائمة بعد")} className="py-10">
                  {bi(`Add one with the button above, or press Ctrl K, type a ticker and choose “Add to ${listName(current)}”.`, `أضف شركة بالزر أعلاه، أو اضغط Ctrl K واكتب رمز السهم واختر «أضف … إلى ${listName(current)}».`)}
                </EmptyState>
              ) : (
                <>
                  <ul className="mb-4 flex flex-wrap gap-2 text-dense" aria-label={bi("This trading day at a glance", "هذا اليوم في لمحة")}>
                    <Glance value={high} total={rows.length} text={bi("in the high volatility group", "في مجموعة التذبذب المرتفع")} />
                    <Glance value={withNews} total={rows.length} text={bi("with news that day", "لها أخبار في ذلك اليوم")} />
                    <Glance value={negative} total={rows.length} text={bi("with negative news", "لها أخبار سلبية")} tone={negative ? "neg" : undefined} />
                  </ul>
                  <WatchTable rows={rows} model={model} onRemove={(t) => setLists(toggleTicker(lists, current.id, t)[0])} />
                </>
              )}
            </div>
          </>
        ) : (
          <EmptyState icon={ListPlus} title={bi("No watchlists yet", "لا قوائم متابعة بعد")} action={<Button onClick={() => setMode("create")}><Plus className="size-4" aria-hidden /> {bi("New list", "قائمة جديدة")}</Button>}>
            {bi("Create a list to follow some of the 15 companies.", "أنشئ قائمة لمتابعة بعض الشركات الخمس عشرة.")}
          </EmptyState>
        )}
      </section>
      <p className="text-caption text-muted-foreground">
        {bi("Lists are stored in this browser only; other people and devices don’t see them. Pick another trading day above to see the list on that day.", "تُحفظ القوائم في هذا المتصفح فقط؛ لا يراها أشخاص أو أجهزة أخرى. اختر يوم تداول آخر أعلاه لرؤية القائمة في ذلك اليوم.")}
      </p>
    </div>
  );
}

function Glance({ value, total, text, tone }: { value: number; total: number; text: string; tone?: "neg" }) {
  return (
    <li className="inline-flex items-center gap-1.5 rounded-md border border-border/70 px-2.5 py-1">
      <span className={cn("num font-semibold", tone === "neg" ? "text-neg" : "text-foreground")}>{value}</span>
      <span className="text-muted-foreground">{bi(`of ${total} ${text}`, `من ${total} ${text}`)}</span>
    </li>
  );
}

function RankMove({ by }: { by: number | null }) {
  if (by == null) return <span className="num text-subtle">{DASH}</span>;
  if (by === 0) return <span className="num inline-flex items-center gap-0.5 text-muted-foreground"><Minus className="size-3.5" aria-hidden />{bi("same", "بلا تغيير")}</span>;
  const riskier = by > 0;
  const Icon = riskier ? ArrowUp : ArrowDown;
  return (
    <span className="num inline-flex items-center gap-0.5 whitespace-nowrap text-foreground">
      <Icon className="size-3.5" aria-hidden />
      {riskier ? bi(`${Math.abs(by)} higher`, `أعلى بـ${Math.abs(by)}`) : bi(`${Math.abs(by)} lower`, `أدنى بـ${Math.abs(by)}`)}
    </span>
  );
}

function WatchTable({ rows, model, onRemove }: { rows: WatchRow[]; model: ModelKey; onRemove: (ticker: string) => void }) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[820px] text-dense">
        <caption className="sr-only">{bi("Companies in this watchlist with price trend, volatility group, rank change, news tone and last article", "الشركات في قائمة المتابعة هذه مع اتجاه السعر ومجموعة التذبذب وتغير الترتيب ونبرة الأخبار وآخر مقال")}</caption>
        <thead>
          <tr className="border-b border-border text-start text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("Company", "الشركة")}</th>
            <th scope="col" className="w-[130px] py-2 pe-3 text-start font-medium">{bi("Price, last 60 trading days", "السعر، آخر 60 يوم تداول")}</th>
            <th scope="col" className="py-2 pe-3 text-end font-medium">{bi("Change", "التغير")}</th>
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("Volatility group", "مجموعة التذبذب")}</th>
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("Since the day before", "منذ اليوم السابق")}</th>
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("News that day", "أخبار ذلك اليوم")}</th>
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("Last article", "آخر مقال")}</th>
            <th scope="col" className="py-2 font-medium"><span className="sr-only">{bi("Remove", "إزالة")}</span></th>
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
                <th scope="row" className="py-2 pe-3 text-start font-normal">
                  <Link href={`/companies/${r.ticker}`} className="tap num font-semibold text-foreground hover:text-link hover:underline">{r.ticker}</Link>
                  <span className="ms-2 text-muted-foreground">{bi(r.name, r.nameAr ?? r.name)}</span>
                </th>
                <td className="py-2 pe-3">
                  <Sparkline values={r.closes} height={28} color="var(--series-price)" label={bi(`${r.ticker} adjusted price over the last ${r.closes.length} trading days`, `السعر المعدّل لـ${r.ticker} في آخر ${r.closes.length} يوم تداول`)} />
                </td>
                <td className="py-2 pe-3 text-end"><Change value={change} /></td>
                <td className="py-2 pe-3">
                  {light && r.rank != null ? (
                    <span className="inline-flex items-center gap-2 whitespace-nowrap"><RiskLightTag light={light} /><span className="num text-text-2">#{r.rank}</span></span>
                  ) : (
                    <span className="text-subtle">{bi("Not ranked", "بلا ترتيب")}</span>
                  )}
                </td>
                <td className="py-2 pe-3"><RankMove by={riskierBy(r)} /></td>
                <td className="py-2 pe-3">
                  {r.net == null ? (
                    <span className="text-subtle" title={bi("No articles that day (not the same as neutral)", "لا مقالات في ذلك اليوم (وهذا لا يعني محايد)")}>{DASH}</span>
                  ) : (
                    <span className="inline-flex items-center gap-2 whitespace-nowrap">
                      <ToneTag tone={toneOf(r.net)} />
                      <span className="num text-caption text-muted-foreground">{num(r.net, 2, true)} · {r.articles}</span>
                    </span>
                  )}
                </td>
                <td className="num py-2 pe-3 whitespace-nowrap text-text-2">{r.lastNews ? session(r.lastNews) : <span className="text-subtle">{bi("None yet", "لا شيء بعد")}</span>}</td>
                <td className="py-2 text-end">
                  <Button variant="ghost" size="icon-sm" aria-label={bi(`Remove ${r.ticker}`, `أزل ${r.ticker}`)} title={bi("Remove", "إزالة")} onClick={() => onRemove(r.ticker)}>
                    <X className="size-4" />
                  </Button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-3 text-caption text-muted-foreground">
        {bi(
          `Volatility group and rank come from ${MODELS[model].name}: its place among the 15 for expected price swings over the next 20 trading days. News tone is the net tone (positive minus negative) and the number of articles; “—” means no news that day, or no prediction by this model.`,
          `مجموعة التذبذب والترتيب من ${MODELS[model].name}: مركز الشركة بين الخمس عشرة في تقلبات السعر المتوقعة خلال 20 يوم تداول قادمة. نبرة الأخبار هي صافي النبرة (الإيجابي ناقص السلبي) وعدد المقالات؛ و«—» تعني لا أخبار في ذلك اليوم، أو لا توقع من هذا النموذج.`,
        )}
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
          <Plus className="size-4" aria-hidden /> {bi("Add company", "أضف شركة")}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-0">
        <Command>
          <CommandInput placeholder={bi("Ticker or name…", "الرمز أو الاسم…")} />
          <CommandList>
            <CommandEmpty>{bi("No company matches.", "لا شركة مطابقة.")}</CommandEmpty>
            {options.map((r) => (
              <CommandItem key={r.ticker} value={`${r.ticker} ${r.name} ${r.nameAr ?? ""}`} onSelect={() => { onAdd(r.ticker); setOpen(false); }}>
                <span className="num w-12 shrink-0 font-semibold">{r.ticker}</span>
                <span className="truncate">{bi(r.name, r.nameAr ?? r.name)}</span>
                <span className="ms-auto truncate ps-2 text-[12px] text-subtle">{bi(r.industry ?? "", industryIn(r.industry ?? "", "ar"))}</span>
              </CommandItem>
            ))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
