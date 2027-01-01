import { currentLocale } from "@/lib/locale";

/**
 * A table that reads in the app language at the moment it is used (server: this request; browser: the page), so
 * pages that already read it switch language without changes. The Arabic version is built once, on first use.
 */
export function byLocale<T extends object>(en: T, ar: () => T): T {
  let cached: T | null = null;
  const pick = () => (currentLocale() === "ar" ? (cached ??= ar()) : en);
  return new Proxy(en, {
    get: (_, k) => Reflect.get(pick(), k),
    has: (_, k) => Reflect.has(pick(), k),
    ownKeys: () => Reflect.ownKeys(pick()),
    getOwnPropertyDescriptor: (_, k) => Reflect.getOwnPropertyDescriptor(pick(), k),
  });
}
