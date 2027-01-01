"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useId, useState, useTransition } from "react";
import { Check, ChevronsUpDown, CircleMinus, CirclePlus, Loader2, Minus, RotateCcw, Search, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { bi } from "@/lib/bi";
import { SOURCE_AR } from "@/i18n/data-ar";

export interface FeedFilterValues {
  q: string;
  company: string;
  sentiment: string;
  source: string;
  from: string;
  to: string;
  decision: string;
}

export interface CompanyOption {
  ticker: string;
  name: string;
  ar: string | null;
  count: number;
}

const KEYS: (keyof FeedFilterValues)[] = ["q", "company", "sentiment", "source", "from", "to", "decision"];
const control = "h-8 w-full rounded-lg border border-border bg-surface-1 px-2.5 text-[13px] text-foreground focus-visible:border-primary";

const TONES = [
  { value: "", get label() { return bi("All", "الكل"); }, icon: null, tone: "" },
  { value: "positive", get label() { return bi("Positive", "إيجابي"); }, icon: CirclePlus, tone: "text-pos" },
  { value: "neutral", get label() { return bi("Neutral", "محايد"); }, icon: Minus, tone: "text-muted-foreground" },
  { value: "negative", get label() { return bi("Negative", "سلبي"); }, icon: CircleMinus, tone: "text-neg" },
] as const;

const DECISIONS = [
  { value: "", get label() { return bi("All", "الكل"); }, icon: null, tone: "" },
  { value: "PASS", get label() { return bi("Pass", "مقبول"); }, icon: ShieldCheck, tone: "text-pos" },
  { value: "REVIEW", get label() { return bi("Review", "يحتاج مراجعة"); }, icon: ShieldAlert, tone: "text-warn" },
] as const;

function Field({ label, htmlFor, hint, children }: { label: string; htmlFor?: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-1.5">
      <label htmlFor={htmlFor} className="text-caption font-medium text-muted-foreground">
        {label}
      </label>
      {children}
      {hint && <p className="text-[11px] leading-4 text-subtle">{hint}</p>}
    </div>
  );
}

function CompanyPicker({ value, onChange, companies }: { value: string; onChange: (v: string) => void; companies: CompanyOption[] }) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const current = companies.find((c) => c.ticker === value);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button id="f-company" type="button" role="combobox" aria-expanded={open} aria-controls={listId} className={cn(control, "flex items-center gap-2 text-start")}>
          <span className={cn("min-w-0 flex-1 truncate", !current && "text-subtle")}>{current ? `${current.ticker} · ${bi(current.name, current.ar ?? current.name)}` : bi("All 15 companies", "كل الشركات الخمس عشرة")}</span>
          <ChevronsUpDown className="size-3.5 shrink-0 text-subtle" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent id={listId} align="start" className="w-[320px] p-0">
        <Command>
          <CommandInput placeholder={bi("Ticker or name (EN or AR)…", "الرمز أو الاسم (بالعربية أو الإنجليزية)…")} />
          <CommandList className="max-h-80">
            <CommandEmpty>{bi("Not one of the 15 companies in this prototype.", "ليست من الشركات الخمس عشرة في هذا النموذج الأولي.")}</CommandEmpty>
            <CommandGroup>
              {value && (
                <CommandItem
                  value="__all"
                  onSelect={() => {
                    onChange("");
                    setOpen(false);
                  }}
                >
                  <X className="size-4 text-subtle" aria-hidden />
                  {bi("All 15 companies", "كل الشركات الخمس عشرة")}
                </CommandItem>
              )}
              {companies.map((c) => (
                <CommandItem
                  key={c.ticker}
                  value={`${c.ticker} ${c.name} ${c.ar ?? ""}`}
                  onSelect={() => {
                    onChange(c.ticker);
                    setOpen(false);
                  }}
                >
                  <span className="num w-12 shrink-0 font-semibold">{c.ticker}</span>
                  <span className="min-w-0 flex-1 truncate">{bi(c.name, c.ar ?? c.name)}</span>
                  <span className="num text-caption text-subtle">{c.count}</span>
                  {c.ticker === value && <Check className="size-4 text-accent-ink" aria-label={bi("Selected", "محدد")} />}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

/**
 * Filters for the POC feed. Everything lives in the URL and is applied by the API; the counts
 * beside each choice are how many articles it would show with the other filters kept.
 */
export function FeedFilters({
  values,
  companies,
  sentiment,
  sources,
  decisions,
  minDate,
  maxDate,
}: {
  values: FeedFilterValues;
  companies: CompanyOption[];
  sentiment: Record<string, number>;
  decisions: Record<string, number>;
  sources: { value: string; label: string; count: number }[];
  minDate: string;
  maxDate: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const [q, setQ] = useState(values.q);

  const go = (next: URLSearchParams) => {
    next.delete("page");
    const qs = next.toString();
    start(() => router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: false }));
  };
  const apply = (patch: Partial<FeedFilterValues>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    go(next);
  };
  const reset = () => {
    const next = new URLSearchParams(params);
    for (const k of KEYS) next.delete(k);
    setQ("");
    go(next);
  };
  const active = KEYS.some((k) => values[k]);
  const all = Object.values(sentiment).reduce((a, b) => a + b, 0);

  return (
    <form
      role="search"
      aria-label={bi("Filter news", "تصفية الأخبار")}
      onSubmit={(e) => {
        e.preventDefault();
        apply({ q: q.trim() });
      }}
      className="grid grid-cols-1 gap-4 main-sm:grid-cols-2 main-xl:grid-cols-[minmax(0,1fr)]"
    >
      <div className="main-sm:col-span-2 main-xl:col-span-1">
        <Field label={bi("Search headlines", "ابحث في العناوين")} htmlFor="f-q" hint={bi("Arabic words or a ticker. Press Enter.", "كلمات عربية أو رمز سهم. اضغط Enter.")}>
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 start-2.5 size-4 -translate-y-1/2 text-subtle" aria-hidden />
            <input id="f-q" type="search" dir="auto" value={q} onChange={(e) => setQ(e.target.value)} placeholder={bi("e.g. أرباح or COMI", "مثل: أرباح أو COMI")} className={cn(control, "ps-8")} />
          </div>
        </Field>
      </div>

      <Field label={bi("Company", "الشركة")} htmlFor="f-company">
        <CompanyPicker value={values.company} onChange={(v) => apply({ company: v })} companies={companies} />
      </Field>

      <fieldset className="grid gap-1.5">
        <legend className="mb-1.5 text-caption font-medium text-muted-foreground">{bi("News tone", "نبرة الأخبار")}</legend>
        <div className="grid grid-cols-2 gap-1.5">
          {TONES.map((t) => {
            const on = values.sentiment === t.value;
            const n = t.value ? sentiment[t.value] ?? 0 : all;
            return (
              <button
                key={t.value}
                type="button"
                aria-pressed={on}
                onClick={() => apply({ sentiment: t.value })}
                className={cn(
                  "flex h-8 items-center gap-1.5 rounded-lg border px-2 text-[13px] transition-colors",
                  on ? "border-primary/60 bg-surface-3 text-foreground" : "border-border text-text-2 hover:border-border-strong",
                )}
              >
                {t.icon && <t.icon className={cn("size-3.5 shrink-0", t.tone)} aria-hidden />}
                <span className="flex-1 text-start">{t.label}</span>
                <span className="num text-caption text-subtle">{n}</span>
              </button>
            );
          })}
        </div>
        <p className="text-[11px] leading-4 text-subtle">{bi("The tone of the whole article: the most likely of positive, neutral and negative.", "نبرة المقال كاملًا: الأرجح بين إيجابي ومحايد وسلبي.")}</p>
      </fieldset>

      <Field label={bi("Source", "المصدر")} htmlFor="f-source">
        <select id="f-source" value={values.source} onChange={(e) => apply({ source: e.target.value })} className={cn(control, "cursor-pointer pe-7")}>
          <option value="">{bi("Both sources", "كلا المصدرين")}</option>
          {sources.map((s) => (
            <option key={s.value} value={s.value}>
              {bi(s.label, SOURCE_AR[s.label] ?? s.label)} ({s.count})
            </option>
          ))}
        </select>
      </Field>

      <div className="grid grid-cols-2 gap-2">
        <Field label={bi("Trading day from", "من يوم تداول")} htmlFor="f-from">
          <input id="f-from" type="date" min={minDate} max={values.to || maxDate} value={values.from} onChange={(e) => apply({ from: e.target.value })} className={cn(control, "px-2")} />
        </Field>
        <Field label={bi("Trading day to", "إلى يوم تداول")} htmlFor="f-to">
          <input id="f-to" type="date" min={values.from || minDate} max={maxDate} value={values.to} onChange={(e) => apply({ to: e.target.value })} className={cn(control, "px-2")} />
        </Field>
      </div>

      <fieldset className="grid gap-1.5">
        <legend className="mb-1.5 text-caption font-medium text-muted-foreground">{bi("Quality check", "فحص الجودة")}</legend>
        <div className="grid grid-cols-2 gap-1.5">
          {DECISIONS.map((d) => {
            const on = values.decision === d.value;
            const n = d.value ? decisions[d.value] ?? 0 : Object.values(decisions).reduce((a, b) => a + b, 0);
            return (
              <button
                key={d.value}
                type="button"
                aria-pressed={on}
                onClick={() => apply({ decision: d.value })}
                className={cn(
                  "flex h-8 items-center gap-1 rounded-lg border px-1.5 text-[13px] transition-colors",
                  on ? "border-primary/60 bg-surface-3 text-foreground" : "border-border text-text-2 hover:border-border-strong",
                )}
              >
                {d.icon && <d.icon className={cn("size-3.5 shrink-0", d.tone)} aria-hidden />}
                <span className="flex-1 text-start">{d.label}</span>
                <span className="num text-caption text-subtle">{n}</span>
              </button>
            );
          })}
        </div>
        <p className="text-[11px] leading-4 text-subtle">{bi("Approved: used by the models. Needs review: held, with the reasons on each article.", "مقبول: تستخدمه النماذج. يحتاج مراجعة: معلَّق، مع الأسباب على كل مقال.")}</p>
      </fieldset>

      <div className="flex items-center gap-3 main-sm:col-span-2 main-xl:col-span-1">
        <button type="submit" className="h-8 rounded-lg bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed">
          {bi("Search", "بحث")}
        </button>
        {active && (
          <button type="button" onClick={reset} className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] text-muted-foreground hover:bg-surface-2 hover:text-foreground">
            <RotateCcw className="size-3.5" aria-hidden />
            {bi("Clear all", "امسح الكل")}
          </button>
        )}
        {pending && (
          <span className="inline-flex items-center gap-1.5 text-caption text-muted-foreground" role="status">
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
            {bi("Updating", "جارٍ التحديث")}
          </span>
        )}
      </div>
    </form>
  );
}
