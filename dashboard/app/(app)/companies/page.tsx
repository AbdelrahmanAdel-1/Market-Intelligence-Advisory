import type { Metadata } from "next";
import { Suspense } from "react";
import { CompanyCard } from "@/components/company/poc-parts";
import { PageHeader } from "@/components/data/page-header";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { SkeletonBlock } from "@/components/data/states";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { listPocCompanies } from "@/lib/data";
import type { PocCompany, Provenance } from "@/lib/data/schemas";
import { session } from "@/lib/format";

export const metadata: Metadata = { title: "Companies" };

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  note: "Real data for the 15 POC companies, 1 Aug 2021 to 31 Jul 2022: EGX prices, the price model's risk rank and Laya news tone. Industry is public company information.",
  sources: ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"],
};

const SORTS = [
  { id: "risk", label: "Riskiest first" },
  { id: "name", label: "A to Z" },
  { id: "change", label: "Best year" },
  { id: "news", label: "Most news" },
] as const;
type Sort = (typeof SORTS)[number]["id"];

const ORDER: Record<Sort, (a: PocCompany, b: PocCompany) => number> = {
  risk: (a, b) => (a.riskRank ?? 99) - (b.riskRank ?? 99),
  name: (a, b) => a.nameEn.localeCompare(b.nameEn),
  change: (a, b) => (b.yearChange ?? -Infinity) - (a.yearChange ?? -Infinity),
  news: (a, b) => b.articles - a.articles,
};

export default function CompaniesPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Companies"
        description="The 15 companies in the proof of concept. Each card shows the price over the year, today's risk level and how much news there was. Open one for the details."
        provenance={REAL}
      />
      <Suspense fallback={<CardsSkeleton />}>
        <Companies searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Companies({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const result = await listPocCompanies();
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  const sort: Sort = SORTS.some((s) => s.id === params.sort) ? (params.sort as Sort) : "risk";
  const rows = [...result.data].sort(ORDER[sort]);
  const asOf = rows.find((r) => r.riskDate)?.riskDate;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <SegmentedLinks label="Sort by" options={[...SORTS]} current={sort} href={(id) => (id === "risk" ? "/companies" : `/companies?sort=${id}`)} />
        <p className="text-caption text-muted-foreground">
          Risk level and rank from the price model{asOf ? <> after the close of {session(asOf)}</> : null}. 1-year change uses adjusted prices.
        </p>
      </div>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
        {rows.map((c) => (
          <li key={c.ticker} className="min-w-0">
            <CompanyCard c={c} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function CardsSkeleton() {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
      {Array.from({ length: 6 }, (_, i) => (
        <SkeletonBlock key={i} className="h-[196px] rounded-lg" />
      ))}
    </div>
  );
}
