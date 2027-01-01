"use client";

import { useState } from "react";
import Link from "next/link";
import { monthShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { isArabic, type MatrixCell, type MatrixRow, type ReviewColumn } from "./model";
import { bi } from "@/lib/bi";

const MEMBER_FILL = "var(--seq-3)";

function describe(cell: MatrixCell): string {
  const parts = [cell.member ? bi("EGX100 member", "عضو في EGX100") : bi("Not a member", "ليس عضوًا")];
  if (cell.change === "join") parts.push(bi("joined at this review", "انضم في هذه المراجعة"));
  if (cell.change === "exit") parts.push(bi("left at this review", "خرج في هذه المراجعة"));
  return parts.join(bi(", ", "، "));
}

export function MembershipMatrix({ rows, columns, linkable }: { rows: MatrixRow[]; columns: ReviewColumn[]; linkable: string[] }) {
  const [view, setView] = useState<"changes" | "all">("changes");
  const changed = rows.filter((r) => r.changed);
  const shown = view === "changes" ? changed : rows;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <MatrixLegend />
        <div role="group" aria-label={bi("Rows", "الصفوف")} className="flex h-8 items-center rounded-md border border-border p-0.5">
          {(
            [
              ["changes", bi(`Changes only (${changed.length})`, `التغييرات فقط (${changed.length})`)],
              ["all", bi(`All members (${rows.length})`, `كل الأعضاء (${rows.length})`)],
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
          <caption className="sr-only">{bi("EGX100 membership per security and review, from index_constituents. ▲ joined, ▼ left.", "عضوية EGX100 لكل ورقة مالية ومراجعة، من index_constituents. ▲ انضم، ▼ خرج.")}</caption>
          <thead className="sticky top-0 z-10 bg-surface-1">
            <tr className="text-start text-[12px] text-muted-foreground">
              <th scope="col" className="sticky start-0 z-10 w-[240px] border-b border-border bg-surface-1 py-2 pe-3 ps-3 text-start font-medium">
                {bi("Security", "الورقة المالية")}
              </th>
              {columns.map((c) => (
                <th key={c.from} scope="col" className={cn("border-b border-border px-1.5 py-2 font-medium whitespace-nowrap", c.poc && "text-foreground")}>
                  <span className="num" title={c.span} dir="ltr">
                    {monthShort(c.from.slice(0, 7))} – {monthShort(c.to.slice(0, 7))}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={row.ticker} className="group">
                <th scope="row" className="sticky start-0 max-w-[240px] border-b border-border/60 bg-surface-1 py-1 pe-3 ps-3 text-start font-normal group-hover:bg-surface-2">
                  <span className="flex min-w-0 items-baseline gap-2">
                  {linkable.includes(row.ticker) ? (
                    <Link href={`/companies/${row.ticker}`} className="tap num shrink-0 font-semibold text-foreground hover:text-link hover:underline">
                      {row.ticker}
                    </Link>
                  ) : (
                    <span className="tap num shrink-0 font-semibold text-foreground">{row.ticker}</span>
                  )}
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
                    <td key={col.from} className={cn("border-b border-border/60 px-1.5 py-1 group-hover:bg-surface-2", col.poc && "bg-surface-2/60")} title={label}>
                      <span className="sr-only">{label}</span>
                      <span aria-hidden className="flex h-5 items-center gap-1">
                        <span className={cn("w-3 shrink-0 text-center text-[11px] leading-none", cell.change === "join" && "text-pos", cell.change === "exit" && "text-neg")}>
                          {cell.change === "join" ? "▲" : cell.change === "exit" ? "▼" : ""}
                        </span>
                        <span className="relative h-full flex-1 rounded-[3px]" style={cell.member ? { background: MEMBER_FILL } : undefined} />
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
    <ul aria-label={bi("Legend", "مفتاح الرموز")} className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted-foreground">
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-5 rounded-[2px]" style={{ background: MEMBER_FILL }} />
        {bi("EGX100 member", "عضو في EGX100")}
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="text-pos">▲</span> {bi("joined", "انضم")}
        <span aria-hidden className="ms-1 text-neg">▼</span> {bi("left the EGX100", "خرج من EGX100")}
      </li>
    </ul>
  );
}
