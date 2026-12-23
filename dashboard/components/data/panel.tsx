import type { Provenance } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";
import { ProvenanceTag } from "./provenance";

/**
 * The basic content container. Flat surface + 1px border; hierarchy comes from type,
 * not shadows. `provenance` renders the compact tag in the header.
 */
export function Panel({
  title,
  description,
  actions,
  provenance,
  footnote,
  className,
  bodyClassName,
  dense = false,
  children,
  as: As = "section",
  id,
}: {
  title?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  provenance?: Provenance;
  footnote?: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  dense?: boolean;
  children: React.ReactNode;
  as?: "section" | "div" | "article";
  id?: string;
}) {
  const headingId = id ? `${id}-title` : undefined;
  return (
    <As id={id} aria-labelledby={title ? headingId : undefined} className={cn("flex min-w-0 flex-col rounded-lg border border-border bg-surface-1", className)}>
      {(title || actions || provenance) && (
        <header className={cn("flex flex-wrap items-start gap-x-4 gap-y-2", dense ? "px-4 pt-3.5" : "px-5 pt-4")}>
          <div className="min-w-[min(100%,14rem)] flex-1">
            {title && (
              <h2 id={headingId} className="text-[15px] leading-6 font-semibold text-foreground">
                {title}
              </h2>
            )}
            {description && <p className="mt-0.5 text-dense text-muted-foreground">{description}</p>}
          </div>
          {(actions || provenance) && (
            <div className="flex flex-wrap items-center gap-2">
              {actions}
              {provenance && provenance.kind !== "real" && <ProvenanceTag provenance={provenance} compact />}
              {provenance && provenance.kind === "real" && <ProvenanceTag provenance={provenance} />}
            </div>
          )}
        </header>
      )}
      <div className={cn("min-w-0 flex-1", dense ? "p-4" : "p-5", (title || actions) && (dense ? "pt-3" : "pt-4"), bodyClassName)}>{children}</div>
      {footnote && <footer className={cn("border-t border-border text-caption text-muted-foreground", dense ? "px-4 py-2.5" : "px-5 py-3")}>{footnote}</footer>}
    </As>
  );
}
