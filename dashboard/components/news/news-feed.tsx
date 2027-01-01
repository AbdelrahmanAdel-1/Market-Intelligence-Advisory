import Link from "next/link";
import { bi } from "@/lib/bi";
import { cn } from "@/lib/utils";

/** Removable chips for the active filters (plain links: work without JS). */
export function ActiveFilters({ chips }: { chips: { label: string; href: string }[] }) {
  if (!chips.length) return null;
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label={bi("Active filters", "عوامل التصفية النشطة")}>
      {chips.map((c) => (
        <li key={c.label}>
          <Link href={c.href} scroll={false} className="inline-flex h-6 items-center gap-1 rounded-md bg-surface-3 px-2 text-[12px] text-text-2 hover:text-foreground" aria-label={bi(`Remove filter: ${c.label}`, `أزل عامل التصفية: ${c.label}`)}>
            {c.label}
            <span aria-hidden className="text-subtle">
              ×
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function Pagination({ page, pages, href }: { page: number; pages: number; href: (p: number) => string }) {
  if (pages <= 1) return null;
  const nums = [...new Set([1, page - 1, page, page + 1, pages].filter((p) => p >= 1 && p <= pages))].sort((a, b) => a - b);
  const item = "tap inline-flex h-8 min-w-8 items-center justify-center rounded-md border border-border px-2.5 text-[13px]";
  return (
    <nav aria-label={bi("Pages", "الصفحات")} className="flex flex-wrap items-center gap-1">
      {page > 1 ? (
        <Link href={href(page - 1)} className={cn(item, "text-text-2 hover:border-border-strong")}>
          {bi("Previous", "السابق")}
        </Link>
      ) : (
        <span className={cn(item, "text-subtle opacity-60")} aria-disabled="true">
          {bi("Previous", "السابق")}
        </span>
      )}
      {nums.map((p, i) => (
        <span key={p} className="flex items-center gap-1">
          {i > 0 && p - nums[i - 1] > 1 && <span className="px-1 text-subtle">…</span>}
          <Link href={href(p)} aria-current={p === page ? "page" : undefined} className={cn(item, "num", p === page ? "border-primary/60 bg-surface-3 text-foreground" : "text-text-2 hover:border-border-strong")}>
            {p}
          </Link>
        </span>
      ))}
      {page < pages ? (
        <Link href={href(page + 1)} className={cn(item, "text-text-2 hover:border-border-strong")}>
          {bi("Next", "التالي")}
        </Link>
      ) : (
        <span className={cn(item, "text-subtle opacity-60")} aria-disabled="true">
          {bi("Next", "التالي")}
        </span>
      )}
    </nav>
  );
}
