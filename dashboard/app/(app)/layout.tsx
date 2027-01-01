import { Suspense } from "react";
import { cookies } from "next/headers";
import { getTranslations } from "next-intl/server";
import { LocaleSwitch } from "@/components/shell/locale-switch";
import { CommandPalette } from "@/components/shell/command-palette";
import { Footer } from "@/components/shell/footer";
import { Sidebar } from "@/components/shell/sidebar";
import { SIDEBAR_COOKIE } from "@/components/shell/nav";
import { MobileNav, ThemeToggle, UserMenu } from "@/components/shell/top-bar-menus";
import { PanelSkeleton } from "@/components/data/states";
import { Dalil } from "@/components/dalil/dalil";
import { GuidedTour } from "@/components/tour/guided-tour";
import { requireUser } from "@/lib/auth/session";
import { getModels, getRiskDay, listPocCompanies } from "@/lib/data";

/** Search offers the 15 POC companies, the ones with a company page. Pages only if the API is down. */
async function Search() {
  const result = await listPocCompanies();
  const companies = result.ok ? result.data.map((c) => ({ ticker: c.ticker, nameEn: c.nameEn, nameAr: c.nameAr, articles: c.articles })) : [];
  return <CommandPalette companies={companies} />;
}

/**
 * Dalil, the assistant: the company list and each model's prediction days (for its chips, which only offer real
 * values), the first company of each model's latest ranking (for the welcome card "Why is … ranked first?"), and the
 * signed-in user's name and picture (for their messages). The dashboard works without any of it.
 */
async function Assistant() {
  const [result, catalogue, user] = await Promise.all([listPocCompanies(), getModels(), requireUser()]);
  const companies = result.ok ? result.data.map((c) => ({ ticker: c.ticker, nameEn: c.nameEn, nameAr: c.nameAr })) : [];
  const calendar = catalogue.ok ? Object.fromEntries(catalogue.data.models.map((m) => [m.key, m.dates])) : {};
  const tops: Record<string, string> = {};
  if (catalogue.ok) {
    await Promise.all(catalogue.data.models.map(async (m) => {
      const last = m.dates[m.dates.length - 1];
      const day = last ? await getRiskDay(last, m.key) : null;
      const first = day?.ok ? day.data.rows.find((r) => r.rank === 1) : undefined;
      if (first) tops[m.key] = first.ticker;
    }));
  }
  return <Dalil companies={companies} calendar={calendar} tops={tops} user={{ name: user.name ?? null, image: user.image ?? null }} />;
}

/** The real session check (the proxy only sees a cookie): no valid session, no page. */
async function Signedin({ children }: { children: React.ReactNode }) {
  await requireUser();
  return children;
}

async function Account() {
  const user = await requireUser();
  return <UserMenu user={{ name: user.name, email: user.email, image: user.image ?? null }} />;
}

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [t, jar] = await Promise.all([getTranslations("shell"), cookies()]);
  return (
    <div data-dalil-shell className="flex min-h-dvh">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:start-2 focus:z-50 focus:rounded-md focus:bg-primary-hover focus:px-3 focus:py-2 focus:text-primary-foreground">
        {t("skip")}
      </a>
      <Sidebar initialCollapsed={jar.get(SIDEBAR_COOKIE)?.value === "1"} />
      <div className="flex min-w-0 flex-1 flex-col">
        <header data-app-header className="sticky top-0 z-30 flex h-[52px] items-center gap-3 border-b border-border bg-background/85 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/70 lg:px-6">
          <MobileNav />
          <div className="min-w-0 flex-1">
            <Suspense fallback={<CommandPalette companies={[]} />}>
              <Search />
            </Suspense>
          </div>
          <div className="flex items-center gap-1">
            {/* Phones and tablets: Dalil's launcher sits here, in the header, so it never covers the page. */}
            <div id="dalil-slot" className="flex lg:hidden" />
            <LocaleSwitch />
            <ThemeToggle />
            <Suspense fallback={<span className="size-8 rounded-full bg-surface-3" aria-hidden />}>
              <Account />
            </Suspense>
          </div>
        </header>
        {/* Large screens: a right gutter keeps Dalil's floating launcher off the data. Phones: it is in the header. */}
        <main id="main" className="@container/main min-w-0 flex-1 px-4 pt-6 pb-8 lg:ps-6 lg:pe-24">
          {/* Phones and tablets: Dalil's first-visit note, in the page flow (it pushes content, never covers it). */}
          <div id="dalil-note" className="lg:hidden" />
          <Suspense fallback={<PanelSkeleton height={420} />}>
            <Signedin>{children}</Signedin>
          </Suspense>
        </main>
        <Footer />
      </div>
      <Suspense fallback={null}>
        <GuidedTour />
      </Suspense>
      <Suspense fallback={null}>
        <Assistant />
      </Suspense>
    </div>
  );
}
