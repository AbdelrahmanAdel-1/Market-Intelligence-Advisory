"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { MODEL_ORDER, MODEL_PARAM, MODELS, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";
import { ModelLetter } from "./model-tag";

function hrefFor(path: string, search: URLSearchParams | null, k: ModelKey) {
  const q = new URLSearchParams(search?.toString() ?? "");
  q.delete("view");
  const p = MODEL_PARAM[k];
  if (p) q.set("model", p);
  else q.delete("model");
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}

function Options({ path, search, value, models, className }: { path: string; search: URLSearchParams | null; value: ModelKey; models: ModelKey[]; className?: string }) {
  const t = useTranslations("context");
  return (
    <nav aria-label={t("model")} className={cn("grid grid-cols-2 gap-1 rounded-lg border border-border bg-surface-1 p-1 main-md:inline-grid main-md:grid-flow-col main-md:grid-cols-none", className)}>
      {models.map((k) => {
        const m = MODELS[k];
        const current = k === value;
        return (
          <Link
            key={k}
            href={hrefFor(path, search, k)}
            scroll={false}
            aria-current={current ? "true" : undefined}
            className={cn(
              "group flex min-w-0 items-center gap-2 rounded-md px-3 py-2 text-start transition-colors duration-150",
              current ? "bg-surface-3 shadow-[inset_0_0_0_1px_var(--border-strong)]" : "hover:bg-surface-2",
            )}
          >
            <ModelLetter model={k} />
            <span className="min-w-0">
              <span className={cn("block text-dense leading-tight font-semibold", current ? "text-foreground" : "text-text-2")}>
                <span className="sr-only">{t("modelLetter", { letter: m.letter })}</span>
                {m.label}
              </span>
              <span className="block truncate text-[11.5px] leading-4 text-muted-foreground">{m.early ? t("early") : t("reference")}</span>
            </span>
          </Link>
        );
      })}
    </nav>
  );
}

function Live(props: { path: string; value: ModelKey; models: ModelKey[]; className?: string }) {
  const pathname = usePathname();
  const search = useSearchParams();
  return <Options {...props} path={props.path || pathname} search={search} />;
}

/**
 * The one model switch: the same four options on every model-based page. It changes only ?model= and keeps
 * every other param as it is in the address bar now; the page then snaps the date to the new model's
 * nearest prediction day and says so. The naive baseline is a reference, not a model, so it is never offered.
 */
export function ModelSwitch({ path, value, models = MODEL_ORDER, className }: { path: string; params?: unknown; value: ModelKey; models?: ModelKey[]; className?: string }) {
  return (
    <Suspense fallback={<Options path={path} search={null} value={value} models={models} className={className} />}>
      <Live path={path} value={value} models={models} className={className} />
    </Suspense>
  );
}
