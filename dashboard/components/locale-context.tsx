"use client";

/**
 * The app language as React context, for the plain formatting functions and language tables (lib/locale.ts) when
 * client components render on the server. Context is per request by construction; a module variable or an async
 * store is not (React can resume a page's rendering in another request's turn), which gave an Arabic visitor an
 * English label now and then under load (design audit, Part 5).
 */
import { createContext, use } from "react";
import type { Locale } from "@/i18n/locales";
import { setSsrLocaleReader } from "@/lib/locale";

export const LocaleContext = createContext<Locale | null>(null);

if (typeof window === "undefined") {
  setSsrLocaleReader(() => {
    try {
      // use(context) never suspends (only use(promise) does), so the try/catch cannot swallow a suspension; it only
      // catches the error React throws when this runs outside a component render.
      // eslint-disable-next-line react-hooks/rules-of-hooks
      return use(LocaleContext);
    } catch {
      return null;
    }
  });
}
