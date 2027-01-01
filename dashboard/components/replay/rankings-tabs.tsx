import Link from "next/link";
import { Grid3x3, Play } from "lucide-react";
import { CONTEXT_KEYS } from "@/lib/context";
import type { SearchParams } from "@/lib/model-context";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";

/** The two views of the Rankings section; switching keeps the model, date and company. */
export function RankingsTabs({ current, params }: { current: "replay" | "heatmap"; params: SearchParams }) {
  const t = useTranslations("replay");
  const q = new URLSearchParams();
  for (const k of CONTEXT_KEYS) {
    const v = params[k];
    const value = Array.isArray(v) ? v[0] : v;
    if (value) q.set(k, value);
  }
  const qs = q.toString() ? `?${q}` : "";
  const tabs = [
    { id: "replay", label: t("tabReplay"), href: `/risk-ranking${qs}`, icon: Play },
    { id: "heatmap", label: t("tabHeatmap"), href: `/risk-ranking/heatmap${qs}`, icon: Grid3x3 },
  ] as const;
  return (
    <nav aria-label={t("views")} className="mb-5 flex gap-1 border-b border-border">
      {tabs.map((t) => (
        <Link key={t.id} href={t.href} aria-current={current === t.id ? "page" : undefined}
          className={cn("-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-dense font-medium transition-colors",
            current === t.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
          <t.icon className="size-4" aria-hidden />{t.label}
        </Link>
      ))}
    </nav>
  );
}
