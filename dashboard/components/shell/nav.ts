import {
  Bell,
  Building2,
  Database,
  GitCompare,
  GitCompareArrows,
  LayoutDashboard,
  ListOrdered,
  type LucideIcon,
  Microscope,
  Newspaper,
  Radar,
  Settings,
  ShieldCheck,
  Star,
} from "lucide-react";

export interface NavItem {
  href: string;
  /** Translation key under "nav" (messages/*.json); `label` is the English text, kept for search keywords. */
  id: string;
  label: string;
  icon: LucideIcon;
  /** Paths under this one that belong to another item (so "All companies" is not lit on Compare). */
  except?: string[];
  /** Words the command palette also matches. */
  keywords?: string;
}

/**
 * Overview | Rankings | Models (Comparison, Explainability) | News (Insights, Articles, Quality checks) |
 * Companies (All, Compare, Watchlists, Alerts) | Data. Settings lives in the user menu.
 */
export const NAV_GROUPS: { label: string | null; id: string | null; items: NavItem[] }[] = [
  {
    label: null,
    id: null,
    items: [
      { href: "/", id: "overview", label: "Overview", icon: LayoutDashboard, keywords: "home summary" },
      { href: "/risk-ranking", id: "rankings", label: "Rankings", icon: ListOrdered, keywords: "volatility ranking replay" },
    ],
  },
  {
    label: "Models",
    id: "models",
    items: [
      { href: "/model-comparison", id: "comparison", label: "Comparison", icon: GitCompare, keywords: "models baseline does news help" },
      { href: "/explainability", id: "explainability", label: "Explainability", icon: Microscope, keywords: "why rank change drivers" },
    ],
  },
  {
    label: "News",
    id: "news",
    items: [
      { href: "/news-analysis", id: "insights", label: "Insights", icon: Radar, keywords: "news analysis tone events" },
      { href: "/news", id: "articles", label: "Articles", icon: Newspaper, keywords: "headlines feed" },
      { href: "/nlp-quality", id: "quality", label: "Quality checks", icon: ShieldCheck, keywords: "nlp guardrails" },
    ],
  },
  {
    label: "Companies",
    id: "companies",
    items: [
      { href: "/companies", id: "allCompanies", label: "All companies", icon: Building2, except: ["/companies/compare"] },
      { href: "/companies/compare", id: "compare", label: "Compare", icon: GitCompareArrows, keywords: "compare companies side by side" },
      { href: "/watchlists", id: "watchlists", label: "Watchlists", icon: Star },
      { href: "/alerts", id: "alerts", label: "Alerts", icon: Bell },
    ],
  },
  {
    label: null,
    id: null,
    items: [{ href: "/data-universe", id: "data", label: "Data", icon: Database, keywords: "universe coverage index" }],
  },
];

/** Reached from the user menu, listed in the command palette too. */
export const ACCOUNT_NAV: NavItem[] = [{ href: "/settings", id: "settings", label: "Settings", icon: Settings, keywords: "profile theme account" }];

export function isActive(pathname: string, item: NavItem | string) {
  const href = typeof item === "string" ? item : item.href;
  const except = typeof item === "string" ? [] : (item.except ?? []);
  if (except.some((e) => pathname === e || pathname.startsWith(`${e}/`))) return false;
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

/** Cookie that mirrors the sidebar's collapsed setting, so the server draws it at its final width. */
export const SIDEBAR_COOKIE = "mia_sidebar";
