"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState, useTransition } from "react";
import { CalendarDays, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Calendar } from "@/components/ui/calendar";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { date as fmtDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useLocale, useTranslations } from "next-intl";
import { ar } from "date-fns/locale/ar";

const control =
  "inline-flex h-9 items-center gap-1.5 rounded-md border border-border bg-surface-1 px-2.5 text-[13px] font-medium text-foreground transition-colors hover:border-border-strong disabled:cursor-not-allowed disabled:text-muted-foreground disabled:hover:border-border";

const toIso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const fromIso = (s: string) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};

/**
 * Pick a day from the selected model's prediction days only: previous / next step through valid days, and
 * the calendar disables every other day. The choice goes in ?date= so it survives a reload or a shared link.
 */
export function DatePicker({ path, query, dates, current, label: labelProp, param = "date", hash = "" }: { path: string; query: string; dates: string[]; current: string; label?: string; param?: string; hash?: string }) {
  const router = useRouter();
  const t = useTranslations("context");
  const label = labelProp ?? t("predictionDate");
  const arabic = useLocale() === "ar";
  const [open, setOpen] = useState(false);
  const [pending, start] = useTransition();
  const valid = useMemo(() => new Set(dates), [dates]);
  const index = dates.indexOf(current);
  const go = (d: string) => {
    const p = new URLSearchParams(query);
    p.set(param, d);
    start(() => router.push(`${path}?${p.toString()}${hash}`, { scroll: false }));
  };
  const prev = index > 0 ? dates[index - 1] : null;
  const next = index >= 0 && index < dates.length - 1 ? dates[index + 1] : null;
  return (
    <div className="flex flex-wrap items-center gap-1.5" aria-busy={pending || undefined}>
      <button type="button" className={control} disabled={!prev} onClick={() => prev && go(prev)} aria-label={prev ? t("prev", { label, date: fmtDate(prev) }) : t("noPrev", { label })}>
        <ChevronLeft className="size-4" aria-hidden />
      </button>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button type="button" className={cn(control, "min-w-[10.5rem] justify-between")} aria-label={t("choose", { label, date: fmtDate(current) })}>
            <span className="flex items-center gap-1.5">
              <CalendarDays className="size-4 text-muted-foreground" aria-hidden />
              <span className="num">{fmtDate(current)}</span>
            </span>
            {pending && <Loader2 className="size-3.5 text-muted-foreground motion-safe:animate-spin" aria-hidden />}
          </button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-auto p-0">
          <Calendar
            mode="single"
            locale={arabic ? ar : undefined}
            dir={arabic ? "rtl" : "ltr"}
            numerals="latn"
            selected={fromIso(current)}
            defaultMonth={fromIso(current)}
            startMonth={fromIso(dates[0])}
            endMonth={fromIso(dates[dates.length - 1])}
            captionLayout="dropdown"
            disabled={(d) => !valid.has(toIso(d))}
            onSelect={(d) => {
              if (!d) return;
              setOpen(false);
              go(toIso(d));
            }}
          />
          <p className="border-t border-border px-3 py-2 text-caption text-muted-foreground">{t("onlyDays", { count: dates.length })}</p>
        </PopoverContent>
      </Popover>
      <button type="button" className={control} disabled={!next} onClick={() => next && go(next)} aria-label={next ? t("next", { label, date: fmtDate(next) }) : t("noNext", { label })}>
        <ChevronRight className="size-4" aria-hidden />
      </button>
    </div>
  );
}
