import type { Metadata } from "next";
import Link from "next/link";
import { Compass } from "lucide-react";
import { Wordmark } from "@/components/brand/logo";
import { EmptyState } from "@/components/data/states";
import { Footer } from "@/components/shell/footer";
import { getTranslations } from "next-intl/server";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("notFound.title") };
}

export default async function NotFound() {
  const t = await getTranslations("notFound");
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="flex h-[52px] items-center border-b border-border px-6">
        <Link href="/" aria-label={t("home")}>
          <Wordmark />
        </Link>
      </header>
      <main id="main" className="flex flex-1 items-center justify-center px-4">
        <EmptyState
          icon={Compass}
          title={t("heading")}
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Link href="/" className="inline-flex h-8 items-center rounded-lg bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed">
                {t("overview")}
              </Link>
              <Link href="/companies" className="inline-flex h-8 items-center rounded-lg border border-border px-3 text-[13px] font-medium text-text-2 hover:border-border-strong">
                {t("companies")}
              </Link>
            </div>
          }
        >
          {t("body")}
        </EmptyState>
      </main>
      <Footer />
    </div>
  );
}
