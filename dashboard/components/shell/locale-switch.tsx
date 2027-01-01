"use client";

import { Languages } from "lucide-react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useTransition } from "react";
import { LOCALE_COOKIE, type Locale } from "@/i18n/locales";
import { cn } from "@/lib/utils";

/** Remember the language for a year in a cookie (no database change), then re-render in place. */
export function setLocaleCookie(l: Locale) {
  document.cookie = `${LOCALE_COOKIE}=${l}; path=/; max-age=31536000; samesite=lax`;
}

/**
 * English / العربية. Switching re-renders the current page in place (router.refresh): the address, model, date,
 * company, filters, sign-in and Dalil's conversation are all kept.
 */
export function LocaleSwitch({ className, variant = "button" }: { className?: string; variant?: "button" | "segmented" }) {
  const locale = useLocale() as Locale;
  const t = useTranslations("locale");
  const router = useRouter();
  const [pending, start] = useTransition();
  const go = (l: Locale) => {
    if (l === locale || pending) return;
    setLocaleCookie(l);
    start(() => router.refresh());
  };
  if (variant === "segmented") {
    return (
      <div role="radiogroup" aria-label={t("label")} className={cn("inline-flex rounded-lg border border-border bg-surface-1 p-0.5", className)}>
        {(["en", "ar"] as const).map((l) => (
          <button
            key={l}
            type="button"
            role="radio"
            aria-checked={locale === l}
            lang={l}
            onClick={() => go(l)}
            className={cn(
              "min-h-9 rounded-md px-3 text-[13px] font-medium transition-colors focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none",
              locale === l ? "bg-surface-3 text-foreground" : "text-muted-foreground hover:text-foreground",
              l === "ar" && "font-arabic",
            )}
          >
            {t(l)}
          </button>
        ))}
      </div>
    );
  }
  const other: Locale = locale === "ar" ? "en" : "ar";
  return (
    <button
      type="button"
      onClick={() => go(other)}
      aria-label={t("switchTo", { language: t(other) })}
      title={t("switchTo", { language: t(other) })}
      aria-busy={pending || undefined}
      data-locale-switch
      className={cn(
        "inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-[13px] font-medium text-muted-foreground hover:bg-surface-2 hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none aria-busy:opacity-60",
        other === "ar" && "font-arabic",
        className,
      )}
    >
      <Languages className="size-4" aria-hidden />
      <span lang={other}>{t(other)}</span>
    </button>
  );
}
