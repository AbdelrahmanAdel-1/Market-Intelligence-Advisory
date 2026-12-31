import Link from "next/link";
import { hrefWith } from "@/lib/context";
import { MODEL_ORDER, MODEL_PARAM, MODELS, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { ModelLetter } from "./model-tag";

type Params = Record<string, string | string[] | undefined>;

/**
 * The one model switch: the same four options on every model-based page. It changes only ?model=; the
 * page then snaps the date to the new model's nearest prediction day and says so. The naive baseline
 * is a reference, not a model, so it is never offered here.
 */
export function ModelSwitch({ path, params, value, models = MODEL_ORDER, className }: { path: string; params: Params; value: ModelKey; models?: ModelKey[]; className?: string }) {
  return (
    <nav aria-label="Model" className={cn("grid grid-cols-2 gap-1 rounded-lg border border-border bg-surface-1 p-1 md:inline-grid md:grid-flow-col md:grid-cols-none", className)}>
      {models.map((k) => {
        const m = MODELS[k];
        const current = k === value;
        const rest = Object.fromEntries(Object.entries(params).filter(([k]) => k !== "view"));
        return (
          <Link
            key={k}
            href={hrefWith(path, rest, { model: MODEL_PARAM[k] ?? "" })}
            scroll={false}
            aria-current={current ? "true" : undefined}
            className={cn(
              "group flex min-w-0 items-center gap-2 rounded-md px-3 py-2 text-left transition-colors duration-150",
              current ? "bg-surface-3 shadow-[inset_0_0_0_1px_var(--border-strong)]" : "hover:bg-surface-2",
            )}
          >
            <ModelLetter model={k} />
            <span className="min-w-0">
              <span className={cn("block text-dense leading-tight font-semibold", current ? "text-foreground" : "text-text-2")}>
                <span className="sr-only">Model {m.letter}: </span>
                {m.label}
              </span>
              <span className="block truncate text-[11.5px] leading-4 text-muted-foreground">{m.early ? "Early research" : "Reference"}</span>
            </span>
          </Link>
        );
      })}
    </nav>
  );
}
