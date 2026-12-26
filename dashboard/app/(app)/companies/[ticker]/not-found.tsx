import Link from "next/link";
import { SearchX } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";

export default function CompanyNotFound() {
  return (
    <Panel>
      <EmptyState
        icon={SearchX}
        title="No company with that ticker"
        action={
          <Link href="/companies" className="inline-flex h-8 items-center rounded-lg bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed">
            Browse all companies
          </Link>
        }
      >
        Only the 15 companies in the proof of concept have a page. Check the ticker, or pick one from the list.
      </EmptyState>
    </Panel>
  );
}
