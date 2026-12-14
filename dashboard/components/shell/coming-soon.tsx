import { Hammer } from "lucide-react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";

/** Placeholder used during Phase 2 while the shell and data layer are scaffolded. */
export function ComingSoon({ title, description }: { title: string; description: string }) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Panel>
        <EmptyState icon={Hammer} title="This view is built in Phase 3">
          The shell, design tokens and typed data layer are in place. Charts and tables for this page come next, in the order
          set out in docs/design-spec.md.
        </EmptyState>
      </Panel>
    </>
  );
}
