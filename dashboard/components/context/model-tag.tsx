import { MODEL_COLOR, MODELS, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";

/** The model's letter in its colour: never shown without the label next to it (or an aria-label). */
export function ModelLetter({ model, className, size = "md" }: { model: ModelKey; className?: string; size?: "sm" | "md" }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-grid shrink-0 place-items-center rounded-[5px] font-semibold text-white dark:text-[#0e0e14]",
        size === "sm" ? "size-4 text-[10px]" : "size-5 text-[11px]",
        className,
      )}
      style={{ backgroundColor: MODEL_COLOR[model] }}
    >
      {MODELS[model].letter}
    </span>
  );
}

/** Letter + label, the one way a model is named in the app. */
export function ModelTag({ model, className, early = true, size = "md" }: { model: ModelKey; className?: string; early?: boolean; size?: "sm" | "md" }) {
  const m = MODELS[model];
  const t = useTranslations("context");
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-1.5", className)}>
      <ModelLetter model={model} size={size} />
      <span className="truncate font-medium text-foreground">
        <span className="sr-only">{t("modelLetter", { letter: m.letter })}</span>
        {m.label}
      </span>
      {early && m.early && <EarlyBadge />}
    </span>
  );
}

export function EarlyBadge({ className }: { className?: string }) {
  const t = useTranslations("context");
  return (
    <span className={cn("shrink-0 rounded-sm border border-dashed border-border-strong px-1.5 text-[11px] leading-[18px] font-medium text-muted-foreground", className)}>
      {t("early")}
    </span>
  );
}
