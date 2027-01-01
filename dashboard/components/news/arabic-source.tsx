import { useLocale, useTranslations } from "next-intl";
import { cn } from "@/lib/utils";

/**
 * In English mode, says that the headline next to it is in Arabic, as published: headlines, excerpts and source
 * names are never translated. Nothing is shown in Arabic mode.
 */
export function ArabicSource({ className }: { className?: string }) {
  const locale = useLocale();
  const t = useTranslations("news");
  if (locale === "ar") return null;
  return (
    <span data-arabic-source className={cn("inline-flex h-[18px] items-center rounded-sm border border-border px-1.5 text-[11px] leading-none font-medium text-muted-foreground", className)} title={t("arabicSourceHint")}>
      {t("arabicSource")}
    </span>
  );
}
