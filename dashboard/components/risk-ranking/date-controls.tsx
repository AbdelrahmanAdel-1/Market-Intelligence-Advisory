import Form from "next/form";
import Link from "next/link";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

/** A day without a session gives the last session before it (or the first one available). */
export function pickDate(param: string | string[] | undefined, dates: string[]) {
  const wanted = typeof param === "string" && /^\d{4}-\d{2}-\d{2}$/.test(param) ? param : null;
  const index = Math.max(0, wanted ? dates.findLastIndex((d) => d <= wanted) : dates.length - 1);
  return { wanted, index, current: dates[index] };
}

const control = "inline-flex h-8 items-center gap-1 rounded-md border border-border px-2.5 text-[13px] font-medium text-foreground transition-colors hover:border-border-strong";

/** Previous / date / next for pages that show one risk-ranking session. `keep` holds other URL params. */
export function DateControls({ path, dates, index, keep = {} }: { path: string; dates: string[]; index: number; keep?: Record<string, string> }) {
  const href = (d: string) => `${path}?${new URLSearchParams({ ...keep, date: d })}`;
  const step = (to: number, label: string, icon: React.ReactNode, after = false) =>
    dates[to] && to !== index ? (
      <Link href={href(dates[to])} scroll={false} className={control}>
        {!after && icon}
        {label}
        {after && icon}
      </Link>
    ) : (
      <span aria-disabled="true" className={cn(control, "cursor-not-allowed text-muted-foreground hover:border-border")}>
        {!after && icon}
        {label}
        {after && icon}
      </span>
    );
  return (
    <div className="flex flex-wrap items-center gap-2">
      {step(index - 1, "Previous", <ChevronLeft className="size-3.5" aria-hidden />)}
      <Form action={path} scroll={false} className="flex items-center gap-2">
        {Object.entries(keep).map(([name, value]) => (
          <input key={name} type="hidden" name={name} value={value} />
        ))}
        <label htmlFor="risk-date" className="sr-only">Date</label>
        <input
          key={dates[index]}
          id="risk-date"
          name="date"
          type="date"
          min={dates[0]}
          max={dates[dates.length - 1]}
          defaultValue={dates[index]}
          className="num h-8 rounded-md border border-border bg-surface-1 px-2 text-[13px] text-foreground scheme-light dark:scheme-dark"
        />
        <button type="submit" className={control}>Show</button>
      </Form>
      {step(index + 1, "Next", <ChevronRight className="size-3.5" aria-hidden />, true)}
      {step(dates.length - 1, "Latest", null)}
    </div>
  );
}
