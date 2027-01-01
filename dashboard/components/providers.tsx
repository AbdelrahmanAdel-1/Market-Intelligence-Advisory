"use client";

import { NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { ThemeProvider } from "next-themes";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { Locale } from "@/i18n/locales";
import { LocaleContext } from "@/components/locale-context";
import { setClientLocale } from "@/lib/locale";

export function Providers({ children, locale, messages }: { children: React.ReactNode; locale: Locale; messages: AbstractIntlMessages }) {
  // Browser: before any child renders, so dates in client components use the same language as the server.
  // Server render: the LocaleContext below carries the language (per request).
  setClientLocale(locale);
  return (
    <LocaleContext value={locale}>
      <NextIntlClientProvider locale={locale} messages={messages} timeZone="Africa/Cairo">
        <ThemeProvider attribute="class" defaultTheme="dark" themes={["dark", "light"]} enableSystem disableTransitionOnChange>
          <TooltipProvider delayDuration={200}>{children}</TooltipProvider>
        </ThemeProvider>
      </NextIntlClientProvider>
    </LocaleContext>
  );
}
