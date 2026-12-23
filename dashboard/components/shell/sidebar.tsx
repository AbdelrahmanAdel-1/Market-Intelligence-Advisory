"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useSyncExternalStore } from "react";
import { PanelLeftClose, PanelLeftOpen, Sparkle } from "lucide-react";
import { Wordmark } from "@/components/brand/logo";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { withContext } from "@/lib/context";
import { cn } from "@/lib/utils";
import { NAV_GROUPS, type NavItem, WORKSPACE_NAV, isActive } from "./nav";

// ── collapsed state: a per-viewer convenience kept in localStorage ───────────
const KEY = "mia.sidebar.collapsed";
const listeners = new Set<() => void>();
function readCollapsed() {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}
function useCollapsed(): [boolean, () => void] {
  const collapsed = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    readCollapsed,
    () => false,
  );
  const toggle = useCallback(() => {
    try {
      window.localStorage.setItem(KEY, readCollapsed() ? "0" : "1");
    } catch {
      /* storage unavailable: ignore */
    }
    listeners.forEach((l) => l());
  }, []);
  return [collapsed, toggle];
}

// ── nav list ─────────────────────────────────────────────────────────────────
function NavLink({ item, active, collapsed, search, onNavigate }: { item: NavItem; active: boolean; collapsed: boolean; search: URLSearchParams | null; onNavigate?: () => void }) {
  const Icon = item.icon;
  const link = (
    <Link
      href={withContext(item.href, search)}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-md px-2.5 text-[13.5px] font-medium text-muted-foreground transition-colors",
        "hover:bg-surface-2 hover:text-foreground",
        active && "bg-surface-3 text-foreground",
        collapsed && "justify-center px-0",
      )}
    >
      {active && <span aria-hidden className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-primary" />}
      <Icon className={cn("size-[18px] shrink-0", active ? "text-accent-ink" : "text-subtle group-hover:text-muted-foreground")} />
      {!collapsed && <span className="truncate">{item.label}</span>}
      {!collapsed && item.core && (
        <span className="ml-auto flex shrink-0 items-center text-accent-ink" title="Core research view">
          <Sparkle className="size-3.5 fill-current" aria-hidden />
          <span className="sr-only">(core research view)</span>
        </span>
      )}
    </Link>
  );
  if (!collapsed) return link;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{link}</TooltipTrigger>
      <TooltipContent side="right">{item.label}</TooltipContent>
    </Tooltip>
  );
}

function NavList({ collapsed, pathname, search, onNavigate }: { collapsed: boolean; pathname: string; search: URLSearchParams | null; onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 py-4">
      {NAV_GROUPS.map((group) => (
        <div key={group.label} className="flex flex-col gap-0.5">
          {collapsed ? (
            <div aria-hidden className="mx-auto mb-1 h-px w-6 bg-border" />
          ) : (
            <div className="px-2.5 pb-1.5 text-[12px] font-medium text-subtle">{group.label}</div>
          )}
          {group.items.map((item) => (
            <NavLink key={item.href} item={item} active={isActive(pathname, item.href)} collapsed={collapsed} search={search} onNavigate={onNavigate} />
          ))}
        </div>
      ))}
      <div className="mt-auto flex flex-col gap-0.5 border-t border-border pt-4">
        {WORKSPACE_NAV.map((item) => (
          <NavLink key={item.href} item={item} active={isActive(pathname, item.href)} collapsed={collapsed} search={search} onNavigate={onNavigate} />
        ))}
      </div>
    </nav>
  );
}

function NavListWithParams(props: { collapsed: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const search = useSearchParams();
  return <NavList {...props} pathname={pathname} search={search} />;
}

/** Nav that keeps the URL context (?asof, model, k, period) when switching pages. */
export function SidebarNav(props: { collapsed: boolean; onNavigate?: () => void }) {
  return (
    <Suspense fallback={<NavList {...props} pathname="" search={null} />}>
      <NavListWithParams {...props} />
    </Suspense>
  );
}

export function Sidebar() {
  const [collapsed, toggle] = useCollapsed();
  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-border bg-surface-1 transition-[width] duration-150 lg:flex",
        collapsed ? "w-16" : "w-[232px]",
      )}
    >
      <div className={cn("flex h-[52px] items-center border-b border-border", collapsed ? "justify-center" : "px-4")}>
        <Link href="/" className="rounded-md focus-visible:outline-offset-4" aria-label="Market Intelligence & Advisory, home">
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
        aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
      >
        {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
        {!collapsed && <span>Collapse</span>}
      </button>
    </aside>
  );
}
