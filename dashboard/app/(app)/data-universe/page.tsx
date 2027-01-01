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
import { date, int, month, pct } from "@/lib/format";
import { arN, bi } from "@/lib/bi";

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
        title={bi("The data layer", "طبقة البيانات")}
        description={bi(`Everything in the project database. Prices from ${date(db.prices.first)} to ${date(db.prices.last)}.`, `كل ما في قاعدة بيانات المشروع. الأسعار من ${date(db.prices.first)} إلى ${date(db.prices.last)}.`)}
        provenance={live.provenance}
        footnote={bi(
          `News by source: ${db.newsBySource.map((s) => `${sourceName(s.name)} ${int(s.rows)}`).join(", ")}. ${int(db.indexPeriods)} index review periods are stored for point-in-time membership.`,
          `الأخبار حسب المصدر: ${db.newsBySource.map((s) => `${sourceName(s.name)} ${int(s.rows)}`).join("، ")}. ${arN(db.indexPeriods, "فترة مراجعة", "فترات مراجعة")} للمؤشر محفوظة لمعرفة العضوية في كل تاريخ.`,
        )}
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 main-sm:grid-cols-4">
          <Stat label={bi("Securities", "الأوراق المالية")} value={int(db.securities)} note={bi(`${int(db.securitiesWithPrices)} with prices`, `${int(db.securitiesWithPrices)} لها أسعار`)} />
          <Stat label={bi("Daily price rows", "صفوف الأسعار اليومية")} value={int(db.prices.rows)} note={range(db.prices.first, db.prices.last)} />
          {db.indices.slice(0, 1).map((ix) => (
            <Stat key={ix.name} label={bi(`${ix.name} index days`, `أيام مؤشر ${ix.name}`)} value={int(ix.rows)} note={range(ix.first, ix.last)} />
          ))}
          <Stat label={bi("News articles", "المقالات الإخبارية")} value={int(db.news.rows)} note={range(db.news.first, db.news.last)} />
        </dl>
      </Panel>

      <Panel
        id="poc"
        className="col-span-12 main-lg:col-span-5"
        title={bi("The prototype study", "دراسة النموذج الأولي")}
        description={bi(`What every model and news page in this app uses: the ${int(db.poc.companies)} companies in this prototype, one year of news.`, `ما تستخدمه كل النماذج وصفحات الأخبار في هذا التطبيق: ${arN(db.poc.companies, "شركة", "شركات")} في هذا النموذج الأولي، وسنة واحدة من الأخبار.`)}
        provenance={live.provenance}
        footnote={bi("Only articles that passed the quality checks feed the news-event numbers; held articles stay visible but unused.", "المقالات التي اجتازت فحوصات الجودة وحدها تغذي أرقام أحداث الأخبار؛ أما المعلَّقة فتبقى ظاهرة لكنها غير مستخدمة.")}
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4">
          <Stat label={bi("Companies", "الشركات")} value={int(db.poc.companies)} note={bi(`${int(db.poc.prices.rows)} daily prices`, `${int(db.poc.prices.rows)} سعر يومي`)} />
          <Stat label={bi("Articles", "المقالات")} value={int(db.poc.articles.rows)} note={range(db.poc.articles.first, db.poc.articles.last)} />
          <Stat label={bi("Article-company links", "روابط المقالات بالشركات")} value={int(db.poc.articleCompanyLinks)} note={bi("each scored for news tone", "لكل منها نبرة أخبار")} />
          <Stat
            label={bi("Approved for news events", "معتمد لأحداث الأخبار")}
            value={db.poc.llmApprovedArticles == null ? "—" : int(db.poc.llmApprovedArticles)}
            note={db.poc.llmArticles == null ? bi("no news-event run loaded", "لم يُحمَّل تشغيل لأحداث الأخبار") : bi(`of ${int(db.poc.llmArticles)} read for events`, `من ${int(db.poc.llmArticles)} قُرئت لاستخراج الأحداث`)}
          />
        </dl>
      </Panel>

      {/* ── point-in-time universe ────────────────────────────────────── */}
      <Panel
        id="membership"
        className="col-span-12"
        title={bi("EGX100 membership by review", "عضوية EGX100 حسب المراجعة")}
        description={bi("Membership changes only at the semi-annual reviews. Each ranking uses the members in effect on its date. The reviews that overlap the study year are highlighted.", "تتغير العضوية فقط في المراجعات نصف السنوية. كل ترتيب يستخدم الأعضاء السارين في تاريخه. المراجعات المتداخلة مع سنة الدراسة مميَّزة.")}
        provenance={universe.provenance}
        footnote={
          short > 0
            ? bi(
                `${short} of ${u.periods.length} reviews store fewer members than the review states (${int(stored)} stored against ${int(stated)} stated in total). The gap is shown as it is; nothing is filled in.`,
                `${short} من ${u.periods.length} مراجعة تحفظ أعضاء أقل مما تعلنه المراجعة (${int(stored)} محفوظ مقابل ${int(stated)} معلن إجمالًا). الفجوة معروضة كما هي؛ ولم يُملأ شيء.`,
              )
            : bi("Every review stores as many members as it states.", "كل مراجعة تحفظ عدد الأعضاء الذي تعلنه.")
        }
      >
        <Swimlane columns={columns} cells={cells} />
        <h3 className="mt-6 mb-1 text-dense font-semibold text-foreground">{bi("Members per security", "العضوية لكل ورقة مالية")}</h3>
        <p className="mb-3 max-w-[80ch] text-dense text-muted-foreground">
          {bi("Every security that was ever an EGX100 member, under its latest ticker. EGX30 membership is not stored in the database, so it is not shown.", "كل ورقة مالية كانت يومًا عضوًا في EGX100، برمزها الأحدث. عضوية EGX30 غير محفوظة في قاعدة البيانات، لذا لا تظهر.")}
        </p>
        <MembershipMatrix rows={rows} columns={columns} linkable={linkable} />
      </Panel>

      {/* ── news coverage ─────────────────────────────────────────────── */}
      <ChartPanel
        id="source-volume"
        className="col-span-12"
        title={bi("Articles per month", "المقالات في كل شهر")}
        description={bi(`All ${int(cov.links.articles)} articles in the database, by month of publication in Cairo time and by source.`, `كل المقالات في قاعدة البيانات (${int(cov.links.articles)})، حسب شهر النشر بتوقيت القاهرة وحسب المصدر.`)}
        provenance={news.provenance}
        legend={<Legend items={sources.map((s, i) => ({ key: s.key, label: s.label, marker: <SwatchKey color={SOURCE_COLORS[i % SOURCE_COLORS.length]} /> }))} />}
        table={
          <DataTable
            caption={bi("Articles per month by source", "المقالات في كل شهر حسب المصدر")}
            head={[bi("Month", "الشهر"), ...sources.map((s) => s.label), bi("Total", "المجموع")]}
            rows={cov.months.map((m, i) => [month(m), ...cov.bySource.map((s) => int(s.counts[i])), int(cov.bySource.reduce((t, s) => t + s.counts[i], 0))])}
          />
        }
      >
        <SourceVolume data={perMonth} sources={sources} />
      </ChartPanel>

      <ChartPanel
        id="coverage"
        className="col-span-12"
        title={bi("News coverage by company", "التغطية الإخبارية حسب الشركة")}
        description={bi("Articles linked to each company per month. Blank means no articles, which the models treat as missing news, not neutral news.", "المقالات المرتبطة بكل شركة في كل شهر. الفراغ يعني لا مقالات، وتعامله النماذج كأخبار غائبة لا كأخبار محايدة.")}
        provenance={news.provenance}
        table={
          <DataTable
            caption={bi("Articles per company: total and months with news", "المقالات لكل شركة: المجموع والأشهر التي فيها أخبار")}
            head={[bi("Company", "الشركة"), bi("Articles", "المقالات"), bi("Months with news", "أشهر فيها أخبار")]}
            rows={cov.byCompany.map((c) => [c.ticker, int(c.total), bi(`${c.counts.filter((x) => x > 0).length} of ${cov.months.length}`, `${c.counts.filter((x) => x > 0).length} من ${cov.months.length}`)])}
          />
        }
      >
        <CoverageHeatmap coverage={cov} poc={POC_YEAR} linkable={linkable} />
      </ChartPanel>

      {/* ── how articles reach the companies ──────────────────────────── */}
      <Panel
        id="links"
        className="col-span-12 main-lg:col-span-7"
        title={bi("How articles are linked to companies", "كيف تُربط المقالات بالشركات")}
        description={bi("Each link between an article and a company keeps the method that made it, exactly as recorded in the database.", "كل رابط بين مقال وشركة يحتفظ بالطريقة التي أنشأته، كما سُجّلت في قاعدة البيانات تمامًا.")}
        provenance={news.provenance}
      >
        <dl className="mb-5 grid grid-cols-2 gap-x-6 gap-y-4 main-sm:grid-cols-4">
          <Stat label={bi("Linked articles", "مقالات مرتبطة")} value={int(cov.links.linkedArticles)} note={bi(`of ${int(cov.links.articles)}`, `من ${int(cov.links.articles)}`)} />
          <Stat label={bi("Not linked", "غير مرتبطة")} value={int(unlinked)} note={bi("market or macro news", "أخبار السوق أو الاقتصاد الكلي")} />
          <Stat label={bi("Companies covered", "الشركات المغطاة")} value={int(cov.links.companies)} note={bi("with at least one link", "برابط واحد على الأقل")} />
          <Stat label={bi("Links", "الروابط")} value={int(cov.links.links)} note={bi("an article can name several", "قد يذكر المقال عدة شركات")} />
        </dl>
        <DataTable
          caption={bi("Article-company links by recorded method", "روابط المقالات بالشركات حسب الطريقة المسجلة")}
          head={[bi("Method recorded", "الطريقة المسجلة"), bi("Links", "الروابط"), bi("Share", "النسبة")]}
          rows={cov.links.methods.map((m) => [
            m.method ? <span className="font-mono text-[12px] break-all">{m.method}</span> : <span className="text-muted-foreground">{bi("Not recorded", "غير مسجلة")}</span>,
            int(m.links),
            pct(m.links / Math.max(cov.links.links, 1), 1),
          ])}
        />
      </Panel>

      <Panel id="records" className="col-span-12 main-lg:col-span-5" title={bi("From source records to articles", "من سجلات المصادر إلى المقالات")} description={bi("Every scraped record is kept with its source snapshot, so each article can be traced back.", "كل سجل جُمع يُحفظ مع لقطة مصدره، ليمكن تتبع كل مقال إلى أصله.")} provenance={news.provenance}>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4">
          <Stat label={bi("Source records", "سجلات المصادر")} value={int(cov.records.sourceRecords)} note={bi("in news_article_provenance", "في news_article_provenance")} />
          <Stat label={bi("Unique articles", "مقالات فريدة")} value={int(cov.records.articles)} note={bi(`${int(merged)} repeat records merged`, `دُمج ${int(merged)} سجل مكرر`)} />
          <Stat label={bi("Records with a rejection reason", "سجلات لها سبب رفض")} value={int(cov.records.withRejectionReasons)} />
        </dl>
      </Panel>

      <Panel id="rules" className="col-span-12" title={bi("Rules applied", "القواعد المطبقة")} description={bi("Fixed for the whole project, so every page reads the same article set.", "ثابتة للمشروع كله، فتقرأ كل صفحة مجموعة المقالات نفسها.")}>
        <dl className="grid gap-4 text-dense main-md:grid-cols-3">
          <Rule term={bi("Trading-day mapping", "ربط المقال بيوم التداول")}>
            {bi(
              "Trading days run Sunday to Thursday. An article published after the cut-off in Cairo (14:30, or 13:30 in Ramadan), or on a Friday, Saturday or holiday, counts for the next trading day, using the trading calendar in the database.",
              "أيام التداول من الأحد إلى الخميس. المقال المنشور بعد موعد الفصل بتوقيت القاهرة (14:30، أو 13:30 في رمضان)، أو يوم جمعة أو سبت أو عطلة، يُحتسب ليوم التداول التالي، حسب تقويم التداول في قاعدة البيانات.",
            )}
          </Rule>
          <Rule term={bi("One identity per security", "هوية واحدة لكل ورقة مالية")}>{bi("Articles, prices and index members join on the company id (EGXCO_ plus the ISIN), never on a ticker or a name.", "تُربط المقالات والأسعار وأعضاء المؤشر برقم الشركة (EGXCO_ مع رقم ISIN)، لا بالرمز ولا بالاسم أبدًا.")}</Rule>
          <Rule term={bi("Reuse rights", "حقوق إعادة الاستخدام")}>{bi("Al Mal bulk reuse permission is not confirmed, so the app shows title, a short excerpt and a link to the source, never full bodies.", "إذن إعادة استخدام محتوى «المال» بالجملة غير مؤكَّد، لذا يعرض التطبيق العنوان ومقتطفًا قصيرًا ورابطًا للمصدر، ولا يعرض النص الكامل أبدًا.")}</Rule>
        </dl>
      </Panel>
    </div>
  );
}

const range = (a: string | null | undefined, b: string | null | undefined) => bi(`${date(a)} to ${date(b)}`, `من ${date(a)} إلى ${date(b)}`);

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
