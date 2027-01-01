"use client";

import Link from "next/link";
import { useTheme } from "next-themes";
import { useLocale, useTranslations } from "next-intl";
import { useState, useSyncExternalStore } from "react";
import { Keyboard, LogOut, Menu, Moon, Sun, User } from "lucide-react";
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
import { authClient } from "@/lib/auth/client";
import { initials } from "@/lib/local-store";
import { cn } from "@/lib/utils";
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
  const t = useTranslations("shell");
  const mounted = useMounted();
  const dark = !mounted || resolvedTheme !== "light";
  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={() => setTheme(dark ? "light" : "dark")}
      aria-label={dark ? t("toLight") : t("toDark")}
      title={dark ? t("lightTheme") : t("darkTheme")}
    >
      {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </Button>
  );
}

// ── user menu ──────────────────────────────────────────────────────────────
export type MenuUser = { name: string; email: string; image: string | null };

/** Sign out through the auth server, then a full load of sign-in so no signed-in page stays in memory. */
export async function signOutNow() {
  await authClient.signOut();
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load on purpose: drop every cached signed-in page
  window.location.assign("/sign-in");
}

export function Avatar({ user, className }: { user: MenuUser; className?: string }) {
  const [broken, setBroken] = useState(false);
  return (
    <span className={cn("grid size-8 shrink-0 place-items-center overflow-hidden rounded-full bg-primary-hover text-[12px] font-semibold text-primary-foreground", className)} aria-hidden>
      {user.image && !broken ? (
        // eslint-disable-next-line @next/next/no-img-element -- remote profile photo (e.g. Google), small and not worth optimising
        <img src={user.image} alt="" referrerPolicy="no-referrer" className="size-full object-cover" onError={() => setBroken(true)} />
      ) : (
        initials(user.name)
      )}
    </span>
  );
}

export function UserMenu({ user }: { user: MenuUser }) {
  const { resolvedTheme, setTheme } = useTheme();
  const t = useTranslations("shell");
  const [leaving, setLeaving] = useState(false);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" className="rounded-full hover:ring-2 hover:ring-border-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]">
          <Avatar user={user} />
          <span className="sr-only">{t("accountMenu", { name: user.name })}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel className="flex items-center gap-2.5 py-2">
          <Avatar user={user} className="size-9 text-[13px]" />
          <span className="flex min-w-0 flex-col">
            <span className="truncate">{user.name}</span>
            <span className="truncate text-[12px] font-normal text-muted-foreground">{user.email}</span>
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link href="/settings">
            <User className="size-4" /> {t("profile")}
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => setTheme(resolvedTheme === "light" ? "dark" : "light")}>
          {resolvedTheme === "light" ? <Moon className="size-4" /> : <Sun className="size-4" />}
          {resolvedTheme === "light" ? t("darkTheme") : t("lightTheme")}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => window.setTimeout(() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true })), 0)}>
          <Keyboard className="size-4" /> {t("search")}
          <span className="ms-auto text-[12px] text-subtle" dir="ltr">Ctrl K</span>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled={leaving} onSelect={(e) => { e.preventDefault(); setLeaving(true); void signOutNow(); }}>
          <LogOut className="size-4" /> {leaving ? t("signingOut") : t("signOut")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// ── mobile / tablet navigation drawer ──────────────────────────────────────
export function MobileNav() {
  const [open, setOpen] = useState(false);
  const t = useTranslations("shell");
  const rtl = useLocale() === "ar";
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="ghost" size="icon" className="lg:hidden" aria-label={t("openNav")}>
          <Menu className="size-5" />
        </Button>
      </SheetTrigger>
      <SheetContent side={rtl ? "right" : "left"} className="w-[260px] gap-0 bg-surface-1 p-0">
        <SheetTitle className="flex h-[52px] items-center border-b border-border px-4">
          <Wordmark />
        </SheetTitle>
        <SidebarNav collapsed={false} onNavigate={() => setOpen(false)} />
      </SheetContent>
    </Sheet>
  );
}
