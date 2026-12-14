"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useOptimistic, useTransition } from "react";
import { date } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Ranking-date picker; updates ?date= so the view is shareable. */
export function DatePicker({ dates, selected }: { dates: string[]; selected: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  // Shows the new date at once; the select is never disabled, because that drops keyboard focus.
  const [shown, setShown] = useOptimistic(selected);
  return (
    <label className="flex items-center gap-2 text-caption text-muted-foreground">
      <span>Ranking date</span>
      <select
        value={shown}
        aria-busy={pending}
        onChange={(e) => {
          const value = e.target.value;
          const next = new URLSearchParams(params);
          next.set("date", value);
          start(() => {
            setShown(value);
            router.replace(`${pathname}?${next.toString()}#ranked-list`, { scroll: false });
          });
        }}
        className={cn(
          "num h-8 rounded-md border border-border bg-surface-1 px-2 text-[13px] text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
          pending && "opacity-70",
        )}
      >
        {dates.map((d) => (
          <option key={d} value={d}>
            {date(d)}
          </option>
        ))}
      </select>
    </label>
  );
}
