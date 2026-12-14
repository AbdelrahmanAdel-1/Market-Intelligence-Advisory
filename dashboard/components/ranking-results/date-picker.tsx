"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";
import { date } from "@/lib/format";

/** Ranking-date picker; updates ?date= so the view is shareable. */
export function DatePicker({ dates, selected }: { dates: string[]; selected: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  return (
    <label className="flex items-center gap-2 text-caption text-muted-foreground">
      <span>Ranking date</span>
      <select
        value={selected}
        disabled={pending}
        onChange={(e) => {
          const next = new URLSearchParams(params);
          next.set("date", e.target.value);
          start(() => router.replace(`${pathname}?${next.toString()}#ranked-list`, { scroll: false }));
        }}
        className="num h-8 rounded-md border border-border bg-surface-1 px-2 text-[13px] text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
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
