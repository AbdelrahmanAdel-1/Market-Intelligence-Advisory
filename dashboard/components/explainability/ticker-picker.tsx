"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";

export interface PickerOption {
  ticker: string;
  name: string;
  rank: number;
  inPortfolio: boolean;
}

/** Choose the stock for the waterfall; writes ?ticker= so the view can be shared. */
export function TickerPicker({ options, value }: { options: PickerOption[]; value: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const set = (t: string) => {
    const next = new URLSearchParams(params);
    next.set("ticker", t);
    start(() => router.replace(`${pathname}?${next.toString()}#waterfall`, { scroll: false }));
  };
  const top = options.filter((o) => o.inPortfolio);
  const rest = options.filter((o) => !o.inPortfolio);
  const item = (o: PickerOption) => (
    <SelectItem key={o.ticker} value={o.ticker}>
      <span className="num w-8 text-subtle">#{o.rank}</span>
      <span className="num font-medium">{o.ticker}</span>
      <span className="max-w-[180px] truncate text-muted-foreground">{o.name}</span>
    </SelectItem>
  );
  return (
    <Select value={value} onValueChange={set}>
      <SelectTrigger size="sm" className="h-8 min-w-[150px] bg-surface-1" aria-label="Stock to explain" aria-busy={pending}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper" align="end" className="max-h-80">
        <SelectGroup>
          <SelectLabel>In the portfolio</SelectLabel>
          {top.map(item)}
        </SelectGroup>
        <SelectGroup>
          <SelectLabel>Rest of the universe</SelectLabel>
          {rest.map(item)}
        </SelectGroup>
      </SelectContent>
    </Select>
  );
}
