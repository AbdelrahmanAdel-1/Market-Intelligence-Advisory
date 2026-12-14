import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { CompaniesTable, type CompanyListRow } from "@/components/company/companies-table";
import { resolveContext } from "@/lib/context";
import { getMeta, getRankings, listCompanies } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date } from "@/lib/format";

export const metadata: Metadata = { title: "Companies" };

type SearchParams = Record<string, string | string[] | undefined>;

const MIXED: Provenance = {
  kind: "mixed",
  note: "Companies, names and article counts are real (from the news tags). Sectors, ranks and sentiment are illustrative.",
  sources: ["Al Mal", "Amwal Al Ghad"],
};

export default function CompaniesPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader title="Companies" description="Every company the news covers, with its coverage and where it ranks at the as-of date. Open one for the full picture." provenance={MIXED} />
      <Suspense fallback={<PanelSkeleton height={520} />}>
        <Companies searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Companies({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const [{ data: companies }, { data: ranking }] = await Promise.all([listCompanies(), getRankings(ctx.asOf, ctx.model, ctx.k)]);
  const byTicker = new Map(ranking.rows.map((r) => [r.ticker, r]));

  const rows: CompanyListRow[] = companies.map((c) => {
    const r = byTicker.get(c.ticker);
    return {
      ticker: c.ticker,
      nameEn: c.nameEn,
      nameAr: c.nameAr,
      sector: c.sector,
      articles: c.articlesTotal,
      aliasShare: c.articlesTotal ? c.articlesAliasDerived / c.articlesTotal : 0,
      lastArticle: c.lastArticle?.slice(0, 10) ?? null,
      rank: r?.rankNews ?? null,
      rankDelta: r?.rankDelta ?? null,
      sentimentAvg: r?.sentimentAvg ?? null,
      newsCount: r?.newsCount ?? null,
    };
  });

  return (
    <Panel id="companies" title={`${companies.length} companies`} description="Sorted by coverage. Rank and sentiment use the global as-of date and model." provenance={MIXED}>
      <CompaniesTable rows={rows} asOfLabel={date(ctx.asOf)} />
    </Panel>
  );
}
