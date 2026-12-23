import { ArrowDown, ArrowUp, Minus } from "lucide-react";
import { DASH, polarity } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Signed change. Color is never the only cue: an arrow icon and a +/− sign always
 * accompany it (color-blind safe). `invert` for metrics where lower is better.
 */
export function Delta({
  value,
  format,
  invert = false,
  className,
  showIcon = true,
  label,
}: {
  value: number | null | undefined;
  format: (v: number) => string;
  invert?: boolean;
  className?: string;
  showIcon?: boolean;
  /** Accessible description, e.g. "News contribution to annualised return". */
  label?: string;
}) {
  const p = polarity(value);
  if (p === "none") {
    return (
      <span className={cn("num text-subtle", className)} aria-label={label ? `${label}: no data` : "No data"}>
        {DASH}
      </span>
    );
  }
  const good = p === "zero" ? null : (p === "pos") !== invert;
  const Icon = p === "pos" ? ArrowUp : p === "neg" ? ArrowDown : Minus;
  return (
    <span
      className={cn(
        "num inline-flex items-center gap-0.5 font-medium whitespace-nowrap",
        good === true && "text-pos",
        good === false && "text-neg",
        good === null && "text-muted-foreground",
        className,
      )}
      aria-label={label ? `${label}: ${format(value!)}` : undefined}
    >
      {showIcon && <Icon className="size-3.5 shrink-0" aria-hidden strokeWidth={2.25} />}
      {format(value!)}
    </span>
  );
}
