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
export const NAV_GROUPS: { label: string | null; items: NavItem[] }[] = [
  {
    label: null,
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard, keywords: "home summary" },
      { href: "/risk-ranking", label: "Rankings", icon: ListOrdered, keywords: "volatility ranking replay heatmap" },
    ],
  },
  {
    label: "Models",
    items: [
      { href: "/model-comparison", label: "Comparison", icon: GitCompare, keywords: "models baseline does news help" },
      { href: "/explainability", label: "Explainability", icon: Microscope, keywords: "why rank change drivers" },
    ],
  },
  {
    label: "News",
    items: [
      { href: "/news-analysis", label: "Insights", icon: Radar, keywords: "news analysis tone events" },
      { href: "/news", label: "Articles", icon: Newspaper, keywords: "headlines feed" },
      { href: "/nlp-quality", label: "Quality checks", icon: ShieldCheck, keywords: "nlp guardrails" },
    ],
  },
  {
    label: "Companies",
    items: [
      { href: "/companies", label: "All companies", icon: Building2, except: ["/companies/compare"] },
      { href: "/companies/compare", label: "Compare", icon: GitCompareArrows, keywords: "compare companies side by side" },
      { href: "/watchlists", label: "Watchlists", icon: Star },
      { href: "/alerts", label: "Alerts", icon: Bell },
    ],
  },
  {
    label: null,
    items: [{ href: "/data-universe", label: "Data", icon: Database, keywords: "universe coverage index" }],
  },
];

/** Reached from the user menu, listed in the command palette too. */
export const ACCOUNT_NAV: NavItem[] = [{ href: "/settings", label: "Settings", icon: Settings, keywords: "profile theme account" }];

export function isActive(pathname: string, item: NavItem | string) {
  const href = typeof item === "string" ? item : item.href;
  const except = typeof item === "string" ? [] : (item.except ?? []);
  if (except.some((e) => pathname === e || pathname.startsWith(`${e}/`))) return false;
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}
