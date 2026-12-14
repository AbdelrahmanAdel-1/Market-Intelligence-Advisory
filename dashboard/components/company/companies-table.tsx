"use client";

import Link from "next/link";
import { useDeferredValue, useMemo, useState } from "react";
import { createColumnHelper, createSortedRowModel, rowSortingFeature, type SortingState, sortFns, tableFeatures, useTable } from "@tanstack/react-table";
import { ArrowDownUp, ArrowDownWideNarrow, ArrowUpNarrowWide, Search } from "lucide-react";
import { Delta } from "@/components/data/delta";
import { DASH, date, int, num, rankDelta } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface CompanyListRow {
  ticker: string;
  nameEn: string | null;
  nameAr: string | null;
  sector: string;
  articles: number;
  aliasShare: number;
  lastArticle: string | null;
  /** null = not an EGX100 member at the as-of date (point-in-time). */
  rank: number | null;
  rankDelta: number | null;
  sentimentAvg: number | null;
  newsCount: number | null;
}

const features = tableFeatures({ rowSortingFeature, sortedRowModel: createSortedRowModel(), sortFns });
const helper = createColumnHelper<typeof features, CompanyListRow>();
const dash = (title: string) => (
  <span className="text-subtle" title={title} aria-label={title}>
    {DASH}
  </span>
);

const columns = helper.columns([
  helper.accessor("ticker", {
    header: "Ticker",
    sortFn: "alphanumeric",
    cell: (c) => (
      <Link href={`/companies/${c.getValue()}`} className="num font-semibold text-foreground hover:text-link hover:underline">
        {c.getValue()}
      </Link>
    ),
  }),
  helper.accessor((r) => r.nameEn ?? r.nameAr ?? r.ticker, {
    id: "name",
    header: "Company",
    sortFn: "alphanumeric",
    cell: (c) => (
      <div dir="auto" className="max-w-[260px] min-w-[180px] truncate text-start text-text-2" title={c.getValue()}>
        {c.getValue()}
      </div>
    ),
  }),
  helper.accessor((r) => r.nameAr ?? "", {
    id: "nameAr",
    header: "Arabic name",
    enableSorting: false,
    cell: (c) =>
      c.getValue() ? (
        <div dir="rtl" lang="ar" className="ar max-w-[200px] min-w-[120px] truncate text-right text-muted-foreground" title={c.getValue()}>
          {c.getValue()}
        </div>
      ) : (
        dash("No Arabic name")
      ),
  }),
  helper.accessor("sector", { header: "Sector", sortFn: "alphanumeric", cell: (c) => <span className="whitespace-nowrap text-muted-foreground">{c.getValue()}</span> }),
  helper.accessor("articles", {
    header: "Articles",
    cell: ({ row }) => (
      <span className="num" title={row.original.aliasShare > 0 ? `${Math.round(row.original.aliasShare * 100)}% alias-derived (unverified)` : "All from verified tags or title matches"}>
        {int(row.original.articles)}
      </span>
    ),
  }),
  helper.accessor("lastArticle", {
    header: "Last article",
    sortFn: "alphanumeric",
    sortUndefined: "last",
    cell: (c) => <span className="num whitespace-nowrap text-muted-foreground">{c.getValue() ? date(c.getValue()) : DASH}</span>,
  }),
  helper.accessor("rank", {
    header: "Rank",
    sortDescFirst: false,
    sortUndefined: "last",
    cell: (c) => (c.getValue() == null ? dash("Not an EGX100 member at this date") : <span className="num font-medium text-foreground">{c.getValue()}</span>),
  }),
  helper.accessor("rankDelta", {
    header: "Δ rank",
    sortUndefined: "last",
    cell: (c) => (c.getValue() == null ? dash("Not an EGX100 member at this date") : <Delta value={c.getValue()} format={rankDelta} label="Rank change from news" />),
  }),
  helper.accessor("sentimentAvg", {
    header: "Sentiment avg",
    sortUndefined: "last",
    cell: (c) => (c.getValue() == null ? dash("No PASS news in the 20-session window") : <Delta value={c.getValue()} format={(x) => num(x, 2, true)} showIcon={false} className="font-normal" />),
  }),
]);

const NUMERIC = new Set(["articles", "rank", "rankDelta", "sentimentAvg", "lastArticle"]);

function norm(s: string) {
  return s
    .toLowerCase()
    .replace(/[ً-ْـ]/g, "")
    .replace(/[أإآ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه");
}

export function CompaniesTable({ rows, asOfLabel }: { rows: CompanyListRow[]; asOfLabel: string }) {
  const [query, setQuery] = useState("");
  const [members, setMembers] = useState(false);
  const q = useDeferredValue(query);
  const filtered = useMemo(() => {
    const n = norm(q.trim());
    return rows.filter((r) => (!members || r.rank != null) && (!n || norm(`${r.ticker} ${r.nameEn ?? ""} ${r.nameAr ?? ""} ${r.sector}`).includes(n)));
  }, [rows, q, members]);
  const [sorting, setSorting] = useState<SortingState>([{ id: "articles", desc: true }]);
  const table = useTable({ features, columns, data: filtered, state: { sorting }, onSortingChange: setSorting });
  const memberCount = rows.filter((r) => r.rank != null).length;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <label className="relative flex h-8 min-w-[200px] flex-1 items-center sm:max-w-[320px]">
          <span className="sr-only">Search ticker, company or sector</span>
          <Search className="pointer-events-none absolute left-2.5 size-4 text-subtle" aria-hidden />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ticker, company (EN or AR), sector…"
            className="h-full w-full rounded-lg border border-border bg-surface-1 pr-2.5 pl-8 text-[13px] placeholder:text-subtle focus-visible:border-primary"
          />
        </label>
        <label className="flex cursor-pointer items-center gap-2 text-dense text-text-2">
          <input type="checkbox" checked={members} onChange={(e) => setMembers(e.target.checked)} className="size-4 accent-[var(--primary)]" />
          Only EGX100 members at {asOfLabel} ({memberCount})
        </label>
      </div>
      <p className="text-caption text-muted-foreground" aria-live="polite">
        {filtered.length} of {rows.length} companies. Articles count all real coverage, Aug 2021 to Jul 2024; rank and sentiment are as of {asOfLabel}.
      </p>
      <div className="relative max-h-[calc(100dvh-280px)] min-h-[320px] overflow-auto rounded-md border border-border">
        <table className="w-full min-w-[1000px] border-separate border-spacing-0 text-dense">
          <caption className="sr-only">Companies with news coverage, sortable</caption>
          <thead>
            {table.getHeaderGroups().map((g) => (
              <tr key={g.id}>
                {g.headers.map((h) => {
                  const id = h.column.id;
                  const dir = h.column.getIsSorted();
                  const Icon = dir === "asc" ? ArrowUpNarrowWide : dir === "desc" ? ArrowDownWideNarrow : ArrowDownUp;
                  return (
                    <th
                      key={h.id}
                      scope="col"
                      aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : h.column.getCanSort() ? "none" : undefined}
                      className={cn(
                        "sticky top-0 z-[2] border-b border-border bg-surface-2 px-3 py-2 text-[12px] font-medium whitespace-nowrap text-muted-foreground",
                        NUMERIC.has(id) ? "text-right" : "text-left",
                        id === "ticker" && "left-0 z-[3]",
                      )}
                    >
                      {h.column.getCanSort() ? (
                        <button type="button" onClick={h.column.getToggleSortingHandler()} className={cn("inline-flex items-center gap-1 hover:text-foreground", NUMERIC.has(id) && "flex-row-reverse")}>
                          <table.FlexRender header={h} />
                          <Icon className={cn("size-3.5", !dir && "opacity-40")} aria-hidden />
                        </button>
                      ) : (
                        <table.FlexRender header={h} />
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="group">
                {row.getAllCells().map((cell) => (
                  <td
                    key={cell.id}
                    className={cn(
                      "border-b border-border/60 bg-surface-1 px-3 py-1.5 group-hover:bg-surface-2",
                      NUMERIC.has(cell.column.id) && "text-right",
                      cell.column.id === "ticker" && "sticky left-0 z-[1] shadow-[inset_-1px_0_0_var(--border)]",
                    )}
                  >
                    <table.FlexRender cell={cell} />
                  </td>
                ))}
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={columns.length} className="px-3 py-10 text-center text-muted-foreground">
                  No company matches. Try a ticker such as COMI, or an Arabic name.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
