import Link from "next/link";
import { cn } from "@/lib/utils";

export type SegmentOption = { value: string; label: string; hint?: string; href: string; icon?: React.ReactNode; badge?: string };

/**
 * A row of buttons that switch the view through the URL, so it works without client code and a
 * view can be linked to. The current one is marked for screen readers with aria-current.
 */
export function Segmented({ label, options, value, className }: { label: string; options: SegmentOption[]; value: string; className?: string }) {
  return (
    <nav aria-label={label} className={cn("inline-flex w-full flex-wrap gap-1 rounded-lg border border-border bg-surface-1 p-1 main-sm:w-auto", className)}>
      {options.map((o) => {
        const current = o.value === value;
        return (
          <Link
            key={o.value}
            href={o.href}
            scroll={false}
            aria-current={current ? "page" : undefined}
            className={cn(
              "flex min-w-0 flex-1 items-center gap-2.5 rounded-md px-3.5 py-2 text-left transition-colors main-sm:flex-none",
              current ? "bg-[var(--series-news)] text-white shadow-sm" : "text-foreground hover:bg-surface-2",
            )}
          >
            {o.icon}
            <span className="min-w-0">
              <span className="flex flex-wrap items-center gap-1.5 text-dense font-semibold">
                {o.label}
                {o.badge && <span className={cn("rounded-sm border border-dashed px-1.5 text-[11px] font-medium", current ? "border-white/60 text-white" : "border-border-strong text-muted-foreground")}>{o.badge}</span>}
              </span>
              {o.hint && <span className={cn("block text-caption", current ? "text-white/85" : "text-muted-foreground")}>{o.hint}</span>}
            </span>
          </Link>
        );
      })}
    </nav>
  );
}
