"use client";

import { useState } from "react";
import Link from "next/link";
import { monthShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { isArabic, type MatrixCell, type MatrixRow, type ReviewColumn } from "./model";

const TIER_FILL = { egx30: "var(--seq-4)", egx100: "var(--seq-2)" } as const;

function describe(cell: MatrixCell): string {
  const parts = [cell.tier === "egx30" ? "EGX30 and EGX100 member" : cell.tier === "egx100" ? "EGX100 member" : "Not a member"];
  if (cell.change === "join") parts.push("joined the EGX100 at this review");
  if (cell.change === "exit") parts.push("left the EGX100 at this review");
  if (cell.snapshot) parts.push("confirmed by the real Al Mal snapshot");
  else if (cell.tier) parts.push("membership illustrative");
  return parts.join(", ");
}

export function MembershipMatrix({ rows, columns }: { rows: MatrixRow[]; columns: ReviewColumn[] }) {
  const [view, setView] = useState<"changes" | "all">("changes");
  const changed = rows.filter((r) => r.changed);
  const shown = view === "changes" ? changed : rows;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <MatrixLegend />
        <div role="group" aria-label="Rows" className="flex h-8 items-center rounded-md border border-border p-0.5">
          {(
            [
              ["changes", `Changes only (${changed.length})`],
              ["all", `All members (${rows.length})`],
            ] as const
          ).map(([v, label]) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => setView(v)}
              className={cn("num h-full rounded-[5px] px-2.5 text-[12px] font-medium text-muted-foreground transition-colors hover:text-foreground", view === v && "bg-surface-3 text-foreground")}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="relative max-h-[520px] overflow-auto rounded-md border border-border">
        <table className="w-full min-w-[720px] border-separate border-spacing-0 text-dense">
          <caption className="sr-only">Index membership per security and review. ▲ joined the EGX100, ▼ left it.</caption>
          <thead className="sticky top-0 z-10 bg-surface-1">
            <tr className="text-left text-[12px] text-muted-foreground">
              <th scope="col" className="sticky left-0 z-10 w-[240px] border-b border-border bg-surface-1 py-2 pr-3 pl-3 font-medium">
                Security
              </th>
              {columns.map((c) => (
                <th key={c.from} scope="col" className={cn("border-b border-border px-1.5 py-2 font-medium whitespace-nowrap", c.current && "text-foreground", c.future && "opacity-45")}>
                  <span className="num" title={c.span}>
                    {monthShort(c.from.slice(0, 7))} – {monthShort(c.to.slice(0, 7))}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={row.ticker} className="group">
                <th scope="row" className="sticky left-0 max-w-[240px] border-b border-border/60 bg-surface-1 py-1 pr-3 pl-3 text-left font-normal group-hover:bg-surface-2">
                  <span className="flex min-w-0 items-baseline gap-2">
                  <Link href={`/companies/${row.ticker}`} className="num shrink-0 font-semibold text-foreground hover:text-link hover:underline">
                    {row.ticker}
                  </Link>
                  <span
                    className={cn("min-w-0 truncate text-[12px] text-muted-foreground", isArabic(row.name) && "ar")}
                    dir={isArabic(row.name) ? "rtl" : undefined}
                    lang={isArabic(row.name) ? "ar" : undefined}
                    title={row.name}
                  >
                    {row.name}
                  </span>
                  </span>
                </th>
                {row.cells.map((cell, i) => {
                  const col = columns[i];
                  const label = describe(cell);
                  return (
                    <td key={col.from} className={cn("border-b border-border/60 px-1.5 py-1 group-hover:bg-surface-2", col.current && "bg-surface-2/60", col.future && "opacity-45")} title={label}>
                      <span className="sr-only">{label}</span>
                      <span aria-hidden className="flex h-5 items-center gap-1">
                        <span className={cn("w-3 shrink-0 text-center text-[11px] leading-none", cell.change === "join" && "text-pos", cell.change === "exit" && "text-neg")}>
                          {cell.change === "join" ? "▲" : cell.change === "exit" ? "▼" : ""}
                        </span>
                        <span className="relative h-full flex-1 rounded-[3px]" style={cell.tier ? { background: TIER_FILL[cell.tier] } : undefined}>
                          {cell.snapshot && <span className="absolute top-1/2 left-1.5 size-[5px] -translate-y-1/2 rounded-full bg-foreground/80" />}
                        </span>
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MatrixLegend() {
  return (
    <ul aria-label="Legend" className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted-foreground">
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-5 rounded-[2px]" style={{ background: TIER_FILL.egx30 }} />
        EGX30 (and EGX100)
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-5 rounded-[2px]" style={{ background: TIER_FILL.egx100 }} />
        EGX100 only
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="relative h-3 w-5 rounded-[2px]" style={{ background: TIER_FILL.egx100 }}>
          <span className="absolute top-1/2 left-1 size-[5px] -translate-y-1/2 rounded-full bg-foreground/80" />
        </span>
        In the real Al Mal snapshot
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="text-pos">▲</span> joined
        <span aria-hidden className="ml-1 text-neg">▼</span> left the EGX100
      </li>
    </ul>
  );
}
