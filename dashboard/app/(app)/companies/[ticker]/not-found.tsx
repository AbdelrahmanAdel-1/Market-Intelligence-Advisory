import Link from "next/link";
import { SearchX } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";
import { bi } from "@/lib/bi";

export default function CompanyNotFound() {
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
