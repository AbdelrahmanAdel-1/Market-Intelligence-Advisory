"use client";

import Link from "next/link";
import { Star } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { listName, toggleTicker, useWatchlists } from "@/lib/local-store";
import { cn } from "@/lib/utils";
import { arN, bi } from "@/lib/bi";

/** Company header "Watch ☆" (design-spec §3.5): add or remove the company in any watchlist. */
export function WatchButton({ ticker }: { ticker: string }) {
  const { lists, setLists } = useWatchlists();
  const inLists = lists.filter((l) => l.tickers.includes(ticker));
  const watched = inLists.length > 0;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className={cn(
            "inline-flex h-8 items-center gap-1.5 rounded-lg border bg-surface-1 px-3 text-[13px] font-medium hover:border-border-strong",
            watched ? "border-primary/60 text-foreground" : "border-border text-text-2",
          )}
        >
          <Star className={cn("size-4", watched && "fill-current text-accent-ink")} aria-hidden />
          {watched ? bi("Watching", "في المتابعة") : bi("Watch", "تابِع")}
          <span className="sr-only">{watched ? bi(` ${ticker}: in ${inLists.length} watchlist${inLists.length === 1 ? "" : "s"}`, ` ${ticker}: في ${arN(inLists.length, "قائمة متابعة", "قوائم متابعة", "قائمتي متابعة")}`) : ` ${ticker}`}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel className="text-[12px] text-subtle">{bi("Your watchlists", "قوائم متابعتك")}</DropdownMenuLabel>
        {lists.map((l) => (
          <DropdownMenuCheckboxItem
            key={l.id}
            checked={l.tickers.includes(ticker)}
            onSelect={(e) => e.preventDefault()}
            onCheckedChange={() => setLists(toggleTicker(lists, l.id, ticker)[0])}
          >
            <span className="truncate">{listName(l)}</span>
            <span className="num ms-auto ps-2 text-[12px] text-subtle">{l.tickers.length}</span>
          </DropdownMenuCheckboxItem>
        ))}
        {lists.length === 0 && <div className="px-2 py-1.5 text-[13px] text-muted-foreground">{bi("No watchlists yet.", "لا قوائم متابعة بعد.")}</div>}
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link href="/watchlists">{bi("Manage watchlists", "إدارة قوائم المتابعة")}</Link>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
