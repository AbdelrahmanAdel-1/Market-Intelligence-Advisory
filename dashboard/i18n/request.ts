/**
 * The app language (docs/glossary.md, Part 4): English or Arabic, kept in a cookie so URLs stay the same and no
 * database change is needed. First visit: Arabic if the browser's first language is Arabic, otherwise English.
 */
import { cookies, headers } from "next/headers";
import { getRequestConfig } from "next-intl/server";
import { setServerLocale } from "@/lib/locale";
import { LOCALE_COOKIE, isLocale, type Locale } from "./locales";

export async function requestLocale(): Promise<Locale> {
  const saved = (await cookies()).get(LOCALE_COOKIE)?.value;
  if (isLocale(saved)) return saved;
  const first = ((await headers()).get("accept-language") ?? "").split(",")[0]?.trim().toLowerCase() ?? "";
  return first.startsWith("ar") ? "ar" : "en";
}

export default getRequestConfig(async () => {
  const locale = await requestLocale();
  // Every server component that shows text awaits this config first, so the plain formatting functions and language
  // tables read this request's language even when Next renders a page before its root layout (it renders them in
  // parallel; under load the layout's own call could come too late).
  setServerLocale(locale);
  return {
    locale,
    messages: (await import(`../messages/${locale}.json`)).default,
    timeZone: "Africa/Cairo",
  };
});
