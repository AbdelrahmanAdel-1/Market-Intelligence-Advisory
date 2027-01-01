import { BadgeCheck, FlaskConical, Layers } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Provenance } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";
import { useLocale, useTranslations } from "next-intl";
import { noteIn } from "@/i18n/data-ar";

const LABEL = { illustrative: "illustrative", real: "real", mixed: "mixed" } as const satisfies Record<Provenance["kind"], string>;

/**
 * Provenance tag. Driven by the envelope returned by the data layer, so a panel can never
 * show illustrative numbers without saying so (CLAUDE.md data rule 1).
 */
export function ProvenanceTag({ provenance, className, compact = false }: { provenance: Provenance; className?: string; compact?: boolean }) {
  const { kind } = provenance;
  const t = useTranslations("provenance");
  const locale = useLocale();
  const Icon = kind === "real" ? BadgeCheck : kind === "mixed" ? Layers : FlaskConical;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={cn(
            "inline-flex h-6 shrink-0 cursor-help items-center gap-1.5 rounded-sm px-2 text-[12px] font-medium whitespace-nowrap",
            kind === "illustrative" && "border border-dashed border-warn/60 text-warn",
            kind === "real" && "border border-border bg-surface-2 text-text-2",
            kind === "mixed" && "border border-dashed border-border-strong text-muted-foreground",
            className,
          )}
        >
          <Icon className="size-3.5" aria-hidden />
          {compact && kind === "illustrative" ? t("illustrativeShort") : t(LABEL[kind])}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs text-[12px] leading-relaxed">
        {noteIn(provenance.note, locale)}
        {provenance.sources.length > 0 && <div data-technical className="mt-1 opacity-80">{t("sources", { list: provenance.sources.join(", ") })}</div>}
      </TooltipContent>
    </Tooltip>
  );
}

export const ILLUSTRATIVE: Provenance = {
  kind: "illustrative",
  note: "Illustrative — pending backtest. Produced by a seeded generator over the real tickers; not a research result.",
  sources: [],
};
