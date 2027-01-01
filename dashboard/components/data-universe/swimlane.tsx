import { cn } from "@/lib/utils";
import { int } from "@/lib/format";
import type { LaneCell, ReviewColumn } from "./model";

/**
 * EGX100 × review swimlane: stored members per review, with entries (▲) and exits (▼) against
 * the previous review, and the member count the index review itself states. Reviews that
 * overlap the POC study year are highlighted.
 */
export function Swimlane({ columns, cells }: { columns: ReviewColumn[]; cells: LaneCell[] }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Members per review, scrollable">
      <table className="w-full min-w-[960px] table-fixed border-separate border-spacing-x-1 text-dense">
        <caption className="sr-only">EGX100 members per review, with entries and exits against the previous review</caption>
        <colgroup>
          <col className="w-[120px]" />
          {columns.map((c) => (
            <col key={c.from} />
          ))}
        </colgroup>
        <thead>
          <tr>
            <th scope="col" className="sr-only">
              Index
            </th>
            {columns.map((c) => (
              <th key={c.from} scope="col" className={cn("rounded-t-md px-2.5 pt-2 pb-2 text-left align-bottom font-normal", c.poc && "bg-surface-3")}>
                {c.poc && <span className="mb-1 block text-[11px] font-medium text-link">Study year</span>}
                <span className="num block font-medium text-text-2">{c.span}</span>
                <span className="block text-[12px] text-muted-foreground">{c.label}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row" className="border-t border-border py-3 pr-2 text-left align-top font-normal">
              <span className="block font-semibold text-foreground">EGX100</span>
              <span className="block text-[12px] text-muted-foreground">Ranking universe</span>
            </th>
            {cells.map((cell, i) => {
              const col = columns[i];
              const gap = cell.stated != null && cell.stated !== cell.members;
              return (
                <td key={col.from} className={cn("rounded-b-md border-t border-border px-2.5 py-3 align-top", col.poc && "bg-surface-3")}>
                  <div className="num text-[20px] leading-7 font-semibold text-foreground">
                    {int(cell.members)}
                    <span className="sr-only"> members stored</span>
                  </div>
                  {cell.joined == null ? (
                    <div className="text-[12px] text-subtle">Start of sample</div>
                  ) : (
                    <div className="num flex flex-wrap gap-x-2.5 text-[12px]">
                      <span className="text-pos">
                        <span aria-hidden>▲ </span>+{int(cell.joined)}
                        <span className="sr-only"> joined</span>
                      </span>
                      <span className="text-neg">
                        <span aria-hidden>▼ </span>−{int(cell.left ?? 0)}
                        <span className="sr-only"> left</span>
                      </span>
                    </div>
                  )}
                  {cell.stated != null && (
                    <div className={cn("num mt-1 text-[12px]", gap ? "text-warn" : "text-muted-foreground")}>
                      {int(cell.stated)} stated{gap && <span> · {int(cell.stated - cell.members)} not stored</span>}
                    </div>
                  )}
                </td>
              );
            })}
          </tr>
        </tbody>
      </table>
    </div>
  );
}
