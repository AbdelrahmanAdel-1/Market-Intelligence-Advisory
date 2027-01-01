"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";
import { Loader2, Plus, X } from "lucide-react";
import { LineKey } from "@/components/charts/chart-parts";
import { COMPANY_STYLE, MAX_COMPARE } from "@/lib/compare";
import { bi } from "@/lib/bi";

/** Choose 2 or 3 companies; the choice lives in ?companies= so a reload or a shared link keeps it. */
export function CompanyPicker({ selected, options }: { selected: string[]; options: { ticker: string; name: string }[] }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const name = new Map(options.map((o) => [o.ticker, o.name]));
  const go = (next: string[]) => {
    const q = new URLSearchParams(params?.toString());
    if (next.length) q.set("companies", next.join(","));
    else q.delete("companies");
    if (next[0]) q.set("company", next[0]);
    start(() => router.push(`${pathname}?${q.toString()}`, { scroll: false }));
  };
  const rest = options.filter((o) => !selected.includes(o.ticker));
  return (
    <div className="flex flex-wrap items-center gap-2" aria-busy={pending || undefined}>
      <span className="sr-only" id="compare-picked">{bi("Companies compared", "الشركات المقارَنة")}</span>
      <ul className="flex flex-wrap items-center gap-2" aria-labelledby="compare-picked">
        {selected.map((t, k) => (
          <li key={t} className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-surface-1 pr-1 pl-2.5 text-[13px]">
            <LineKey series={COMPANY_STYLE[k]} />
            <span className="font-semibold text-foreground">{t}</span>
            <span className="hidden max-w-[14rem] truncate text-muted-foreground main-sm:inline">{name.get(t)}</span>
            <button
              type="button"
              onClick={() => go(selected.filter((s) => s !== t))}
              className="grid size-7 place-items-center rounded-[5px] text-muted-foreground transition-colors hover:bg-surface-3 hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
              aria-label={bi(`Remove ${t} from the comparison`, `أزل ${t} من المقارنة`)}
            >
              <X className="size-3.5" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
      {selected.length < MAX_COMPARE && (
        <label className="relative inline-flex h-9 items-center gap-1.5 rounded-md border border-dashed border-border-strong bg-surface-1 px-2.5 text-[13px] font-medium text-foreground focus-within:outline-2 focus-within:outline-ring">
          <Plus className="size-4 text-muted-foreground" aria-hidden />
          <span>{bi("Add a company", "أضف شركة")}</span>
          <select
            className="absolute inset-0 cursor-pointer opacity-0"
            value=""
            onChange={(e) => e.target.value && go([...selected, e.target.value])}
            aria-label={bi(`Add a company to compare (${selected.length} of ${MAX_COMPARE} chosen)`, `أضف شركة للمقارنة (اختيرت ${selected.length} من ${MAX_COMPARE})`)}
          >
            <option value="">{bi("Choose…", "اختر…")}</option>
            {rest.map((o) => (
              <option key={o.ticker} value={o.ticker}>{o.ticker}: {o.name}</option>
            ))}
          </select>
        </label>
      )}
      {pending && <Loader2 className="size-4 text-muted-foreground motion-safe:animate-spin" aria-label={bi("Loading", "جارٍ التحميل")} />}
      <span className="text-caption text-muted-foreground">{selected.length < 2 ? bi(`Choose ${2 - selected.length === 1 ? "one more" : "two"} to compare (up to ${MAX_COMPARE}).`, `اختر ${2 - selected.length === 1 ? "شركة أخرى" : "شركتين"} للمقارنة (حتى ${MAX_COMPARE}).`) : bi(`${selected.length} of ${MAX_COMPARE}`, `${selected.length} من ${MAX_COMPARE}`)}</span>
    </div>
  );
}
