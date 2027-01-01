import { currentLocale } from "@/lib/locale";

/**
 * A sentence in both languages, picked by the app language (server and client, see lib/locale.ts). Used where a
 * sentence is built from research values, so each English claim sits next to its Arabic version and a reviewer can
 * check that both say the same thing with the same strength (docs/arabic-review.md). Terms follow docs/glossary.md.
 */
export function bi<T>(en: T, ar: T): T {
  return currentLocale() === "ar" ? ar : en;
}

/** "a، b و c" / "a, b and c". */
export function listOf(items: string[]): string {
  if (items.length < 2) return items[0] ?? "";
  return bi(`${items.slice(0, -1).join(", ")} and ${items.at(-1)}`, `${items.slice(0, -1).join("، ")} و${items.at(-1)}`);
}

const AR_PLURAL = new Intl.PluralRules("ar");
/**
 * An Arabic count with digits and the right noun form: 3 to 10 take the plural ("5 مقالات"), 2 the dual when given
 * ("2 مقالتان" reads as "مقالتان" with its digit), everything else the singular ("1 مقالة", "15 شركة", "1,803 مقالة").
 */
export function arN(n: number, one: string, few: string, two?: string): string {
  const form = AR_PLURAL.select(Math.round(Math.abs(n)));
  return `${Math.round(n).toLocaleString("en-US")} ${form === "few" ? few : form === "two" ? (two ?? few) : one}`;
}
