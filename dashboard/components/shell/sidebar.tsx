"use client";

import Link, { useLinkStatus } from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useSyncExternalStore } from "react";
import { Loader2, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Wordmark } from "@/components/brand/logo";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { withContext } from "@/lib/context";
import { cn } from "@/lib/utils";
import { NAV_GROUPS, SIDEBAR_COOKIE, type NavItem, isActive } from "./nav";

// ── collapsed state: a per-viewer convenience kept in localStorage, mirrored in a cookie so the server draws the
// sidebar at its final width (no layout shift after the page loads) ───────────
const KEY = "mia.sidebar.collapsed";
function remember(collapsed: boolean) {
  try {
    window.localStorage.setItem(KEY, collapsed ? "1" : "0");
  } catch {
    /* storage blocked: the cookie still keeps it */
  }
  document.cookie = `${SIDEBAR_COOKIE}=${collapsed ? "1" : "0"}; path=/; max-age=31536000; samesite=lax`;
}
const listeners = new Set<() => void>();
function readCollapsed() {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}
/** Dalil's side panel asks for room: while it is open and the page would be too narrow, the sidebar shows collapsed
 * (the viewer's own setting is kept and comes back when Dalil closes). */
const SQUEEZE = "data-dalil-squeeze";
const squeezed = () => document.documentElement.hasAttribute(SQUEEZE);
const shown = () => readCollapsed() || squeezed();

function useCollapsed(initial: boolean): [boolean, () => void] {
  const collapsed = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      window.addEventListener("dalil:layout", cb);
      return () => {
        listeners.delete(cb);
        window.removeEventListener("dalil:layout", cb);
      };
    },
    shown,
    () => initial,
  );
  // A viewer who collapsed the sidebar before the cookie existed: copy the setting over once.
  useEffect(() => {
    try {
      if (readCollapsed() !== initial) remember(readCollapsed());
    } catch {
      /* storage unavailable: ignore */
    }
  }, [initial]);
  const toggle = useCallback(() => {
    try {
      if (squeezed()) {
        // Expanding while Dalil is open is the viewer's choice: the page gets narrower, the sidebar opens.
        document.documentElement.removeAttribute(SQUEEZE);
        remember(false);
      } else {
        remember(!readCollapsed());
      }
    } catch {
      /* storage unavailable: ignore */
    }
    listeners.forEach((l) => l());
    window.dispatchEvent(new Event("dalil:layout"));
  }, []);
  return [collapsed, toggle];
}

// ── nav list ─────────────────────────────────────────────────────────────────
/**
 * Instant feedback for a click, before the server has answered: the clicked item gets the selection bar and a
 * small spinner until its page arrives. useLinkStatus only works inside the Link it reports on.
 */
function Pending({ collapsed }: { collapsed: boolean }) {
  const { pending } = useLinkStatus();
  const t = useTranslations("shell");
  if (!pending) return null;
  return (
    <>
      <span aria-hidden className="absolute inset-y-2 start-0 w-[3px] rounded-e-full bg-primary/70" />
      <Loader2
        aria-hidden
        className={cn("size-3.5 shrink-0 text-accent-ink motion-safe:animate-spin", collapsed ? "absolute top-1 end-1 size-3" : "ms-auto")}
      />
      <span className="sr-only">{t("loading")}</span>
    </>
  );
}

function NavLink({ item, active, collapsed, search, onNavigate }: { item: NavItem; active: boolean; collapsed: boolean; search: URLSearchParams | null; onNavigate?: () => void }) {
  const Icon = item.icon;
  const t = useTranslations("nav");
  const rtl = useLocale() === "ar";
  const label = t(item.id);
  const link = (
    <Link
      href={withContext(item.href, search)}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      aria-label={collapsed ? label : undefined}
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-md px-2.5 text-[13.5px] font-medium text-muted-foreground transition-colors",
        "hover:bg-surface-2 hover:text-foreground",
        active && "bg-surface-3 text-foreground",
        collapsed && "justify-center px-0",
      )}
    >
      {active && <span aria-hidden className="absolute inset-y-2 start-0 w-[3px] rounded-e-full bg-primary" />}
      <Icon className={cn("size-[18px] shrink-0", active ? "text-accent-ink" : "text-subtle group-hover:text-muted-foreground")} />
      {!collapsed && <span className="truncate">{label}</span>}
      <Pending collapsed={collapsed} />
    </Link>
  );
  if (!collapsed) return link;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{link}</TooltipTrigger>
      <TooltipContent side={rtl ? "left" : "right"}>{label}</TooltipContent>
    </Tooltip>
  );
}

function NavList({ collapsed, pathname, search, onNavigate }: { collapsed: boolean; pathname: string; search: URLSearchParams | null; onNavigate?: () => void }) {
  const t = useTranslations();
  return (
    <nav aria-label={t("shell.mainNav")} className="flex flex-1 flex-col gap-4 overflow-y-auto px-3 py-4">
      {NAV_GROUPS.map((group, i) => (
        <div key={group.label ?? `group-${i}`} className="flex flex-col gap-0.5">
          {group.label && (collapsed ? (
            <div aria-hidden className="mx-auto mb-1 h-px w-6 bg-border" />
          ) : (
            <div className="px-2.5 pb-1.5 text-[12px] font-medium text-subtle">{group.id ? t(`nav.groups.${group.id}`) : group.label}</div>
          ))}
          {group.items.map((item) => (
            <NavLink key={item.href} item={item} active={isActive(pathname, item)} collapsed={collapsed} search={search} onNavigate={onNavigate} />
          ))}
        </div>
      ))}
    </nav>
  );
}

function NavListWithParams(props: { collapsed: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const search = useSearchParams();
  return <NavList {...props} pathname={pathname} search={search} />;
}

/** Nav that keeps the URL context (?model, date, company, metric) when switching pages. */
export function SidebarNav(props: { collapsed: boolean; onNavigate?: () => void }) {
  return (
    <Suspense fallback={<NavList {...props} pathname="" search={null} />}>
      <NavListWithParams {...props} />
    </Suspense>
  );
}

export function Sidebar({ initialCollapsed = false }: { initialCollapsed?: boolean }) {
  const [collapsed, toggle] = useCollapsed(initialCollapsed);
  const t = useTranslations("shell");
  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-dvh shrink-0 flex-col border-e border-border bg-surface-1 transition-[width] duration-150 lg:flex",
        collapsed ? "w-16" : "w-[232px]",
      )}
    >
      <div className={cn("flex h-[52px] items-center border-b border-border", collapsed ? "justify-center" : "px-4")}>
        <Link href="/" className="rounded-md focus-visible:outline-offset-4" aria-label={t("home")}>
          <Wordmark collapsed={collapsed} />
        </Link>
      </div>
      <SidebarNav collapsed={collapsed} />
      <button
        type="button"
        onClick={toggle}
        className={cn(
          "flex h-10 items-center gap-3 border-t border-border px-5 text-[13px] text-muted-foreground hover:bg-surface-2 hover:text-foreground",
          collapsed && "justify-center px-0",
        )}
        aria-label={collapsed ? t("expandSidebar") : t("collapseSidebar")}
      >
        {collapsed ? <PanelLeftOpen className="size-4 rtl:-scale-x-100" /> : <PanelLeftClose className="size-4 rtl:-scale-x-100" />}
        {!collapsed && <span>{t("collapse")}</span>}
      </button>
    </aside>
  );
}
