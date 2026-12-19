"use client";

import Link from "next/link";
import { Fragment, useMemo } from "react";
import {
  createColumnHelper,
  createExpandedRowModel,
  createSortedRowModel,
  rowExpandingFeature,
  rowSortingFeature,
  sortFns,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import { ArrowDownUp, ArrowDownWideNarrow, ArrowUpNarrowWide, ChevronRight, ExternalLink, Microscope } from "lucide-react";
import { Delta } from "@/components/data/delta";
import type { RankMover } from "@/lib/data/schemas";
import { DASH, num, rankDelta, session } from "@/lib/format";
import { EVENT_LABEL, SOURCE_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";

const features = tableFeatures({
  rowSortingFeature,
  rowExpandingFeature,
  sortedRowModel: createSortedRowModel(),
  expandedRowModel: createExpandedRowModel(),
  sortFns,
});
const helper = createColumnHelper<typeof features, RankMover>();

function NoNews() {
  return (
    <span className="text-subtle" title="No PASS news in the 20-session window" aria-label="No PASS news">
      {DASH}
    </span>
  );
}

const sent = (v: number | null) => (v == null ? <NoNews /> : <Delta value={v} format={(x) => num(x, 2, true)} showIcon={false} className="font-normal" />);

const makeColumns = (asOf: string) =>
  helper.columns([
  helper.display({
    id: "expand",
    header: () => <span className="sr-only">Show driver articles</span>,
    cell: ({ row }) =>
      row.getCanExpand() ? (
        <button
          type="button"
          onClick={row.getToggleExpandedHandler()}
          aria-expanded={row.getIsExpanded()}
          aria-label={`${row.getIsExpanded() ? "Hide" : "Show"} driver articles for ${row.original.ticker}`}
          className="grid size-7 place-items-center rounded-md text-subtle hover:bg-surface-2 hover:text-foreground"
        >
          <ChevronRight className={cn("size-4 transition-transform", row.getIsExpanded() && "rotate-90")} aria-hidden />
        </button>
      ) : null,
  }),
  helper.accessor("ticker", {
    header: "Company",
    enableSorting: false,
    cell: ({ row }) => (
      <div className="min-w-[150px]">
        <Link href={`/companies/${row.original.ticker}`} className="num font-semibold text-foreground hover:text-link hover:underline">
          {row.original.ticker}
        </Link>
        <div dir="auto" className="max-w-[200px] truncate text-start text-caption text-muted-foreground" title={row.original.name}>
          {row.original.name}
        </div>
      </div>
    ),
  }),
  helper.accessor("rankQuant", { header: "Rank, quant", sortDescFirst: false, cell: (c) => <span className="num">{c.getValue()}</span> }),
  helper.accessor("rankNews", { header: "Rank, +news", sortDescFirst: false, cell: (c) => <span className="num font-medium text-foreground">{c.getValue()}</span> }),
  helper.accessor("rankDelta", {
    header: "Δ rank",
    cell: (c) => <Delta value={c.getValue()} format={rankDelta} label="Rank change from adding news" />,
  }),
  helper.accessor("newsCount", { header: "PASS news", cell: (c) => (c.getValue() > 0 ? <span className="num">{c.getValue()}</span> : <NoNews />) }),
  helper.display({
    id: "features",
    header: () => (
      <span className="inline-flex flex-col items-end leading-4">
        Sentiment
        <span className="font-normal text-subtle">avg / trend / shock</span>
      </span>
    ),
    cell: ({ row }) => (
      <span className="num inline-flex items-center justify-end gap-1.5 whitespace-nowrap">
        {sent(row.original.sentAvg)}
        <span className="text-subtle">/</span>
        {sent(row.original.sentTrend)}
        <span className="text-subtle">/</span>
        {sent(row.original.sentShock)}
      </span>
    ),
  }),
  helper.display({
    id: "driver",
    header: "Top driver article",
    cell: ({ row }) => {
      const a = row.original.drivers[0];
      if (!a) return <span className="text-caption text-subtle">No PASS article before this date</span>;
      return (
        <div className="ms-auto w-[260px]">
          <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar block truncate text-right text-text-2 hover:text-link hover:underline" title={a.title}>
            {a.title}
          </a>
          <div className="text-caption text-muted-foreground">
            {SOURCE_LABEL[a.source]}, {session(a.sessionDate)}
            {row.original.drivers.length > 1 && !row.getIsExpanded() && (
              <button type="button" onClick={row.getToggleExpandedHandler()} className="ml-2 font-medium text-link hover:underline">
                +{row.original.drivers.length - 1} more
              </button>
            )}
          </div>
        </div>
      );
    },
  }),
  helper.display({
    id: "why",
    header: () => <span className="sr-only">Explain</span>,
    cell: ({ row }) => <WhyLink ticker={row.original.ticker} asOf={asOf} />,
  }),
]);

function WhyLink({ ticker, asOf }: { ticker: string; asOf: string }) {
  return (
    <Link
      href={`/explainability?view=sample&ticker=${ticker}&asof=${asOf}`}
      className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-[12px] font-medium whitespace-nowrap text-link hover:bg-surface-2"
      aria-label={`Why did ${ticker} move? Open the explainability waterfall`}
    >
      <Microscope className="size-3.5" aria-hidden />
      Why?
    </Link>
  );
}

const NUMERIC = new Set(["rankQuant", "rankNews", "rankDelta", "newsCount", "features"]);

export function RankMoversTable({ movers, asOf }: { movers: RankMover[]; asOf: string }) {
  const columns = useMemo(() => makeColumns(asOf), [asOf]);
  const table = useTable({
    features,
    columns,
    data: movers,
    getRowCanExpand: (row) => row.original.drivers.length > 0,
    initialState: { sorting: [] },
  });

  return (
    <div className="relative -mx-5 overflow-x-auto px-5">
      <table className="w-full min-w-[900px] text-dense">
        <caption className="sr-only">Stocks whose rank changed most when news features were added</caption>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id} className="border-b border-border text-[12px] text-muted-foreground">
              {group.headers.map((header) => {
                const sortable = header.column.getCanSort();
                const dir = header.column.getIsSorted();
                const SortIcon = dir === "asc" ? ArrowUpNarrowWide : dir === "desc" ? ArrowDownWideNarrow : ArrowDownUp;
                return (
                  <th
                    key={header.id}
                    scope="col"
                    aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : sortable ? "none" : undefined}
                    className={cn("py-2 pr-3 align-bottom font-medium", NUMERIC.has(header.column.id) ? "text-right" : "text-left", header.column.id === "driver" && "text-right")}
                  >
                    {header.isPlaceholder ? null : sortable ? (
                      <button type="button" onClick={header.column.getToggleSortingHandler()} className="inline-flex items-center gap-1 hover:text-foreground">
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
          {table.getRowModel().rows.map((row) => (
            <Fragment key={row.id}>
              <tr className={cn("border-b border-border/60", row.getIsExpanded() && "border-transparent bg-surface-2/50")}>
                {row.getAllCells().map((cell) => (
                  <td key={cell.id} className={cn("py-2 pr-3 align-middle", NUMERIC.has(cell.column.id) && "text-right", cell.column.id === "driver" && "text-right")}>
                    <table.FlexRender cell={cell} />
                  </td>
                ))}
              </tr>
              {row.getIsExpanded() && (
                <tr className="border-b border-border/60 bg-surface-2/50">
                  <td />
                  <td colSpan={row.getAllCells().length - 1} className="pr-3 pb-3">
                    <DriverList mover={row.original} />
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DriverList({ mover }: { mover: RankMover }) {
  return (
    <div>
      <div className="mb-1.5 text-caption text-muted-foreground">
        PASS articles before the rebalance that drive {mover.ticker}&rsquo;s news features (titles and dates are real; sentiment is illustrative)
      </div>
      <ul className="divide-y divide-border/60 rounded-md border border-border bg-surface-1">
        {mover.drivers.map((a) => (
          <li key={a.articleId} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2">
            <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar min-w-0 flex-1 text-right text-text-2 hover:text-link hover:underline">
              {a.title}
              <ExternalLink className="ms-1 inline size-3 text-subtle" aria-label="(opens source in a new tab)" />
            </a>
            <span className="text-caption whitespace-nowrap text-muted-foreground">
              {SOURCE_LABEL[a.source]}, {session(a.sessionDate)}
            </span>
            <span className="rounded-sm border border-border px-1.5 text-[11px] leading-5 text-muted-foreground">{EVENT_LABEL[a.event]}</span>
            <span className="num w-14 text-right text-caption">
              <Delta value={a.score} format={(x) => num(x, 2, true)} label="Sentiment score" />
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
