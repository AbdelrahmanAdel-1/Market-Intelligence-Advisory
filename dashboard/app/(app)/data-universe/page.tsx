import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, SwatchKey } from "@/components/charts/chart-parts";
import { CoverageHeatmap } from "@/components/data-universe/coverage-heatmap";
import { MembershipMatrix } from "@/components/data-universe/membership-matrix";
import { lanes, matrix, reviewColumns, SOURCE_COLORS } from "@/components/data-universe/model";
import { BODY_STATUS, CountList, DedupFunnel, MatchLevels, QUALITY_FLAG } from "@/components/data-universe/quality";
import { SourceVolume } from "@/components/data-universe/source-volume";
import { Swimlane } from "@/components/data-universe/swimlane";
import { resolveContext } from "@/lib/context";
import { getCoverage, getDataQuality, getMeta, getUniverse } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, month } from "@/lib/format";

export const metadata: Metadata = { title: "Data & universe" };

type SearchParams = Record<string, string | string[] | undefined>;

const PAGE_PROVENANCE: Provenance = {
  kind: "mixed",
  note: "News coverage and the preparation report are real. Index membership beyond the real Al Mal snapshot tags, and the EGX30, are illustrative until the security master is wired.",
  sources: ["Al Mal", "Amwal Al Ghad"],
};

export default function DataUniversePage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Data & universe"
        description="What the research stands on: who was in the index at each review, how much real news covers each company, and what preparation removed or flagged."
        provenance={PAGE_PROVENANCE}
      />
      <Suspense fallback={<PanelSkeleton height={640} />}>
        <DataUniverse searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function DataUniverse({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const [{ data: meta }, universe, coverage, quality] = await Promise.all([getMeta(), getUniverse(), getCoverage(), getDataQuality()]);
  const ctx = resolveContext(params, meta);
  const u = universe.data;
  const cov = coverage.data;
  const q = quality.data;

  const names = new Map(cov.byCompany.map((c) => [c.ticker, c.name]));
  const columns = reviewColumns(u.reviews, ctx.asOf);
  const rows = matrix(u.reviews, (t) => names.get(t) ?? t);
  const sources = cov.months.map((m, i) => ({ month: m, amwal: cov.bySource.amwal?.[i] ?? 0, almal: cov.bySource.almal?.[i] ?? 0 }));
  const almalUnique = q.uniqueBySource["Al Mal"] ?? 0;
  const almalRaw = q.rawBySource["Al Mal"] ?? 0;
  const sm = u.securityMaster;

  return (
    <div className="grid grid-cols-12 gap-6">
      {/* ── what the research stands on ───────────────────────────────── */}
      <Panel
        id="corpus"
        className="col-span-12 lg:col-span-7"
        title="News corpus"
        description={`${month(q.dateRangeUtc[0])} to ${month(q.dateRangeUtc[1])}, ${q.months} months, two Arabic sources.`}
        provenance={quality.provenance}
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          <Stat label="Unique articles" value={int(q.uniqueArticles)} note={`from ${int(q.rawRecords)} raw records`} />
          <Stat label="Linked to a company" value={int(q.articlesWithCompanies)} note={`${int(q.articlesAliasTagged)} by alias only`} />
          <Stat label="Companies covered" value={int(q.distinctCompanies)} note="with at least one link" />
          <Stat label="Unlinked" value={int(q.uniqueArticles - q.articlesWithCompanies)} note="market or macro news" />
        </dl>
      </Panel>

      <Panel
        id="security-master"
        className="col-span-12 lg:col-span-5"
        title="Security master"
        description="Stated figures from the data layer. Its exports are not in this repo yet."
        footnote={`Source: ${sm.source}. Until the exports arrive, prices, the EGX30 and most membership in this app are illustrative.`}
      >
        <dl className="grid grid-cols-3 gap-x-6 gap-y-4">
          <Stat label="Securities" value={int(sm.securities)} />
          <Stat label="Daily price rows" value={int(sm.priceRows)} />
          <Stat label="EGX30 index days" value={int(sm.egx30Days)} />
        </dl>
      </Panel>

      {/* ── point-in-time universe ────────────────────────────────────── */}
      <Panel
        id="membership"
        className="col-span-12"
        title="Index membership by review"
        description={`Membership changes only at the semi-annual reviews. Each rebalance ranks the EGX100 members in effect on its date; the as-of date is ${date(ctx.asOf)}.`}
        provenance={universe.provenance}
      >
        <Swimlane columns={columns} lanes={lanes(u.reviews)} />
        <h3 className="mt-6 mb-1 text-dense font-semibold text-foreground">Members per security</h3>
        <p className="mb-3 max-w-[80ch] text-dense text-muted-foreground">
          Securities with a dot appear in the real Al Mal index snapshot for that review. The rest of the EGX100, and the EGX30 split, are generated.
        </p>
        <MembershipMatrix rows={rows} columns={columns} />
      </Panel>

      {/* ── real news coverage ────────────────────────────────────────── */}
      <ChartPanel
        id="source-volume"
        className="col-span-12"
        title="Articles per month"
        description="Unique articles after de-duplication, by source. Months on or after the as-of date are greyed."
        provenance={coverage.provenance}
        legend={
          <Legend
            items={[
              { key: "almal", label: "Al Mal", marker: <SwatchKey color={SOURCE_COLORS.almal} /> },
              { key: "amwal", label: "Amwal Al Ghad", marker: <SwatchKey color={SOURCE_COLORS.amwal} /> },
            ]}
          />
        }
        table={<DataTable caption="Unique articles per month by source" head={["Month", "Al Mal", "Amwal Al Ghad", "Total"]} rows={sources.map((s) => [month(s.month), int(s.almal), int(s.amwal), int(s.almal + s.amwal)])} />}
      >
        <SourceVolume data={sources} asOf={ctx.asOf} />
      </ChartPanel>

      <ChartPanel
        id="coverage"
        className="col-span-12"
        title="News coverage by company"
        description="Articles linked to each company per month. Blank means no articles, which the model treats as missing news, not neutral news."
        provenance={coverage.provenance}
        table={
          <DataTable
            caption="Articles per company: total, Al Mal tags and alias-derived links"
            head={["Company", "Al Mal tags", "Alias-derived", "Total", "Months with news"]}
            rows={cov.byCompany.map((c) => {
              const v = c.verified.reduce((s, x) => s + x, 0);
              const a = c.aliasDerived.reduce((s, x) => s + x, 0);
              const active = c.verified.filter((x, i) => x + c.aliasDerived[i] > 0).length;
              return [c.ticker, int(v), int(a), int(v + a), `${active} of ${cov.months.length}`];
            })}
          />
        }
      >
        <CoverageHeatmap coverage={cov} asOf={ctx.asOf} />
      </ChartPanel>

      {/* ── real data-quality flags ───────────────────────────────────── */}
      <Panel id="dedup" className="col-span-12 lg:col-span-5" title="From raw records to unique articles" description="Each step of the preparation script, in order." provenance={quality.provenance}>
        <DedupFunnel r={q} />
      </Panel>

      <Panel
        id="match-levels"
        className="col-span-12 lg:col-span-7"
        title="How articles are linked to companies"
        description="Every link keeps its match level. Review and unverified links are labelled wherever they appear."
        provenance={quality.provenance}
      >
        <MatchLevels r={q} />
      </Panel>

      <Panel id="extraction" className="col-span-12 lg:col-span-7" title="Al Mal extraction flags" description="Reported by the scraper for each page and carried through unchanged." provenance={quality.provenance}>
        <div className="grid gap-6 md:grid-cols-2">
          <CountList counts={q.almalBodyStatus} labels={BODY_STATUS} base={almalRaw} caption={`Body status, over ${int(almalRaw)} raw Al Mal records`} />
          <CountList counts={q.almalQualityFlags} labels={QUALITY_FLAG} base={almalUnique} caption={`Quality flags, over ${int(almalUnique)} unique Al Mal articles (an article can carry several)`} />
        </div>
      </Panel>

      <Panel id="rules" className="col-span-12 lg:col-span-5" title="Rules applied" description="Fixed in preparation, so every page reads the same article set." provenance={quality.provenance}>
        <dl className="grid gap-4 text-dense">
          <Rule term="Session mapping">
            Sessions run Sunday to Thursday. An article published after 14:30 Cairo time, or on a Friday or Saturday, maps to the next session. There is no holiday calendar yet.
          </Rule>
          <Rule term="Alias stoplist">
            <span className="flex flex-wrap gap-1.5">
              {q.aliasStoplist.map((w) => (
                <span key={w} dir="rtl" lang="ar" className="ar rounded-sm border border-border px-1.5 text-[14px]">
                  {w}
                </span>
              ))}
            </span>
            <span className="mt-1 block text-caption text-muted-foreground">Too ambiguous to tag a company, so these aliases are ignored.</span>
          </Rule>
          <Rule term="Reuse rights">Al Mal bulk reuse permission is not confirmed, so the app shows title, a short excerpt and a link to the source, never full bodies.</Rule>
          <Rule term="Report generated">
            <span className="num">{date(q.generatedAtUtc)}</span>
          </Rule>
        </dl>
      </Panel>
    </div>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-caption font-medium text-muted-foreground">{label}</dt>
      <dd className="num mt-1 text-[24px] leading-8 font-semibold text-foreground">{value}</dd>
      {note && <dd className="num text-caption text-muted-foreground">{note}</dd>}
    </div>
  );
}

function Rule({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="font-medium text-text-2">{term}</dt>
      <dd className="mt-0.5 text-muted-foreground">{children}</dd>
    </div>
  );
}
