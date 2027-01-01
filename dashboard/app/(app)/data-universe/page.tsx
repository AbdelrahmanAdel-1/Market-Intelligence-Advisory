import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, SwatchKey } from "@/components/charts/chart-parts";
import { CoverageHeatmap } from "@/components/data-universe/coverage-heatmap";
import { MembershipMatrix } from "@/components/data-universe/membership-matrix";
import { lane, matrix, POC_YEAR, reviewColumns, SOURCE_COLORS, sourceName } from "@/components/data-universe/model";
import { SourceVolume, type SourceMonth } from "@/components/data-universe/source-volume";
import { Swimlane } from "@/components/data-universe/swimlane";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getDataSummary, getDataUniverse, getNewsCoverage, listPocCompanies } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, month } from "@/lib/format";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("data.title") };
}

const PAGE_PROVENANCE: Provenance = {
  kind: "real",
  note: "Every number on this page is counted live from the project database.",
  sources: ["PostgreSQL"],
};

export default async function DataUniversePage() {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("data.title")}
        description={tp("data.description")}
        provenance={PAGE_PROVENANCE}
      />
      <Suspense fallback={<PanelSkeleton height={640} />}>
        <DataUniverse />
      </Suspense>
    </>
  );
}

async function DataUniverse() {
  const [live, universe, news, poc] = await Promise.all([getDataSummary(), getDataUniverse(), getNewsCoverage(), listPocCompanies()]);
  if (!live.ok) return <RiskUnavailable problem={live.problem} />;
  if (!universe.ok) return <RiskUnavailable problem={universe.problem} />;
  if (!news.ok) return <RiskUnavailable problem={news.problem} />;
  const db = live.data;
  const u = universe.data;
  const cov = news.data;
  const linkable = poc.ok ? poc.data.map((c) => c.ticker) : [];

  const columns = reviewColumns(u.periods);
  const cells = lane(u.periods);
  const rows = matrix(u);
  const stored = u.periods.reduce((s, p) => s + p.members.length, 0);
  const stated = u.periods.reduce((s, p) => s + (p.statedCount ?? 0), 0);
  const short = u.periods.filter((p) => p.statedCount != null && p.statedCount !== p.members.length).length;

  const sources = cov.bySource.map((s, i) => ({ key: `s${i}`, label: sourceName(s.name) }));
  const perMonth: SourceMonth[] = cov.months.map((m, i) => ({ month: m, ...Object.fromEntries(cov.bySource.map((s, j) => [`s${j}`, s.counts[i]])) }));
  const unlinked = cov.links.articles - cov.links.linkedArticles;
  const merged = cov.records.sourceRecords - cov.records.articles;

  return (
    <div className="grid grid-cols-12 gap-6">
      {/* ── what the research stands on ───────────────────────────────── */}
      <Panel
        id="database"
        className="col-span-12 main-lg:col-span-7"
        title="The data layer"
        description={`Everything in the project database. Prices from ${date(db.prices.first)} to ${date(db.prices.last)}.`}
        provenance={live.provenance}
        footnote={`News by source: ${db.newsBySource.map((s) => `${sourceName(s.name)} ${int(s.rows)}`).join(", ")}. ${int(db.indexPeriods)} index review periods are stored for point-in-time membership.`}
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 main-sm:grid-cols-4">
          <Stat label="Securities" value={int(db.securities)} note={`${int(db.securitiesWithPrices)} with prices`} />
          <Stat label="Daily price rows" value={int(db.prices.rows)} note={`${date(db.prices.first)} to ${date(db.prices.last)}`} />
          {db.indices.slice(0, 1).map((ix) => (
            <Stat key={ix.name} label={`${ix.name} index days`} value={int(ix.rows)} note={`${date(ix.first)} to ${date(ix.last)}`} />
          ))}
          <Stat label="News articles" value={int(db.news.rows)} note={`${date(db.news.first)} to ${date(db.news.last)}`} />
        </dl>
      </Panel>

      <Panel
        id="poc"
        className="col-span-12 main-lg:col-span-5"
        title="The prototype study"
        description={`What every model and news page in this app uses: the ${int(db.poc.companies)} companies in this prototype, one year of news.`}
        provenance={live.provenance}
        footnote="Only articles that passed the quality checks feed the news-event numbers; held articles stay visible but unused."
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4">
          <Stat label="Companies" value={int(db.poc.companies)} note={`${int(db.poc.prices.rows)} daily prices`} />
          <Stat label="Articles" value={int(db.poc.articles.rows)} note={`${date(db.poc.articles.first)} to ${date(db.poc.articles.last)}`} />
          <Stat label="Article-company links" value={int(db.poc.articleCompanyLinks)} note="each scored for news tone" />
          <Stat
            label="Approved for news events"
            value={db.poc.llmApprovedArticles == null ? "—" : int(db.poc.llmApprovedArticles)}
            note={db.poc.llmArticles == null ? "no news-event run loaded" : `of ${int(db.poc.llmArticles)} read for events`}
          />
        </dl>
      </Panel>

      {/* ── point-in-time universe ────────────────────────────────────── */}
      <Panel
        id="membership"
        className="col-span-12"
        title="EGX100 membership by review"
        description="Membership changes only at the semi-annual reviews. Each ranking uses the members in effect on its date. The reviews that overlap the study year are highlighted."
        provenance={universe.provenance}
        footnote={
          short > 0
            ? `${short} of ${u.periods.length} reviews store fewer members than the review states (${int(stored)} stored against ${int(stated)} stated in total). The gap is shown as it is; nothing is filled in.`
            : "Every review stores as many members as it states."
        }
      >
        <Swimlane columns={columns} cells={cells} />
        <h3 className="mt-6 mb-1 text-dense font-semibold text-foreground">Members per security</h3>
        <p className="mb-3 max-w-[80ch] text-dense text-muted-foreground">
          Every security that was ever an EGX100 member, under its latest ticker. EGX30 membership is not stored in the database, so it is not shown.
        </p>
        <MembershipMatrix rows={rows} columns={columns} linkable={linkable} />
      </Panel>

      {/* ── news coverage ─────────────────────────────────────────────── */}
      <ChartPanel
        id="source-volume"
        className="col-span-12"
        title="Articles per month"
        description={`All ${int(cov.links.articles)} articles in the database, by month of publication in Cairo time and by source.`}
        provenance={news.provenance}
        legend={<Legend items={sources.map((s, i) => ({ key: s.key, label: s.label, marker: <SwatchKey color={SOURCE_COLORS[i % SOURCE_COLORS.length]} /> }))} />}
        table={
          <DataTable
            caption="Articles per month by source"
            head={["Month", ...sources.map((s) => s.label), "Total"]}
            rows={cov.months.map((m, i) => [month(m), ...cov.bySource.map((s) => int(s.counts[i])), int(cov.bySource.reduce((t, s) => t + s.counts[i], 0))])}
          />
        }
      >
        <SourceVolume data={perMonth} sources={sources} />
      </ChartPanel>

      <ChartPanel
        id="coverage"
        className="col-span-12"
        title="News coverage by company"
        description="Articles linked to each company per month. Blank means no articles, which the models treat as missing news, not neutral news."
        provenance={news.provenance}
        table={
          <DataTable
            caption="Articles per company: total and months with news"
            head={["Company", "Articles", "Months with news"]}
            rows={cov.byCompany.map((c) => [c.ticker, int(c.total), `${c.counts.filter((x) => x > 0).length} of ${cov.months.length}`])}
          />
        }
      >
        <CoverageHeatmap coverage={cov} poc={POC_YEAR} linkable={linkable} />
      </ChartPanel>

      {/* ── how articles reach the companies ──────────────────────────── */}
      <Panel
        id="links"
        className="col-span-12 main-lg:col-span-7"
        title="How articles are linked to companies"
        description="Each link between an article and a company keeps the method that made it, exactly as recorded in the database."
        provenance={news.provenance}
      >
        <dl className="mb-5 grid grid-cols-2 gap-x-6 gap-y-4 main-sm:grid-cols-4">
          <Stat label="Linked articles" value={int(cov.links.linkedArticles)} note={`of ${int(cov.links.articles)}`} />
          <Stat label="Not linked" value={int(unlinked)} note="market or macro news" />
          <Stat label="Companies covered" value={int(cov.links.companies)} note="with at least one link" />
          <Stat label="Links" value={int(cov.links.links)} note="an article can name several" />
        </dl>
        <DataTable
          caption="Article-company links by recorded method"
          head={["Method recorded", "Links", "Share"]}
          rows={cov.links.methods.map((m) => [
            m.method ? <span className="font-mono text-[12px] break-all">{m.method}</span> : <span className="text-muted-foreground">Not recorded</span>,
            int(m.links),
            `${((100 * m.links) / Math.max(cov.links.links, 1)).toFixed(1)}%`,
          ])}
        />
      </Panel>

      <Panel id="records" className="col-span-12 main-lg:col-span-5" title="From source records to articles" description="Every scraped record is kept with its source snapshot, so each article can be traced back." provenance={news.provenance}>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4">
          <Stat label="Source records" value={int(cov.records.sourceRecords)} note="in news_article_provenance" />
          <Stat label="Unique articles" value={int(cov.records.articles)} note={`${int(merged)} repeat records merged`} />
          <Stat label="Records with a rejection reason" value={int(cov.records.withRejectionReasons)} />
        </dl>
      </Panel>

      <Panel id="rules" className="col-span-12" title="Rules applied" description="Fixed for the whole project, so every page reads the same article set.">
        <dl className="grid gap-4 text-dense main-md:grid-cols-3">
          <Rule term="Session mapping">
            Sessions run Sunday to Thursday. An article published after the session&apos;s close in Cairo (14:30, or 13:30 in Ramadan), or on a Friday, Saturday or holiday, maps to the next session, using the trading calendar in the database.
          </Rule>
          <Rule term="One identity per security">Articles, prices and index members join on the company id (EGXCO_ plus the ISIN), never on a ticker or a name.</Rule>
          <Rule term="Reuse rights">Al Mal bulk reuse permission is not confirmed, so the app shows title, a short excerpt and a link to the source, never full bodies.</Rule>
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
