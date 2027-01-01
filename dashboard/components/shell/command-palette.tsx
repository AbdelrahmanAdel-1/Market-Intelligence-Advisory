"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Grid3x3, Search, Star } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { toggleTicker, useWatchlists } from "@/lib/local-store";
import { ACCOUNT_NAV, NAV_GROUPS, type NavItem } from "./nav";

/** Pages reached through a tab rather than the sidebar, so search finds them by name too. */
const EXTRA_PAGES: (NavItem & { group: string | null })[] = [
  { href: "/risk-ranking/heatmap", id: "heatmap", label: "Volatility heatmap", icon: Grid3x3, keywords: "heatmap weekly volatility calendar rankings", group: null },
];

export interface PaletteCompany {
  ticker: string;
  nameEn: string | null;
  nameAr: string | null;
  articles: number;
}

export function CommandPalette({ companies }: { companies: PaletteCompany[] }) {
  const [open, setOpenState] = useState(false);
  // Focus goes back where it was when the palette closes (Esc, a choice, or Ctrl+K again): bug hunt round 2.
  const opener = useRef<HTMLElement | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const setOpen = (next: boolean | ((o: boolean) => boolean)) =>
    setOpenState((o) => {
      const v = typeof next === "function" ? next(o) : next;
      if (v && !o) opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (!v && o) {
        const back = opener.current && opener.current.isConnected && opener.current !== document.body ? opener.current : trigger.current;
        window.setTimeout(() => back?.focus(), 0);
      }
      return v;
    });
  const [query, setQuery] = useState("");
  const router = useRouter();
  const { lists, setLists } = useWatchlists();
  const t = useTranslations();
  const ar = useLocale() === "ar";

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const go = (href: string) => {
    setOpen(false);
    router.push(href);
  };

  return (
    <>
      <button
        ref={trigger}
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-8 w-full min-w-9 max-w-[280px] items-center gap-2 rounded-lg border border-border bg-surface-1 px-2.5 text-[13px] text-muted-foreground hover:border-border-strong hover:text-foreground"
      >
        <Search className="size-4 text-subtle" />
        <span className="truncate">{t("palette.button")}</span>
        <kbd dir="ltr" className="ms-auto hidden shrink-0 rounded border border-border px-1.5 font-sans text-[11px] leading-[18px] whitespace-nowrap text-subtle sm:inline">Ctrl K</kbd>
      </button>
      <CommandDialog open={open} onOpenChange={setOpen} title={t("palette.title")} description={t("palette.description")}>
        {/* cmdk needs its <Command> root (store context); this shadcn CommandDialog doesn't add one. */}
        <Command>
          <CommandInput placeholder={t("palette.placeholder")} value={query} onValueChange={setQuery} />
          <CommandList>
            <CommandEmpty>{t("palette.empty")}</CommandEmpty>
            <CommandGroup heading={t("palette.companies")}>
              {companies.map((c) => (
                <CommandItem
                  key={c.ticker}
                  value={`${c.ticker} ${c.nameEn ?? ""} ${c.nameAr ?? ""}`}
                  onSelect={() => go(`/companies/${c.ticker}`)}
                >
                  <span className="num w-14 shrink-0 font-semibold">{c.ticker}</span>
                  <span className="truncate">{(ar ? c.nameAr : c.nameEn) ?? c.nameEn ?? ""}</span>
                  {!ar && c.nameAr && (
                    <span dir="rtl" lang="ar" className="ar ms-auto truncate text-muted-foreground">
                      {c.nameAr}
                    </span>
                  )}
                </CommandItem>
              ))}
            </CommandGroup>
            {/* Watchlist actions appear once a search is typed, so the empty palette stays short. */}
            {query.trim().length >= 2 && lists.length > 0 && (
              <CommandGroup heading={t("palette.watchlists")}>
                {lists.flatMap((l) =>
                  companies.map((c) => {
                    const has = l.tickers.includes(c.ticker);
                    return (
                      <CommandItem
                        key={`${l.id}-${c.ticker}`}
                        value={`watch ${c.ticker} ${c.nameEn ?? ""} ${c.nameAr ?? ""} ${l.name}`}
                        onSelect={() => {
                          setLists(toggleTicker(lists, l.id, c.ticker)[0]);
                          setOpen(false);
                        }}
                      >
                        <Star className={has ? "size-4 fill-current text-accent-ink" : "size-4 text-subtle"} />
                        <span className="truncate">
                          {t.rich(has ? "palette.remove" : "palette.add", { ticker: () => <span className="num font-semibold">{c.ticker}</span>, list: l.name })}
                        </span>
                      </CommandItem>
                    );
                  }),
                )}
              </CommandGroup>
            )}
            <CommandGroup heading={t("palette.pages")}>
              {NAV_GROUPS.flatMap((g) => g.items.map((item) => ({ ...item, group: g.id ? t(`nav.groups.${g.id}`) : null }))).concat(EXTRA_PAGES).concat(ACCOUNT_NAV.map((item) => ({ ...item, group: null as string | null }))).map((item) => (
                <CommandItem key={item.href} value={`page ${item.group ?? ""} ${t(`nav.${item.id}`)} ${item.label} ${item.keywords ?? ""}`} onSelect={() => go(item.href)}>
                  <item.icon className="size-4 text-subtle" />
                  {item.group ? <span><span className="text-muted-foreground">{item.group} · </span>{t(`nav.${item.id}`)}</span> : t(`nav.${item.id}`)}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </CommandDialog>
    </>
  );
}
