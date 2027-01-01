import { Check, CircleAlert, X } from "lucide-react";
import type { Route } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";

const STYLE: Record<Route, { icon: typeof Check; cls: string; title: string }> = {
  PASS: { icon: Check, cls: "border-border bg-surface-2 text-text-2", title: "PASS: feeds the news features" },
  REVIEW: { icon: CircleAlert, cls: "border-warn/40 bg-warn-bg text-warn", title: "REVIEW: held for a human check; excluded from features" },
  REJECT: { icon: X, cls: "border-neg/40 bg-neg-bg text-neg", title: "Rejected: failed a quality check; never used by the models" },
};

/** Guardrail route. Status colour always ships with an icon and the word (never colour alone). */
export function RouteChip({ route, className }: { route: Route; className?: string }) {
  const s = STYLE[route];
  const Icon = s.icon;
  return (
    <span title={s.title} className={cn("inline-flex h-5 shrink-0 items-center gap-1 rounded-sm border px-1.5 text-[11px] font-semibold tracking-[0.01em]", s.cls, className)}>
      <Icon className="size-3" aria-hidden strokeWidth={2.5} />
      {route}
    </span>
  );
}
