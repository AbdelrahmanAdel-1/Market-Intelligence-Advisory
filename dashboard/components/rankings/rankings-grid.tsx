"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Fragment, useDeferredValue, useMemo, useState, useTransition } from "react";
import {
  columnVisibilityFeature,
  createColumnHelper,
  createSortedRowModel,
  rowSortingFeature,
  sortFns,
  type SortingState,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import { ArrowDownUp, ArrowDownWideNarrow, ArrowUpNarrowWide, Briefcase, CalendarClock, Columns3, Download, Search } from "lucide-react";
import { Delta } from "@/components/data/delta";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { Rebalance, RankingRow } from "@/lib/data/schemas";
import { DASH, date, num, rankDelta } from "@/lib/format";
import { cn } from "@/lib/utils";

const features = tableFeatures({ rowSortingFeature, columnVisibilityFeature, sortedRowModel: createSortedRowModel(), sortFns });
const helper = createColumnHelper<typeof features, RankingRow>();

const noNews = (
  <span className="text-subtle" title="No PASS news in the 20-session window" aria-label="No PASS news">
    {DASH}
  </span>
);

const columns = helper.columns([
  helper.accessor("rankNews", {
    id: "rankNews",
    header: "Rank",
    sortDescFirst: false,
    enableHiding: false,
    cell: (c) => <span className="num font-semibold text-foreground">{c.getValue()}</span>,
  }),
  helper.accessor("ticker", {
    header: "Ticker",
    enableHiding: false,
    sortFn: "alphanumeric",
    cell: ({ row }) => (
      <span className="flex items-center gap-1.5">
        <Link href={`/companies/${row.original.ticker}`} className="num font-semibold text-foreground hover:text-link hover:underline">
          {row.original.ticker}
        </Link>
        {row.original.inEgx30 && (
          <span className="rounded-sm border border-border px-1 text-[10px] leading-4 font-medium text-muted-foreground" title="EGX30 member at this date">
            EGX30
          </span>
        )}
      </span>
    ),
  }),
  helper.accessor("name", {
    header: "Company",
    sortFn: "alphanumeric",
    cell: ({ row }) => (
      <div dir="auto" className="max-w-[240px] min-w-[160px] truncate text-start text-text-2" title={row.original.name}>
        {row.original.name}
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
        <span className="text-subtle">{DASH}</span>
      ),
  }),
  helper.accessor("sector", { header: "Sector", sortFn: "alphanumeric", cell: (c) => <span className="whitespace-nowrap text-muted-foreground">{c.getValue()}</span> }),
  helper.accessor("scoreQuant", { header: "Score, quant", cell: (c) => <span className="num">{num(c.getValue(), 3)}</span> }),
  helper.accessor("scoreNews", { header: "Score, +news", cell: (c) => <span className="num font-medium text-foreground">{num(c.getValue(), 3)}</span> }),
  helper.accessor((r) => r.scoreNews - r.scoreQuant, {
    id: "scoreDelta",
    header: "Δ score",
    cell: (c) => <Delta value={c.getValue()} format={(v) => num(v, 3, true)} showIcon={false} className="font-normal" label="Score change from news" />,
  }),
  helper.accessor("rankQuant", { header: "Rank, quant", sortDescFirst: false, cell: (c) => <span className="num">{c.getValue()}</span> }),
  helper.accessor("rankDelta", { header: "Δ rank", cell: (c) => <Delta value={c.getValue()} format={rankDelta} label="Rank change from news" /> }),
  helper.accessor("newsCount", { header: "PASS news", cell: (c) => (c.getValue() > 0 ? <span className="num">{c.getValue()}</span> : noNews) }),
  helper.accessor("sentimentAvg", {
    header: "Sentiment avg",
    sortUndefined: "last",
    cell: (c) => {
      const v = c.getValue();
      return v == null ? noNews : <Delta value={v} format={(x) => num(x, 2, true)} showIcon={false} className="font-normal" />;
    },
  }),
  helper.accessor("inPortfolio", {
    header: "Portfolio",
    cell: (c) =>
      c.getValue() ? (
        <span className="inline-flex items-center gap-1 rounded-sm bg-tint-violet px-1.5 py-px text-[11px] font-medium text-accent-ink">
          <Briefcase className="size-3" aria-hidden />
          Portfolio
        </span>
      ) : null,
  }),
]);

const NUMERIC = new Set(["rankNews", "scoreQuant", "scoreNews", "scoreDelta", "rankQuant", "rankDelta", "newsCount", "sentimentAvg"]);
/** Sticky first two columns (rank, ticker): fixed widths so the left offsets line up. */
const STICKY: Record<string, string> = { rankNews: "sticky left-0 z-[1] w-[64px] min-w-[64px]", ticker: "sticky left-[64px] z-[1] w-[116px] min-w-[116px] shadow-[inset_-1px_0_0_var(--border)]" };

/** Arabic-aware search normalisation: alef forms, ya/alef maqsura, ta marbuta, diacritics. */
function norm(s: string) {
  return s
    .toLowerCase()
    .replace(/[ً-ْـ]/g, "")
    .replace(/[أإآ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه");
}

function toCsv(rows: RankingRow[], meta: { asOf: string; model: string; k: number }) {
  const esc = (v: string | number | boolean | null) => {
    if (v == null) return ""; // no news ≠ 0: leave empty
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const head = ["rank_news", "ticker", "company", "company_ar", "sector", "score_quant", "score_news", "score_delta", "rank_quant", "rank_delta", "pass_news_20s", "sentiment_avg", "in_portfolio", "in_egx30"];
  const lines = rows.map((r) =>
    [r.rankNews, r.ticker, r.name, r.nameAr, r.sector, r.scoreQuant, r.scoreNews, Number((r.scoreNews - r.scoreQuant).toFixed(4)), r.rankQuant, r.rankDelta, r.newsCount, r.sentimentAvg, r.inPortfolio, r.inEgx30].map(esc).join(","),
  );
  const provenance = `# ILLUSTRATIVE — pending backtest. Seeded generator over real EGX tickers; not a research result. As of ${meta.asOf}; model ${meta.model}; K=${meta.k}. Empty sentiment = no PASS news (not neutral).`;
  return "﻿" + [provenance, head.join(","), ...lines].join("\r\n");
}

export function RankingsGrid({
  rows,
  asOf,
  model,
  modelLabel,
  k,
  rebalances,
}: {
  rows: RankingRow[];
  asOf: string;
  model: string;
  modelLabel: string;
  k: number;
  rebalances: Rebalance[];
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const [query, setQuery] = useState("");
  const q = useDeferredValue(query);

  const filtered = useMemo(() => {
    const n = norm(q.trim());
    if (!n) return rows;
    return rows.filter((r) => norm(`${r.ticker} ${r.name} ${r.nameAr ?? ""} ${r.sector}`).includes(n));
  }, [rows, q]);

  const [sorting, setSorting] = useState<SortingState>([]);
  const table = useTable({ features, columns, data: filtered, state: { sorting }, onSortingChange: setSorting, initialState: { columnVisibility: { scoreQuant: false } } });
  const rankOrder = sorting.length === 0 || (sorting[0].id === "rankNews" && !sorting[0].desc);

  const setAsOf = (d: string) => {
    const next = new URLSearchParams(params);
    next.set("asof", d);
    start(() => router.replace(`${pathname}?${next.toString()}`, { scroll: false }));
  };

  const download = () => {
    const blob = new Blob([toCsv(table.getRowModel().rows.map((r) => r.original), { asOf, model, k })], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `rankings_${asOf}_${model}_k${k}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const train = rebalances.filter((r) => r.split === "train");
  const test = rebalances.filter((r) => r.split === "test");
  const visibleRows = table.getRowModel().rows;

  return (
    <div className={cn("flex flex-col gap-3", pending && "opacity-70 transition-opacity")}>
      {/* toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        <Select value={asOf} onValueChange={setAsOf}>
          <SelectTrigger size="sm" className="h-8 gap-2 bg-surface-1" aria-label="Rebalance date">
            <CalendarClock className="size-4 text-subtle" />
            <span className="text-muted-foreground">Rebalance</span>
            <SelectValue />
          </SelectTrigger>
          <SelectContent position="popper" className="max-h-80">
            <SelectGroup>
              <SelectLabel>Out-of-sample test</SelectLabel>
              {[...test].reverse().map((r) => (
                <SelectItem key={r.date} value={r.date}>
                  <span className="num">{date(r.date)}</span>
                  <span className="ml-2 text-[12px] text-subtle">Fold {r.fold}</span>
                </SelectItem>
              ))}
            </SelectGroup>
            <SelectGroup>
              <SelectLabel>Training</SelectLabel>
              {[...train].reverse().map((r) => (
                <SelectItem key={r.date} value={r.date}>
                  <span className="num">{date(r.date)}</span>
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>

        <label className="relative flex h-8 min-w-[200px] flex-1 items-center sm:max-w-[300px]">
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

        <div className="ml-auto flex items-center gap-2">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" className="flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface-1 px-2.5 text-[13px] text-text-2 hover:border-border-strong">
                <Columns3 className="size-4 text-subtle" aria-hidden />
                Columns
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-52">
              <DropdownMenuLabel className="text-[12px] text-subtle">Show columns</DropdownMenuLabel>
              <DropdownMenuSeparator />
              {table
                .getAllLeafColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <DropdownMenuCheckboxItem key={c.id} checked={c.getIsVisible()} onCheckedChange={(v) => c.toggleVisibility(!!v)} onSelect={(e) => e.preventDefault()}>
                    {typeof c.columnDef.header === "string" ? c.columnDef.header : c.id}
                  </DropdownMenuCheckboxItem>
                ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <button type="button" onClick={download} className="flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface-1 px-2.5 text-[13px] text-text-2 hover:border-border-strong">
            <Download className="size-4 text-subtle" aria-hidden />
            Export CSV
          </button>
        </div>
      </div>

      <p className="text-caption text-muted-foreground" aria-live="polite">
        {q ? `${filtered.length} of ${rows.length} members match` : `${rows.length} EGX100 members at ${date(asOf)}`}, ranked by {modelLabel} with news features. Top {k} form the portfolio.
      </p>

      {/* grid: sticky header and first two columns inside its own scroll area */}
      <div className="relative max-h-[calc(100dvh-260px)] min-h-[320px] overflow-auto rounded-md border border-border">
        <table className="w-full min-w-[1100px] border-separate border-spacing-0 text-dense">
          <caption className="sr-only">Rankings at {date(asOf)}, sortable. The first {k} rows by rank form the portfolio.</caption>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => {
                  const id = header.column.id;
                  const dir = header.column.getIsSorted();
                  const SortIcon = dir === "asc" ? ArrowUpNarrowWide : dir === "desc" ? ArrowDownWideNarrow : ArrowDownUp;
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : header.column.getCanSort() ? "none" : undefined}
                      className={cn(
                        "sticky top-0 z-[2] border-b border-border bg-surface-2 px-3 py-2 text-[12px] font-medium whitespace-nowrap text-muted-foreground",
                        NUMERIC.has(id) ? "text-right" : "text-left",
                        STICKY[id] && cn(STICKY[id], "z-[3]"),
                      )}
                    >
                      {header.column.getCanSort() ? (
                        <button type="button" onClick={header.column.getToggleSortingHandler()} className={cn("inline-flex items-center gap-1 hover:text-foreground", NUMERIC.has(id) && "flex-row-reverse")}>
                          <table.FlexRender header={header} />
                          <SortIcon className={cn("size-3.5", !dir && "opacity-40")} aria-hidden />
                        </button>
                      ) : (
                        <table.FlexRender header={header} />
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {visibleRows.map((row, i) => {
              const r = row.original;
              const prev = visibleRows[i - 1]?.original;
              const cutoff = rankOrder && prev && prev.rankNews <= k && r.rankNews > k;
              const cells = row.getVisibleCells();
              return (
                <Fragment key={row.id}>
                  {cutoff && (
                    <tr aria-hidden>
                      <td colSpan={cells.length} className="border-y border-dashed border-primary/50 bg-surface-1 px-3 py-1.5 text-[12px] font-medium text-accent-ink">
                        <span className="sticky left-3">Portfolio cut-off (K = {k})</span>
                      </td>
                    </tr>
                  )}
                  <tr className="group">
                    {cells.map((cell, j) => {
                      const id = cell.column.id;
                      return (
                        <td
                          key={cell.id}
                          className={cn(
                            "border-b border-border/60 bg-surface-1 px-3 py-1.5 group-hover:bg-surface-2",
                            NUMERIC.has(id) && "text-right",
                            STICKY[id],
                            j === 0 && r.inPortfolio && "shadow-[inset_3px_0_0_var(--primary)]",
                          )}
                        >
                          <table.FlexRender cell={cell} />
                        </td>
                      );
                    })}
                  </tr>
                </Fragment>
              );
            })}
            {visibleRows.length === 0 && (
              <tr>
                <td colSpan={table.getVisibleLeafColumns().length} className="px-3 py-10 text-center text-muted-foreground">
                  No member matches &ldquo;{q}&rdquo;. Search by ticker (COMI), English or Arabic name, or sector.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
