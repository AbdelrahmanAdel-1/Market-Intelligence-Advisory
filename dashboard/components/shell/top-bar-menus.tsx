"use client";

import Link from "next/link";
import { useTheme } from "next-themes";
import { useState, useSyncExternalStore } from "react";
import { Building, Check, ChevronsUpDown, Keyboard, LogOut, Menu, Moon, Sun, User } from "lucide-react";
import { Wordmark } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { signOut } from "@/app/sign-in/actions";
import { SidebarNav } from "./sidebar";

const useMounted = () =>
  useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

// ── theme ──────────────────────────────────────────────────────────────────
export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const mounted = useMounted();
  const dark = !mounted || resolvedTheme !== "light";
  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={() => setTheme(dark ? "light" : "dark")}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      title={dark ? "Light theme" : "Dark theme"}
    >
      {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </Button>
  );
}

// ── workspace switcher (demo organisations) ────────────────────────────────
export const WORKSPACES = [
  { id: "nile-am", name: "Nile Asset Management", plan: "Research desk" },
  { id: "delta-br", name: "Delta Brokerage Research", plan: "Sell-side" },
  { id: "finlab", name: "University research lab", plan: "Academic" },
] as const;
const WS_KEY = "mia.workspace";
const wsListeners = new Set<() => void>();
function readWs(): string {
  try {
    return window.localStorage.getItem(WS_KEY) ?? WORKSPACES[0].id;
  } catch {
    return WORKSPACES[0].id;
  }
}
export function useWorkspace(): [string, (id: string) => void] {
  const id = useSyncExternalStore(
    (cb) => {
      wsListeners.add(cb);
      return () => wsListeners.delete(cb);
    },
    readWs,
    () => WORKSPACES[0].id,
  );
  const set = (next: string) => {
    try {
      window.localStorage.setItem(WS_KEY, next);
    } catch {
      /* ignore */
    }
    wsListeners.forEach((l) => l());
  };
  return [id, set];
}

export function WorkspaceSwitcher() {
  const [id, setId] = useWorkspace();
  const current = WORKSPACES.find((w) => w.id === id) ?? WORKSPACES[0];
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="flex h-8 max-w-[220px] items-center gap-2 rounded-lg px-2 text-left text-[13px] hover:bg-surface-2"
        >
          <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-md bg-tint-violet text-[11px] font-semibold text-accent-ink">
            {current.name
              .split(" ")
              .slice(0, 2)
              .map((w) => w[0])
              .join("")}
          </span>
          <span className="sr-only">Workspace: </span>
          <span className="sr-only truncate font-medium 2xl:not-sr-only">{current.name}</span>
          <ChevronsUpDown className="size-3.5 shrink-0 text-subtle" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuLabel className="text-[12px] text-subtle">Workspaces</DropdownMenuLabel>
        {WORKSPACES.map((w) => (
          <DropdownMenuItem key={w.id} onSelect={() => setId(w.id)} className="gap-2">
            <Building className="size-4 text-subtle" />
            <span className="flex flex-col">
              <span>{w.name}</span>
              <span className="text-[12px] text-muted-foreground">{w.plan}</span>
            </span>
            {w.id === current.id && <Check className="ml-auto size-4 text-accent-ink" aria-label="Current workspace" />}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// ── user menu ──────────────────────────────────────────────────────────────
export function UserMenu() {
  const { resolvedTheme, setTheme } = useTheme();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="grid size-8 place-items-center rounded-full bg-surface-3 text-[12px] font-semibold text-text-2 hover:ring-2 hover:ring-border-strong"
        >
          <span aria-hidden>DA</span>
          <span className="sr-only">Account menu</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel className="flex flex-col">
          <span>Demo analyst</span>
          <span className="text-[12px] font-normal text-muted-foreground">analyst@demo.example</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link href="/settings">
            <User className="size-4" /> Profile and settings
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => setTheme(resolvedTheme === "light" ? "dark" : "light")}>
          {resolvedTheme === "light" ? <Moon className="size-4" /> : <Sun className="size-4" />}
          {resolvedTheme === "light" ? "Dark theme" : "Light theme"}
        </DropdownMenuItem>
        <DropdownMenuItem disabled>
          <Keyboard className="size-4" /> Search: Ctrl K
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <form action={signOut}>
          <DropdownMenuItem asChild>
            <button type="submit" className="w-full">
              <LogOut className="size-4" /> Sign out
            </button>
          </DropdownMenuItem>
        </form>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// ── mobile / tablet navigation drawer ──────────────────────────────────────
export function MobileNav() {
  const [open, setOpen] = useState(false);
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation">
          <Menu className="size-5" />
        </Button>
      </SheetTrigger>
      <SheetContent side="left" className="w-[260px] gap-0 bg-surface-1 p-0">
        <SheetTitle className="flex h-[52px] items-center border-b border-border px-4">
          <Wordmark />
        </SheetTitle>
        <SidebarNav collapsed={false} onNavigate={() => setOpen(false)} />
      </SheetContent>
    </Sheet>
  );
}
