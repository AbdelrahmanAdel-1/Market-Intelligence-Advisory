import Link from "next/link";
import { cn } from "@/lib/utils";

/**
 * Segmented control made of links: each option is a URL with one param changed, so the choice
 * is shareable, works without JS, and agrees with the global context bar that reads the same params.
 */
export function SegmentedLinks({ label, options, current, href, hideLabel = false }: { label: string; hideLabel?: boolean; options: { id: string; label: string }[]; current: string; href: (id: string) => string }) {
  return (
    <div className="grid gap-1.5">
      <span className={cn("text-caption font-medium text-muted-foreground", hideLabel && "sr-only")}>{label}</span>
      <nav aria-label={label} className="flex flex-wrap gap-1">
        {options.map((o) => {
          const active = o.id === current;
          return (
            <Link
              key={o.id}
              href={href(o.id)}
              replace
              scroll={false}
              aria-current={active ? "true" : undefined}
              className={cn(
                "num inline-flex h-8 items-center rounded-md border px-2.5 text-[13px] font-medium transition-colors",
                active
                  ? "border-primary/60 bg-surface-3 text-foreground"
                  : "border-border text-muted-foreground hover:border-border-strong hover:text-foreground",
              )}
            >
              {o.label}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
