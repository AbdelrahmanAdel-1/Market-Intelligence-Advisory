import Link from "next/link";
import { SearchX } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";
import { bi } from "@/lib/bi";
import { getLocale } from "next-intl/server";
import { isLocale } from "@/i18n/locales";
import { setServerLocale } from "@/lib/locale";

export default async function CompanyNotFound() {
  // A not-found render does not always run after the root layout, so this request's language is set here too (bug hunt B7).
  const raw = await getLocale();
  setServerLocale(isLocale(raw) ? raw : "en");
  return (
    <Panel>
      <EmptyState
        icon={SearchX}
        title={bi("No company with that ticker", "لا شركة بهذا الرمز")}
        action={
          <Link href="/companies" className="inline-flex h-8 items-center rounded-lg bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed">
            {bi("Browse all companies", "تصفّح كل الشركات")}
          </Link>
        }
      >
        {bi("Only the 15 companies in this prototype have a page. Check the ticker, or pick one from the list.", "للشركات الخمس عشرة في هذا النموذج الأولي فقط صفحات. تحقّق من الرمز، أو اختر شركة من القائمة.")}
      </EmptyState>
    </Panel>
  );
}
