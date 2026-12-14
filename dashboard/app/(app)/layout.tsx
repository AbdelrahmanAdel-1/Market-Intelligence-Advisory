import { CommandPalette } from "@/components/shell/command-palette";
import { ContextControls } from "@/components/shell/context-controls";
import { Footer } from "@/components/shell/footer";
import { Sidebar } from "@/components/shell/sidebar";
import { MobileNav, ThemeToggle, UserMenu, WorkspaceSwitcher } from "@/components/shell/top-bar-menus";
import { getMeta, listCompanies } from "@/lib/data";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [{ data: meta }, { data: companies }] = await Promise.all([getMeta(), listCompanies()]);
  const paletteCompanies = companies.map((c) => ({ ticker: c.ticker, nameEn: c.nameEn, nameAr: c.nameAr, articles: c.articlesTotal }));
  const contextMeta = {
    rebalances: meta.rebalances,
    defaultAsOf: meta.defaultAsOf,
    defaultK: meta.defaultK,
    kOptions: meta.kOptions,
    models: meta.models,
    periods: meta.periods,
  };

  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-primary-hover focus:px-3 focus:py-2 focus:text-primary-foreground">
        Skip to content
      </a>
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-[52px] items-center gap-3 border-b border-border bg-background/85 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/70 lg:px-6">
          <MobileNav />
          <WorkspaceSwitcher />
          <div className="min-w-0 flex-1">
            <CommandPalette companies={paletteCompanies} />
          </div>
          <ContextControls meta={contextMeta} />
          <div className="flex items-center gap-1">
            <ThemeToggle />
            <UserMenu />
          </div>
        </header>
        <main id="main" className="flex-1 px-4 py-6 lg:px-6">
          {children}
        </main>
        <Footer />
      </div>
    </div>
  );
}
