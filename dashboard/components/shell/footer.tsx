import Image from "next/image";
import Link from "next/link";
import { useTranslations } from "next-intl";
import finairaDark from "@/public/brand/finaira-logo-white.png";
import finairaLight from "@/public/brand/finaira-logo.png";

/** The ONLY place the Finaira logo appears (CLAUDE.md branding rule). */
function SponsorLogo() {
  const t = useTranslations("footer");
  return (
    <span className="flex items-center gap-2 text-[12px] text-muted-foreground">
      {t("cosupervised")}
      <Image src={finairaLight} alt="Finaira" width={83} height={18} className="opacity-70 dark:hidden" />
      <Image src={finairaDark} alt="Finaira" width={83} height={18} className="hidden opacity-70 dark:block" />
    </span>
  );
}

/**
 * `standalone` is for the sign-in and sign-up pages: no "Data notes" link (those pages are outside the
 * app), in the normal flow instead of sticky, and on phones the two parts stack, centred.
 * The dashboard uses the default and is unchanged.
 */
export function Footer({ standalone = false }: { standalone?: boolean }) {
  const t = useTranslations("footer");
  if (standalone) {
    return (
      <footer className="flex flex-col items-center gap-2 border-t border-border px-4 py-3 text-center text-[12px] text-muted-foreground sm:flex-row sm:justify-between sm:px-6 sm:text-start">
        <p>
          {t("product")} <span className="font-semibold text-text-2">{t("team")}</span>
        </p>
        <SponsorLogo />
      </footer>
    );
  }
  return (
    // Sticky to the bottom of the window on large screens: always visible, and still in the normal flow,
    // so it never hides the end of the page. On phones and tablets it scrolls with the page to save space.
    <footer className="z-20 lg:sticky lg:bottom-0 flex min-h-12 flex-wrap items-center gap-x-6 gap-y-2 border-t border-border bg-background/90 px-4 pt-2.5 pb-2.5 text-[12px] text-muted-foreground backdrop-blur supports-[backdrop-filter]:bg-background/75 sm:px-6 lg:pe-24">
      <p>
        <span className="hidden sm:inline">{t("product")} </span>
        <span className="sm:hidden">{t("by")} </span>
        <span className="font-medium text-text-2">{t("team")}</span>
      </p>
      <nav aria-label={t("nav")} className="flex gap-4">
        <Link href="/data-universe" className="tap hover:text-foreground">
          {t("dataNotes")}
        </Link>
      </nav>
      <span className="ms-auto">
        <SponsorLogo />
      </span>
    </footer>
  );
}
