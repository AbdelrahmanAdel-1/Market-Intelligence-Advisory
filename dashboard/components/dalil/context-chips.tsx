"use client";

/**
 * The context the next question uses, as one row of small chips with real values: "Model A · Price",
 * "26 May 2022", "All companies". Each chip opens a styled menu (or a calendar with prediction days only).
 * The values follow the page until the user changes one.
 */
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Building2, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, Layers } from "lucide-react";
import { MODEL_COLOR, MODELS, MODEL_ORDER, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { date as fmtDay, month as fmtMonth } from "@/lib/format";
import { useLocale } from "next-intl";
import type { Company, DalilCalendar, DalilContext } from "./types";

/** The server accepts these model values in the context (the page URL uses the same ones). */
const TO_SERVER: Record<ModelKey, string> = { price: "a", sentiment: "sentiment", analysis: "analysis", newsOnly: "news-only" };
const FROM_RAW: Record<string, ModelKey> = {
  a: "price", price: "price", b: "sentiment", sentiment: "sentiment", news: "sentiment", c: "analysis", analysis: "analysis",
  d: "newsOnly", "news-only": "newsOnly", newsonly: "newsOnly",
};

export function modelOf(ctx: DalilContext): ModelKey {
  return FROM_RAW[ctx.model?.toLowerCase() ?? ""] ?? "price";
}

/** "26 May 2022" / "26 مايو 2022": the app's one date format, in the app language. */
export const dayLabel = (iso: string) => fmtDay(iso);

/** Interface text of the chips, in the app language. */
const CHIP = {
  en: { about: "What the next question is about", model: "Model", modelN: "Model {l}", latest: "Latest day", all: "All companies", day: "Prediction day", company: "Company", early: " · Early research", prevMonth: "Previous month", nextMonth: "Next month", none: "No prediction days are loaded for this model.", week: ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"], count: (n: number) => `${n} prediction ${n === 1 ? "day" : "days"} this month` },
  ar: { about: "موضوع السؤال التالي", model: "النموذج", modelN: "النموذج {l}", latest: "آخر يوم", all: "كل الشركات", day: "يوم التوقع", company: "الشركة", early: " · بحث مبكر", prevMonth: "الشهر السابق", nextMonth: "الشهر التالي", none: "لا توجد أيام توقع محمّلة لهذا النموذج.", week: ["أحد", "إثن", "ثلا", "أرب", "خمي", "جمع", "سبت"], count: (n: number) => (n === 1 ? "يوم توقع واحد هذا الشهر" : n === 2 ? "يوما توقع هذا الشهر" : n >= 3 && n <= 10 ? `${n} أيام توقع هذا الشهر` : `${n} يوم توقع هذا الشهر`) },
} as const;
export const useChipText = () => CHIP[useLocale() === "ar" ? "ar" : "en"];

/** The day the next question uses: the chosen one, else the model's latest prediction day. */
export function dayOf(ctx: DalilContext, calendar: DalilCalendar): string | null {
  if (ctx.date) return ctx.date;
  const dates = calendar[modelOf(ctx)];
  return dates?.length ? dates[dates.length - 1] : null;
}

type Which = "model" | "date" | "company" | null;

export function ContextChips({
  ctx,
  calendar,
  companies,
  onChange,
  onOpenChange,
}: {
  ctx: DalilContext;
  calendar: DalilCalendar;
  companies: Company[];
  onChange: (patch: Partial<DalilContext>) => void;
  onOpenChange?: (open: boolean) => void;
}) {
  const [open, setOpen] = useState<Which>(null);
  const root = useRef<HTMLDivElement>(null);
  const model = modelOf(ctx);
  const day = dayOf(ctx, calendar);
  const company = companies.find((c) => c.ticker === ctx.company);
  const t = useChipText();
  const arabic = useLocale() === "ar";

  const show = (w: Which) => {
    setOpen(w);
    onOpenChange?.(w !== null);
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) show(null);
    };
    window.addEventListener("pointerdown", onDown);
    return () => window.removeEventListener("pointerdown", onDown);
  });

  const close = (which: Which) => {
    show(null);
    window.setTimeout(() => root.current?.querySelector<HTMLButtonElement>(`[data-chip="${which}"]`)?.focus(), 0);
  };

  return (
    <div ref={root} className="relative flex flex-wrap items-center gap-1.5" role="group" aria-label={t.about}>
      <Chip which="model" open={open === "model"} onToggle={() => show(open === "model" ? null : "model")} icon={<span aria-hidden className="size-2 rounded-full" style={{ background: MODEL_COLOR[model] }} />}>
        <span className="sr-only">{t.model}: </span>{t.modelN.replace("{l}", MODELS[model].letter)}
      </Chip>
      <Chip which="date" open={open === "date"} onToggle={() => show(open === "date" ? null : "date")} icon={<CalendarDays className="size-3.5 max-[420px]:hidden" aria-hidden />}>
        {day ? dayLabel(day) : t.latest}
      </Chip>
      <Chip which="company" open={open === "company"} onToggle={() => show(open === "company" ? null : "company")} icon={<Building2 className="size-3.5 max-[420px]:hidden" aria-hidden />}>
        {company ? company.ticker : t.all}
      </Chip>

      {open === "model" && (
        <Popover label={t.model} onClose={() => close("model")}>
          <ul role="listbox" aria-label={t.model} className="grid gap-0.5">
            {MODEL_ORDER.map((k) => (
              <li key={k}>
                <Option selected={k === model} onClick={() => { onChange({ model: TO_SERVER[k], date: ctx.date && calendar[k]?.includes(ctx.date) ? ctx.date : null }); close("model"); }}>
                  <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: MODEL_COLOR[k] }} />
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium text-foreground">{t.modelN.replace("{l}", MODELS[k].letter)} · {MODELS[k].label}</span>
                    <span className="block text-[12px] text-muted-foreground">{MODELS[k].hint}{MODELS[k].early ? t.early : ""}</span>
                  </span>
                </Option>
              </li>
            ))}
          </ul>
        </Popover>
      )}
      {open === "date" && (
        <Popover label={t.day} onClose={() => close("date")} wide>
          <DayPicker
            dates={calendar[model] ?? []}
            value={day}
            onPick={(d) => { onChange({ date: d }); close("date"); }}
            onLatest={() => { onChange({ date: null }); close("date"); }}
          />
        </Popover>
      )}
      {open === "company" && (
        <Popover label={t.company} onClose={() => close("company")}>
          <ul role="listbox" aria-label={t.company} className="grid max-h-72 gap-0.5 overflow-y-auto overscroll-contain">
            <li>
              <Option selected={!company} onClick={() => { onChange({ company: null }); close("company"); }}>
                <Layers className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                <span className="font-medium text-foreground">{t.all}</span>
              </Option>
            </li>
            {companies.map((c) => (
              <li key={c.ticker}>
                <Option selected={c.ticker === company?.ticker} onClick={() => { onChange({ company: c.ticker }); close("company"); }}>
                  <span className="num w-12 shrink-0 font-semibold text-foreground">{c.ticker}</span>
                  <span className="min-w-0 truncate text-[12.5px] text-muted-foreground">{arabic ? c.nameAr ?? c.nameEn : c.nameEn}</span>
                </Option>
              </li>
            ))}
          </ul>
        </Popover>
      )}
    </div>
  );
}

function Chip({ which, open, onToggle, icon, children }: { which: Exclude<Which, null>; open: boolean; onToggle: () => void; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <button
      type="button"
      data-chip={which}
      onClick={onToggle}
      aria-expanded={open}
      aria-haspopup="dialog"
      className={cn(
        "inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 text-[12.5px] max-[420px]:gap-1 max-[420px]:px-2.5 font-medium whitespace-nowrap transition-colors focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:min-h-11",
        open ? "border-primary/50 bg-surface-3 text-foreground" : "border-border bg-surface-1 text-text-2 hover:bg-surface-2 hover:text-foreground",
      )}
    >
      {icon}
      {children}
      <ChevronDown className={cn("size-3.5 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
    </button>
  );
}

function Popover({ label, onClose, wide, children }: { label: string; onClose: () => void; wide?: boolean; children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const first = ref.current?.querySelector<HTMLElement>("[aria-selected='true'], button:not([disabled])");
    first?.focus();
  }, []);
  return (
    <div
      ref={ref}
      role="dialog"
      aria-label={label}
      data-dalil-popover
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          e.nativeEvent.stopImmediatePropagation();
          onClose();
        }
      }}
      className={cn("dalil-rise absolute top-full left-0 z-20 mt-1.5 rounded-2xl border border-border bg-popover p-1.5 shadow-xl", wide ? "w-[19rem]" : "w-[18rem]", "max-w-[calc(100vw-2rem)]")}
    >
      {children}
    </div>
  );
}

function Option({ selected, onClick, children }: { selected: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      role="option"
      aria-selected={selected}
      onClick={onClick}
      className={cn("flex min-h-11 w-full items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-start text-[13px] hover:bg-surface-2 focus-visible:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none", selected && "bg-surface-3")}
    >
      {children}
      {selected ? <Check className="ms-auto size-4 shrink-0 text-accent-ink" aria-hidden /> : <span className="ms-auto size-4 shrink-0" />}
    </button>
  );
}


/** A month calendar where only prediction days can be picked. */
function DayPicker({ dates, value, onPick, onLatest }: { dates: string[]; value: string | null; onPick: (d: string) => void; onLatest: () => void }) {
  const valid = useMemo(() => new Set(dates), [dates]);
  const t = useChipText();
  const months = useMemo(() => [...new Set(dates.map((d) => d.slice(0, 7)))], [dates]);
  const [month, setMonth] = useState(() => (value ?? dates[dates.length - 1] ?? "2022-06-01").slice(0, 7));
  const titleId = useId();
  const i = months.indexOf(month);
  const [y, m] = month.split("-").map(Number);
  const first = new Date(Date.UTC(y, m - 1, 1));
  const daysIn = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const cells: (string | null)[] = [...Array(first.getUTCDay()).fill(null), ...Array.from({ length: daysIn }, (_, d) => `${month}-${String(d + 1).padStart(2, "0")}`)];
  const count = dates.filter((d) => d.startsWith(month)).length;

  if (!dates.length) return <p className="p-3 text-[13px] text-muted-foreground">{t.none}</p>;
  return (
    <div className="p-1.5">
      <div className="mb-1 flex items-center justify-between">
        <button type="button" aria-label={t.prevMonth} disabled={i <= 0} onClick={() => setMonth(months[i - 1])} className="inline-flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-30 pointer-coarse:size-11">
          <ChevronLeft className="size-4" aria-hidden />
        </button>
        <p id={titleId} className="text-[13px] font-semibold text-foreground" aria-live="polite">{fmtMonth(month)}</p>
        <button type="button" aria-label={t.nextMonth} disabled={i < 0 || i >= months.length - 1} onClick={() => setMonth(months[i + 1])} className="inline-flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-30 pointer-coarse:size-11">
          <ChevronRight className="size-4" aria-hidden />
        </button>
      </div>
      <div role="grid" aria-labelledby={titleId} className="grid grid-cols-7 gap-0.5 text-center">
        {t.week.map((w) => <span key={w} role="columnheader" className="py-1 text-[11px] font-medium text-muted-foreground">{w}</span>)}
        {cells.map((d, k) =>
          d === null ? <span key={`e${k}`} /> : valid.has(d) ? (
            <button
              key={d}
              type="button"
              role="gridcell"
              aria-selected={d === value}
              aria-label={dayLabel(d)}
              onClick={() => onPick(d)}
              className={cn("num h-9 rounded-lg text-[12.5px] font-medium focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none", d === value ? "bg-primary-hover text-primary-foreground" : "text-foreground hover:bg-surface-3")}
            >
              {Number(d.slice(8))}
            </button>
          ) : (
            <span key={d} aria-hidden className="num flex h-9 items-center justify-center text-[12.5px] text-muted-foreground/40">{Number(d.slice(8))}</span>
          ),
        )}
      </div>
      <div className="mt-1.5 flex items-center justify-between gap-2 border-t border-border pt-1.5">
        <p className="ps-1 text-[11.5px] text-muted-foreground">{t.count(count)}</p>
        <button type="button" onClick={onLatest} className="min-h-9 rounded-lg px-2.5 text-[12.5px] font-medium text-link hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:min-h-11">
          {t.latest}
        </button>
      </div>
    </div>
  );
}
