import { CalendarRange, Info, MoveHorizontal } from "lucide-react";
import { date as fmtDate } from "@/lib/format";
import { MODELS, outsideLabel, PERIOD_LABEL, studyLabel } from "@/lib/models";
import type { ModelContext, SearchParams } from "@/lib/model-context";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";
import { DatePicker } from "./date-picker";
import { ModelSwitch } from "./model-switch";

/** Query string of the current params without `date` (the picker sets it). */
function queryOf(params: SearchParams) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    const value = Array.isArray(v) ? v[0] : v;
    if (value != null && k !== "date" && k !== "view") q.set(k, value);
  }
  return q.toString();
}

/** Study, model, period and number of days: shown beside every result. */
export function StudyChips({ ctx, className }: { ctx: ModelContext; className?: string }) {
  const m = MODELS[ctx.model];
  const period = ctx.period ? ctx.entry.periods.find((p) => p.key === ctx.period) : null;
  const t = useTranslations("context");
  return (
    <ul className={cn("flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground", className)} aria-label={t("covers")}>
      <li className="inline-flex items-center gap-1"><CalendarRange className="size-3.5" aria-hidden />{studyLabel()}</li>
      <li aria-hidden>·</li>
      <li>{t("modelDays", { letter: m.letter, count: ctx.entry.dates.length })}</li>
      <li aria-hidden>·</li>
      <li>
        {period ? t("period", { period: PERIOD_LABEL[period.key], from: fmtDate(period.first), to: fmtDate(period.last), count: period.dates }) : outsideLabel()}
      </li>
    </ul>
  );
}

/**
 * The shared context row on model-based pages: the model switch, the prediction date (valid days only),
 * and what the results cover. When the asked-for date is not a prediction day of this model, it says so.
 */
export function ContextBar({ ctx, path, params, showDate = true, dates, children }: { ctx: ModelContext; path: string; params: SearchParams; showDate?: boolean; dates?: string[]; children?: React.ReactNode }) {
  const m = MODELS[ctx.model];
  const t = useTranslations("context");
  return (
    <div className="mb-6 grid gap-3" data-tour="context">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <ModelSwitch path={path} params={params} value={ctx.model} />
        {showDate && (
          <div className="grid gap-1">
            <span className="text-caption text-muted-foreground">{t("predictionDate")}</span>
            <DatePicker path={path} query={queryOf(params)} dates={dates ?? ctx.entry.dates} current={ctx.date} label={t("predictionDate")} />
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <StudyChips ctx={ctx} />
        {children}
      </div>
      {ctx.moved && (
        <p role="status" className="flex items-start gap-2 rounded-md border border-border bg-surface-2 px-3 py-2 text-dense text-text-2">
          <MoveHorizontal className="mt-0.5 size-4 shrink-0 text-accent-ink" aria-hidden />
          <span>
            {t.rich("moved", { letter: m.letter, from: fmtDate(ctx.moved.from), to: fmtDate(ctx.moved.to), b: (c) => <span className="font-semibold text-foreground">{c}</span> })}
          </span>
        </p>
      )}
    </div>
  );
}

/** A short line that sits under a result: model, period and number of days it covers. */
export function ResultScope({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <p className={cn("flex items-start gap-1.5 text-caption text-muted-foreground", className)}>
      <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}
