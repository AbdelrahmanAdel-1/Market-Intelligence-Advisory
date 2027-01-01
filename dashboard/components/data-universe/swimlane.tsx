import { cn } from "@/lib/utils";
import { int, monthShort } from "@/lib/format";
import { currentLocale } from "@/lib/locale";

const isAr = () => currentLocale() === "ar";
import type { LaneCell, ReviewColumn } from "./model";
import { bi } from "@/lib/bi";

/**
 * EGX100 × review swimlane: stored members per review, with entries (▲) and exits (▼) against
 * the previous review, and the member count the index review itself states. Reviews that
 * overlap the POC study year are highlighted.
 */
export function Swimlane({ columns, cells }: { columns: ReviewColumn[]; cells: LaneCell[] }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Members per review, scrollable", "الأعضاء في كل مراجعة، قابل للتمرير")}>
      <table className="w-full min-w-[960px] table-fixed border-separate border-spacing-x-1 text-dense">
        <caption className="sr-only">{bi("EGX100 members per review, with entries and exits against the previous review", "أعضاء EGX100 في كل مراجعة، مع الداخلين والخارجين مقارنة بالمراجعة السابقة")}</caption>
        <colgroup>
          <col className="w-[120px]" />
          {columns.map((c) => (
            <col key={c.from} />
          ))}
        </colgroup>
        <thead>
          <tr>
            <th scope="col" className="sr-only">
              {bi("Index", "المؤشر")}
            </th>
            {columns.map((c) => (
              <th key={c.from} scope="col" className={cn("rounded-t-md px-2.5 pt-2 pb-2 text-start align-bottom font-normal", c.poc && "bg-surface-3")}>
                {c.poc && <span className="mb-1 block text-[11px] font-medium text-link">{bi("Study year", "سنة الدراسة")}</span>}
                {isAr() ? (
                  // Arabic month names are longer: the period is two short lines; the full period and review name
                  // are in the tooltip and read by screen readers.
                  <span className="block" title={`${c.span} · ${c.label}`}>
                    <span aria-hidden className="num block font-medium whitespace-nowrap text-text-2">{monthShort(c.from.slice(0, 7))} –</span>
                    <span aria-hidden className="num block font-medium whitespace-nowrap text-text-2">{monthShort(c.to.slice(0, 7))}</span>
                    <span className="sr-only">{`${c.span}، ${c.label}`}</span>
                  </span>
                ) : (
                  <>
                    <span className="num block font-medium text-text-2">{c.span}</span>
                    <span className="block text-[12px] text-muted-foreground">{c.label}</span>
                  </>
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row" className="border-t border-border py-3 pe-2 text-start align-top font-normal">
              <span className="block font-semibold text-foreground">EGX100</span>
              <span className="block text-[12px] text-muted-foreground">{bi("Ranking universe", "نطاق الترتيب")}</span>
            </th>
            {cells.map((cell, i) => {
              const col = columns[i];
              const gap = cell.stated != null && cell.stated !== cell.members;
              return (
                <td key={col.from} className={cn("rounded-b-md border-t border-border px-2.5 py-3 align-top", col.poc && "bg-surface-3")}>
                  <div className="num text-[20px] leading-7 font-semibold text-foreground">
                    {int(cell.members)}
                    <span className="sr-only">{bi(" members stored", " عضوًا محفوظًا")}</span>
                  </div>
                  {cell.joined == null ? (
                    <div className="text-[12px] text-subtle">{bi("Start of sample", "بداية العينة")}</div>
                  ) : (
                    <div className="num flex flex-wrap gap-x-2.5 text-[12px]" dir="ltr">
                      <span className="text-pos">
                        <span aria-hidden>▲ </span>+{int(cell.joined)}
                        <span className="sr-only">{bi(" joined", " انضم")}</span>
                      </span>
                      <span className="text-neg">
                        <span aria-hidden>▼ </span>−{int(cell.left ?? 0)}
                        <span className="sr-only">{bi(" left", " خرج")}</span>
                      </span>
                    </div>
                  )}
                  {cell.stated != null && (
                    <div className={cn("num mt-1 text-[12px]", gap ? "text-warn" : "text-muted-foreground")}>
                      {bi(`${int(cell.stated)} stated`, `${int(cell.stated)} معلن`)}{gap && <span> · {bi(`${int(cell.stated - cell.members)} not stored`, `${int(cell.stated - cell.members)} غير محفوظ`)}</span>}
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
