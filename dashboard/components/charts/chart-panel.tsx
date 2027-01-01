"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { ChartLine, Table2 } from "lucide-react";
import { Panel } from "@/components/data/panel";
import type { Provenance } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";

/**
 * A Panel holding one chart plus its table twin ("View as table", design-spec §6).
 * The table is the accessible equivalent, so tooltips never gate a value.
 */
export function ChartPanel({
  id,
  title,
  description,
  provenance,
  legend,
  table,
  footnote,
  className,
  children,
}: {
  id: string;
  title: React.ReactNode;
  description?: React.ReactNode;
  provenance?: Provenance;
  legend?: React.ReactNode;
  table: React.ReactNode;
  footnote?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const tc = useTranslations("chartPanel");
  const toggle = (
    <div role="group" aria-label={tc("view")} className="flex min-h-8 items-stretch rounded-md border border-border p-0.5">
      {(
        [
          ["chart", ChartLine, tc("chart")],
          ["table", Table2, tc("table")],
        ] as const
      ).map(([v, Icon, label]) => (
        <button
          key={v}
          type="button"
          aria-pressed={view === v}
          onClick={() => setView(v)}
          className={cn(
            "flex items-center gap-1 rounded-[5px] px-2 text-[12px] font-medium text-muted-foreground transition-colors hover:text-foreground",
            view === v && "bg-surface-3 text-foreground",
          )}
        >
          <Icon className="size-3.5" aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
  return (
    <Panel id={id} title={title} description={description} provenance={provenance} actions={toggle} footnote={footnote} className={className}>
      {legend && view === "chart" && <div className="mb-3">{legend}</div>}
      {view === "chart" ? children : <div className="relative max-h-[360px] overflow-auto">{table}</div>}
    </Panel>
  );
}

/** Compact table used as the twin of a chart. */
export function DataTable({ head, rows, caption }: { head: React.ReactNode[]; rows: React.ReactNode[][]; caption: string }) {
  return (
    <table className="w-full text-dense">
      <caption className="sr-only">{caption}</caption>
      <thead className="sticky top-0 bg-surface-1">
        <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
          {head.map((h, i) => (
            <th key={i} scope="col" className={cn("py-2 pr-3 font-medium", i > 0 && "text-right")}>
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-border/60 last:border-0">
            {r.map((c, j) => (
              <td key={j} className={cn("num py-1.5 pr-3", j > 0 && "text-right")}>
                {c}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
