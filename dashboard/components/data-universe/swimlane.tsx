import { cn } from "@/lib/utils";
import { int } from "@/lib/format";
import type { LaneCell, ReviewColumn } from "./model";

/**
 * Index × review swimlane: members per review, with entries (▲) and exits (▼) against the
 * previous review. The review in effect on the as-of date is highlighted; later reviews are
 * greyed (not known at that date).
 */
export function Swimlane({ columns, lanes }: { columns: ReviewColumn[]; lanes: { egx30: LaneCell[]; egx100: LaneCell[] } }) {
  const rows = [
    { key: "egx30", label: "EGX30", note: "Top 30 by market cap", cells: lanes.egx30 },
    { key: "egx100", label: "EGX100", note: "Ranking universe", cells: lanes.egx100 },
  ] as const;

  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Members per review, scrollable">
      <table className="w-full min-w-[760px] table-fixed border-separate border-spacing-x-1 text-dense">
        <caption className="sr-only">Index members per review, with entries and exits against the previous review</caption>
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
              <th key={c.from} scope="col" className={cn("rounded-t-md px-2.5 pt-2 pb-2 text-left align-bottom font-normal", c.current && "bg-surface-3", c.future && "opacity-45")}>
                {c.current && <span className="mb-1 block text-[11px] font-medium text-link">In effect on the as-of date</span>}
                {c.future && <span className="mb-1 block text-[11px] text-subtle">After the as-of date</span>}
                <span className="num block font-medium text-text-2">{c.span}</span>
                <span className="block text-[12px] text-muted-foreground">{c.label}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={row.key}>
              <th scope="row" className="border-t border-border py-3 pr-2 text-left align-top font-normal">
                <span className="block font-semibold text-foreground">{row.label}</span>
                <span className="block text-[12px] text-muted-foreground">{row.note}</span>
              </th>
              {row.cells.map((cell, i) => {
                const col = columns[i];
                return (
                  <td
                    key={col.from}
                    className={cn("border-t border-border px-2.5 py-3 align-top", col.current && "bg-surface-3", col.current && r === rows.length - 1 && "rounded-b-md", col.future && "opacity-45")}
                  >
                    <div className="num text-[20px] leading-7 font-semibold text-foreground">
                      {int(cell.members)}
                      <span className="sr-only"> members</span>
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
                          <span aria-hidden>▼ </span>−{int(cell.left)}
                          <span className="sr-only"> left</span>
                        </span>
                      </div>
                    )}
                    {cell.snapshot != null && (
                      <div className="num mt-1 text-[12px] text-muted-foreground">
                        {int(cell.snapshot)} in the real snapshot
                      </div>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
