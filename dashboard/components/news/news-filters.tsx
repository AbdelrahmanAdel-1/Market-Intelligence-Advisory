"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useId, useState, useTransition } from "react";
import { Check, ChevronsUpDown, Loader2, RotateCcw, Search, X } from "lucide-react";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export interface NewsFilterValues {
  q: string;
  source: string;
  company: string;
  from: string;
  to: string;
  sentiment: string;
  event: string;
  route: string;
  tagged: string;
}

export interface Option {
  value: string;
  label: string;
}

/** Keys this rail owns; the global context params (asof, model, k, period) are kept untouched. */
const KEYS: (keyof NewsFilterValues)[] = ["q", "source", "company", "from", "to", "sentiment", "event", "route", "tagged"];

function Field({ label, htmlFor, children }: { label: string; htmlFor?: string; children: React.ReactNode }) {
  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-1.5">
      <label htmlFor={htmlFor} className="text-caption font-medium text-muted-foreground">
        {label}
      </label>
      {children}
    </div>
  );
}

const control = "h-8 w-full rounded-lg border border-border bg-surface-1 px-2.5 text-[13px] text-foreground focus-visible:border-primary";

function NativeSelect({ id, value, onChange, options, all }: { id: string; value: string; onChange: (v: string) => void; options: Option[]; all: string }) {
  return (
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={cn(control, "cursor-pointer pr-7")}>
      <option value="">{all}</option>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

function CompanyCombobox({ value, onChange, companies }: { value: string; onChange: (v: string) => void; companies: (Option & { ar: string | null })[] }) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const current = companies.find((c) => c.value === value);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button id="f-company" type="button" role="combobox" aria-expanded={open} aria-controls={listId} className={cn(control, "flex items-center gap-2 text-left")}>
          <span className={cn("min-w-0 flex-1 truncate", !current && "text-subtle")}>{current ? `${current.value} · ${current.label}` : "Any company"}</span>
          <ChevronsUpDown className="size-3.5 shrink-0 text-subtle" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent id={listId} align="start" className="w-[300px] p-0">
        <Command>
          <CommandInput placeholder="Ticker or name (EN or AR)…" />
          <CommandList className="max-h-72">
            <CommandEmpty>No company matches.</CommandEmpty>
            <CommandGroup>
              {value && (
                <CommandItem
                  value="__any"
                  onSelect={() => {
                    onChange("");
                    setOpen(false);
                  }}
                >
                  <X className="size-4 text-subtle" aria-hidden />
                  Any company
                </CommandItem>
              )}
              {companies.map((c) => (
                <CommandItem
                  key={c.value}
                  value={`${c.value} ${c.label} ${c.ar ?? ""}`}
                  onSelect={() => {
                    onChange(c.value);
                    setOpen(false);
                  }}
                >
                  <span className="num w-12 shrink-0 font-semibold">{c.value}</span>
                  <span className="min-w-0 flex-1 truncate">{c.label}</span>
                  {c.value === value && <Check className="size-4 text-accent-ink" aria-label="Selected" />}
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
 * Filter rail. Every filter lives in the URL and is applied on the server (the client never holds
 * the article index). Selects apply on change; the search applies on Enter.
 */
export function NewsFilters({
  values,
  maxDate,
  minDate,
  companies,
  sources,
  sentiments,
  events,
  routes,
}: {
  values: NewsFilterValues;
  maxDate: string;
  minDate: string;
  companies: (Option & { ar: string | null })[];
  sources: Option[];
  sentiments: Option[];
  events: Option[];
  routes: Option[];
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const [q, setQ] = useState(values.q);

  const apply = (patch: Partial<NewsFilterValues>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    next.delete("page");
    const qs = next.toString();
    start(() => router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: false }));
  };
  const reset = () => {
    const next = new URLSearchParams(params);
    for (const k of KEYS) next.delete(k);
    next.delete("page");
    setQ("");
    const qs = next.toString();
    start(() => router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: false }));
  };
  const active = KEYS.some((k) => values[k]);

  return (
    <form
      role="search"
      aria-label="Filter news"
      onSubmit={(e) => {
        e.preventDefault();
        apply({ q: q.trim() });
      }}
      className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-[minmax(0,1fr)]"
    >
      <div className="sm:col-span-2 lg:col-span-4 xl:col-span-1">
        <Field label="Search titles" htmlFor="f-q">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-subtle" aria-hidden />
            <input
              id="f-q"
              type="search"
              dir="auto"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Arabic text or a ticker"
              className={cn(control, "pl-8")}
            />
          </div>
        </Field>
        <p className="mt-1 text-[11px] leading-4 text-subtle">Press Enter. Ignores diacritics and alef, ya and ta-marbuta variants.</p>
      </div>
      <Field label="Company" htmlFor="f-company">
        <CompanyCombobox value={values.company} onChange={(v) => apply({ company: v })} companies={companies} />
      </Field>
      <Field label="Source" htmlFor="f-source">
        <NativeSelect id="f-source" value={values.source} onChange={(v) => apply({ source: v })} options={sources} all="Both sources" />
      </Field>
      <Field label="Company tag" htmlFor="f-tagged">
        <NativeSelect
          id="f-tagged"
          value={values.tagged}
          onChange={(v) => apply({ tagged: v })}
          options={[
            { value: "tagged", label: "Tagged to a company" },
            { value: "untagged", label: "No company tag" },
          ]}
          all="Tagged or not"
        />
      </Field>
      <div className="grid grid-cols-2 gap-2 xl:grid-cols-1">
        <Field label="From" htmlFor="f-from">
          <input id="f-from" type="date" min={minDate} max={values.to || maxDate} value={values.from} onChange={(e) => apply({ from: e.target.value })} className={cn(control, "px-2")} />
        </Field>
        <Field label="To" htmlFor="f-to">
          <input id="f-to" type="date" min={values.from || minDate} max={maxDate} value={values.to} onChange={(e) => apply({ to: e.target.value })} className={cn(control, "px-2")} />
        </Field>
      </div>
      <Field label="Sentiment (PASS only)" htmlFor="f-sentiment">
        <NativeSelect id="f-sentiment" value={values.sentiment} onChange={(v) => apply({ sentiment: v })} options={sentiments} all="Any sentiment" />
      </Field>
      <Field label="Event" htmlFor="f-event">
        <NativeSelect id="f-event" value={values.event} onChange={(v) => apply({ event: v })} options={events} all="Any event" />
      </Field>
      <Field label="Guardrail route" htmlFor="f-route">
        <NativeSelect id="f-route" value={values.route} onChange={(v) => apply({ route: v })} options={routes} all="Any route" />
      </Field>
      <div className="flex items-center gap-3 sm:col-span-2 lg:col-span-4 xl:col-span-1">
        <button type="submit" className="h-8 rounded-lg bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed">
          Search
        </button>
        {active && (
          <button type="button" onClick={reset} className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] text-muted-foreground hover:bg-surface-2 hover:text-foreground">
            <RotateCcw className="size-3.5" aria-hidden />
            Clear filters
          </button>
        )}
        {pending && (
          <span className="inline-flex items-center gap-1.5 text-caption text-muted-foreground" role="status">
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
            Updating
          </span>
        )}
      </div>
    </form>
  );
}
