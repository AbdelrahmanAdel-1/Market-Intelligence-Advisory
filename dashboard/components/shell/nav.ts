import {
  BookOpen,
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
  Settings,
  ShieldCheck,
  Star,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Core pages of the research defense. */
  core?: boolean;
}

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Research",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/risk-ranking", label: "Risk ranking", icon: Gauge, core: true },
      { href: "/model-comparison", label: "Model comparison", icon: GitCompare, core: true },
      { href: "/explainability", label: "Explainability", icon: Microscope, core: true },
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
      { href: "/methodology", label: "Methodology", icon: BookOpen },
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
