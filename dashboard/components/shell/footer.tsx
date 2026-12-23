import Image from "next/image";
import Link from "next/link";
import finairaDark from "@/public/brand/finaira-logo-white.png";
import finairaLight from "@/public/brand/finaira-logo.png";

/** The ONLY place the Finaira logo appears (CLAUDE.md branding rule). */
function SponsorLogo() {
  return (
    <span className="flex items-center gap-2 text-[12px] text-muted-foreground">
      Co-supervised by
      <Image src={finairaLight} alt="Finaira" height={18} className="h-[18px] w-auto opacity-70 dark:hidden" />
      <Image src={finairaDark} alt="Finaira" height={18} className="hidden h-[18px] w-auto opacity-70 dark:block" />
    </span>
  );
}

export function Footer() {
  return (
    // Sticky to the bottom of the viewport on every page: always visible, and it still sits in the
    // normal flow, so it never hides the end of the page. On phones the project line is dropped to save space.
    <footer className="sticky bottom-0 z-20 flex min-h-12 flex-wrap items-center gap-x-6 gap-y-2 border-t border-border bg-background/90 px-4 py-2.5 text-[12px] text-muted-foreground backdrop-blur supports-[backdrop-filter]:bg-background/75 sm:px-6">
      <p>
        <span className="hidden sm:inline">Market Intelligence &amp; Advisory, a graduation project by the </span>
        <span className="sm:hidden">By the </span>
        <span className="font-medium text-text-2">NexaForge team</span>
      </p>
      <nav aria-label="Footer" className="flex gap-4">
        <Link href="/methodology" className="hover:text-foreground">
          Methodology
        </Link>
        <Link href="/data-universe" className="hover:text-foreground">
          Data notes
        </Link>
      </nav>
      <span className="ml-auto">
        <SponsorLogo />
      </span>
    </footer>
  );
}
