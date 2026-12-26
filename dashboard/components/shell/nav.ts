import {
  Bell,
  Building2,
  Database,
  Gauge,
  GitCompare,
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
}

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Research",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/risk-ranking", label: "Risk ranking", icon: Gauge },
      { href: "/news-analysis", label: "News analysis", icon: Radar },
      { href: "/model-comparison", label: "Model comparison", icon: GitCompare },
      { href: "/explainability", label: "Explainability", icon: Microscope },
      { href: "/rankings", label: "Rankings", icon: ListOrdered },
    ],
  },
  {
    label: "Signals",
    items: [
      { href: "/news", label: "News", icon: Newspaper },
      { href: "/companies", label: "Companies", icon: Building2 },
    ],
  },
  {
    label: "Trust",
    items: [
      { href: "/nlp-quality", label: "NLP quality", icon: ShieldCheck },
      { href: "/data-universe", label: "Data & universe", icon: Database },
    ],
  },
];

export const WORKSPACE_NAV: NavItem[] = [
  { href: "/watchlists", label: "Watchlists", icon: Star },
  { href: "/alerts", label: "Alerts", icon: Bell },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}
