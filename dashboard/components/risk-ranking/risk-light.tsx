import { ShieldCheck, TriangleAlert, Waves, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import type { RiskLight } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";

/**
 * The three volatility groups, on the app's one sequential scale (stronger colour = more volatility expected),
 * never green / red. The stored keys stay red / yellow / green; only the display changed.
 */
export const LIGHTS: Record<RiskLight, { label: string; meaning: string; icon: LucideIcon; className: string }> = {
  red: { label: "High", meaning: "The 5 companies expected to move the most", icon: TriangleAlert, className: "bg-[var(--seq-5)] text-white dark:text-[#0e0e14]" },
  yellow: { label: "Medium", meaning: "The 5 companies in the middle", icon: Waves, className: "bg-[var(--seq-3)] text-[#14163a] dark:text-white" },
  green: { label: "Low", meaning: "The 5 companies expected to move the least", icon: ShieldCheck, className: "bg-[var(--seq-1)] text-foreground" },
};

/** Volatility group as colour + icon + word, so it never depends on colour alone. */
export function RiskLightTag({ light }: { light: RiskLight }) {
  const { icon: Icon, className } = LIGHTS[light];
  const t = useTranslations("groups");
  return (
    <span className={cn("inline-flex h-6 items-center gap-1.5 rounded-sm px-2 text-[12px] font-semibold whitespace-nowrap", className)}>
      <Icon className="size-3.5" aria-hidden />
      {t(light === "red" ? "high" : light === "yellow" ? "medium" : "low")}
    </span>
  );
}
