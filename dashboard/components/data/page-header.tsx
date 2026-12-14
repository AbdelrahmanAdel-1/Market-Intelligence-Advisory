import type { Provenance } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";
import { ProvenanceTag } from "./provenance";

export function PageHeader({
  title,
  description,
  provenance,
  actions,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  provenance?: Provenance;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-6 flex flex-wrap items-start gap-x-6 gap-y-3", className)}>
      {/* A minimum width makes the provenance badge wrap below the title on phones instead of squeezing it. */}
      <div className="min-w-[min(100%,22rem)] flex-1">
        <h1 className="text-page font-semibold tracking-[-0.015em] text-foreground">{title}</h1>
        {description && <p className="mt-1 max-w-[72ch] text-body text-muted-foreground">{description}</p>}
      </div>
      {(provenance || actions) && (
        <div className="flex flex-wrap items-center gap-2">
          {provenance && <ProvenanceTag provenance={provenance} />}
          {actions}
        </div>
      )}
    </div>
  );
}
