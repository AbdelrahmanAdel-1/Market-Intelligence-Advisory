import type { Metadata, Viewport } from "next";
import { DM_Sans, IBM_Plex_Sans_Arabic } from "next/font/google";
import { getLocale, getMessages, getTranslations } from "next-intl/server";
import { Providers } from "@/components/providers";
import { dirOf, isLocale } from "@/i18n/locales";
import { setServerLocale } from "@/lib/locale";
import "./globals.css";

const dmSans = DM_Sans({ variable: "--font-dm-sans", subsets: ["latin"], display: "swap" });
const plexArabic = IBM_Plex_Sans_Arabic({
  variable: "--font-plex-arabic",
  subsets: ["arabic"],
  weight: ["400", "500", "600"],
  display: "swap",
});

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("meta");
  return {
    title: { default: t("title"), template: `%s · ${t("title")}` },
    description: t("description"),
    authors: [{ name: "NexaForge team" }],
    creator: "NexaForge team",
  };
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#0e0e14" },
    { media: "(prefers-color-scheme: light)", color: "#f7f7fb" },
  ],
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const raw = await getLocale();
  const locale = isLocale(raw) ? raw : "en";
  setServerLocale(locale);
  const messages = await getMessages();
  return (
    <html lang={locale} dir={dirOf(locale)} suppressHydrationWarning className={`${dmSans.variable} ${plexArabic.variable}`}>
      <body className="min-h-dvh">
        <Providers locale={locale} messages={messages}>{children}</Providers>
      </body>
    </html>
  );
}
