import { ShieldCheck, TriangleAlert, Waves, type LucideIcon } from "lucide-react";
import type { RiskLight } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";

export const LIGHTS: Record<RiskLight, { label: string; meaning: string; icon: LucideIcon; className: string }> = {
  red: { label: "High", meaning: "The 5 companies expected to swing the most", icon: TriangleAlert, className: "bg-neg-bg text-neg" },
  yellow: { label: "Medium", meaning: "The 5 companies in the middle", icon: Waves, className: "bg-warn-bg text-warn" },
  green: { label: "Low", meaning: "The 5 companies expected to be calmest", icon: ShieldCheck, className: "bg-pos-bg text-pos" },
};

/** Risk level as colour + icon + word, so it never depends on colour alone. */
export function RiskLightTag({ light }: { light: RiskLight }) {
  const { label, icon: Icon, className } = LIGHTS[light];
  return (
    <span className={cn("inline-flex h-6 items-center gap-1.5 rounded-sm px-2 text-[12px] font-semibold whitespace-nowrap", className)}>
      <Icon className="size-3.5" aria-hidden />
      {label}
    </span>
  );
}
