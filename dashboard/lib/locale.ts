/**
 * The current app language for the plain formatting functions in lib/format.ts (dates, month names) and the
 * language tables (lib/by-locale.ts), which are called synchronously from both server and client components.
 * - Server components: a per-request store (React cache), set by the next-intl request config and the root layout.
 * - Client components, server render: the LocaleContext the Providers give (components/locale-context.tsx), read
 *   while the component renders. A module variable here would be shared by requests rendering at the same time.
 * - Client components, browser: a module variable, set by the Providers (one language per page).
 * Numbers never depend on it: digits are 0-9 in both languages.
 */
import { cache } from "react";
import type { Locale } from "@/i18n/locales";

const browser = typeof window !== "undefined";
let client: Locale | null = null;
let ssrReader: (() => Locale | null) | null = null;
const server = cache((): { value: Locale | null } => ({ value: null }));

export function setClientLocale(l: Locale) {
  if (browser) client = l;
}

export function setSsrLocaleReader(read: () => Locale | null) {
  ssrReader = read;
}

export function setServerLocale(l: Locale) {
  try {
    server().value = l;
  } catch {
    /* outside a request: formatting falls back to English */
  }
}

export function currentLocale(): Locale {
  if (browser) return client ?? "en";
  // Server components: this request's cache. In the server render of client components React's cache is not shared
  // between calls (the value is null there) and the context answers.
  let cached: Locale | null = null;
  try {
    cached = server().value;
  } catch {
    /* outside a request */
  }
  return cached ?? ssrReader?.() ?? "en";
}
