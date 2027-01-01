/**
 * The current app language for the plain formatting functions in lib/format.ts (dates, month names), which are
 * called synchronously from both server and client components.
 * - Server components: a per-request store (React cache), set by the root layout.
 * - Client components (browser and their server render): set by the Providers before any child renders.
 * Numbers never depend on it: digits are 0-9 in both languages.
 */
import { cache } from "react";
import type { Locale } from "@/i18n/locales";

let client: Locale | null = null;
const server = cache((): { value: Locale | null } => ({ value: null }));

export function setClientLocale(l: Locale) {
  client = l;
}

export function setServerLocale(l: Locale) {
  try {
    server().value = l;
  } catch {
    /* outside a request: formatting falls back to English */
  }
}

export function currentLocale(): Locale {
  if (client) return client;
  try {
    return server().value ?? "en";
  } catch {
    return "en";
  }
}
