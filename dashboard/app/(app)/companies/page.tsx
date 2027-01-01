import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { CompanyCard } from "@/components/company/poc-parts";
import { PageHeader } from "@/components/data/page-header";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { SkeletonBlock } from "@/components/data/states";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { ContextBar } from "@/components/context/context-bar";
import { getRiskDay, listPocCompanies } from "@/lib/data";
import { hrefWith } from "@/lib/context";
import { MODELS } from "@/lib/models";
import { resolveContext } from "@/lib/model-context";
import type { PocCompany, Provenance } from "@/lib/data/schemas";
import { session } from "@/lib/format";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("companies.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  note: "Real data for the 15 companies in this prototype, 1 Aug 2021 to 31 Jul 2022: EGX prices, the selected model's volatility rank and news tone. Industry is public company information.",
  sources: ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"],
};

const SORTS = [
  { id: "risk", label: "Most volatile first" },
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

export default async function CompaniesPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("companies.title")}
        description={tp("companies.description")}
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
  const [result, ctx] = await Promise.all([listPocCompanies(), resolveContext(params)]);
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const day = await getRiskDay(ctx.date, ctx.model);
  if (!day.ok) return <RiskUnavailable problem={day.problem} />;
  // The volatility group and rank on each card come from the selected model on the selected day.
  const byTicker = new Map(day.data.rows.map((r) => [r.ticker, r]));
  const sort: Sort = SORTS.some((s) => s.id === params.sort) ? (params.sort as Sort) : "risk";
  const rows = result.data
    .map((c) => {
      const r = byTicker.get(c.ticker);
      return { ...c, riskRank: r?.rank ?? null, light: r?.light ?? null, riskDate: r ? day.data.date : null };
    })
    .sort(ORDER[sort]);
  const keep = new URLSearchParams();
  for (const key of ["model", "date"] as const) if (typeof params[key] === "string") keep.set(key, params[key] as string);
  const query = keep.size ? `?${keep}` : "";

  return (
    <div className="flex flex-col gap-4">
      <ContextBar ctx={ctx} path="/companies" params={params} />
      <div className="flex flex-wrap items-end justify-between gap-3">
        <SegmentedLinks label="Sort by" options={[...SORTS]} current={sort} href={(id) => hrefWith("/companies", params, { sort: id === "risk" ? "" : id })} />
        <p className="text-caption text-muted-foreground">
          Volatility group and rank from {MODELS[ctx.model].name} after the close of {session(ctx.date)}. 1-year change uses adjusted prices.
        </p>
      </div>
      <ul className="grid grid-cols-1 gap-3 main-sm:grid-cols-2 main-xl:grid-cols-3 main-2xl:grid-cols-4">
        {rows.map((c) => (
          <li key={c.ticker} className="min-w-0">
            <CompanyCard c={c} query={query} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function CardsSkeleton() {
  return (
    <div className="grid grid-cols-1 gap-3 main-sm:grid-cols-2 main-xl:grid-cols-3 main-2xl:grid-cols-4">
      {Array.from({ length: 6 }, (_, i) => (
        <SkeletonBlock key={i} className="h-[196px] rounded-lg" />
      ))}
    </div>
  );
}
