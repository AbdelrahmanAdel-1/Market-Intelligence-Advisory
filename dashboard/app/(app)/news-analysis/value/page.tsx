import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { ResearchPanel } from "@/components/news-analysis/sections";
import { GLOSSARY, InShort, More, PhaseTabs, Term } from "@/components/news-analysis/ux";
import { unseenNote } from "@/lib/models";
import { AblationRun, FlagChip, LlmResidualTable, ScreeningTable } from "@/components/news-analysis/value";
import { getModelCompare, getNewsValue } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, num, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";
import { arN, bi } from "@/lib/bi";
import { apiTextIn, tradingDays } from "@/i18n/data-ar";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("value.title") };
}

export default async function NewsValuePage() {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("value.title")}
        description={tp("value.description")}
      />
      <PhaseTabs active={3} />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <ValueBody />
      </Suspense>
    </>
  );
}

async function ValueBody() {
  const [result, analysis] = await Promise.all([getNewsValue(), getModelCompare("analysis")]);
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { research, llmResidual, llmResidualSummary: llmSummary, ablation, screening, blocks } = result.data;
  const unseenAnalysis = analysis.ok ? analysis.data.periods.find((p) => p.key === "final_test") : undefined;
  const llmNextDay = llmResidual.find((r) => r.sessions === 1 && r.test.startsWith("Event day vs no"));
  const llmVsNews = llmResidual.find((r) => r.sessions === 1 && r.test.startsWith("Event day vs other"));
  const nextDay = research.horizons.find((h) => h.sessions === 1);
  const adopted = ablation.runs.filter((r) => r.chosen !== "M0");
  const ranker = ablation.runs.find((r) => r.key === "ridge20");
  const ablationProv: Provenance = { kind: "real", note: bi("Real walk-forward experiments on the 15 POC companies, read from their saved summaries.", "تجارب حقيقية يتدرّب فيها النموذج على الماضي فقط، على الشركات الـ15 في النموذج الأولي، مقروءة من ملخصاتها المحفوظة."), sources: ["data/processed/ranking/*/summary.json"] };
  const real = llmIsReal(blocks.events);
  const screenProv: Provenance = real
    ? { kind: "real", note: bi("Volatility ranks, article counts and negative share are real; pending and strong-positive counts come from JAIS events on approved articles.", "ترتيب التذبذب وأعداد المقالات ونسبة السلبي حقيقية؛ وأعداد الأحداث غير المكتملة والإيجابية القوية مصدرها أحداث الأخبار في المقالات المقبولة."), sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: bi("Volatility ranks, article counts and negative share are real. Pending and strong-positive counts come from the illustrative LLM event block.", "ترتيب التذبذب وأعداد المقالات ونسبة السلبي حقيقية. أعداد الأحداث غير المكتملة والإيجابية القوية مصدرها قسم الأحداث التوضيحي."), sources: [...blocks.pulse.sources, ...blocks.events.sources] };
  const significant = llmResidual.filter((r) => r.p != null && r.p < 0.05).length;

  return (
    <div className="grid gap-6">
      <InShort
        items={[
          bi(
            `On news days, companies turned out ${num(nextDay?.newsVsNoNews.difference, 2, true)} places more volatile the next trading day than the price model said${llmNextDay?.difference != null ? `; on days with a news event, ${num(llmNextDay.difference, 2, true)}` : ""}. A consistent hint, not yet proof${llmSummary ? `: no test passes after correcting for the ${llmSummary.tests} planned tests` : ""}.`,
            `في أيام الأخبار، جاءت الشركات أكثر تذبذبًا في يوم التداول التالي بمقدار ${num(nextDay?.newsVsNoNews.difference, 2, true)} مركز مما قال نموذج السعر${llmNextDay?.difference != null ? `؛ وفي الأيام التي فيها حدث أخبار، ${num(llmNextDay.difference, 2, true)}` : ""}. تلميح ثابت، لكنه ليس دليلًا بعد${llmSummary ? `: لا يجتاز أي اختبار تصحيح تعدد الاختبارات الـ${llmSummary.tests} المخطط لها` : ""}.`,
          ),
          bi(
            `Adding news to the ranking: no evidence of improvement in this test period, for the news tone${adopted.length ? " (one short-horizon version passed development, then tied on the unseen test)" : ""} and for the news events${unseenAnalysis ? `, which scored ${num(unseenAnalysis.newsScore, 2)} against ${num(unseenAnalysis.priceScore, 2)} for prices alone on the unseen days` : ""}.`,
            `إضافة الأخبار إلى الترتيب: لا دليل على تحسّن في فترة الاختبار هذه، لنبرة الأخبار${adopted.length ? " (اجتازت نسخة قصيرة المدى فترة التطوير، ثم تعادلت في الاختبار النهائي)" : ""} ولأحداث الأخبار${unseenAnalysis ? `، التي سجّلت ${num(unseenAnalysis.newsScore, 2)} مقابل ${num(unseenAnalysis.priceScore, 2)} للأسعار وحدها في الأيام التي لم يرها النموذج` : ""}.`,
          ),
          bi(
            `${llmVsNews?.difference != null ? `No evidence that what the news reports adds anything beyond the fact that there is news (${num(llmVsNews.difference, 2, true)} places, event days vs other news days). ` : ""}So news is most useful beside the ranking: it explains what happened and what is pending.`,
            `${llmVsNews?.difference != null ? `لا دليل على أن ما تنقله الأخبار يضيف شيئًا يتجاوز مجرد وجود أخبار (${num(llmVsNews.difference, 2, true)} مركز، أيام الأحداث مقابل أيام الأخبار الأخرى). ` : ""}لذا تكون الأخبار أنفع بجانب الترتيب: تشرح ما حدث وما لم يكتمل بعد.`,
          ),
        ]}
        note={unseenNote()}
      />

      <ResearchPanel research={research} provenance={blocks.research} />

      <Panel
        id="llm-residual"
        title={bi("The same test with news events", "الاختبار نفسه مع أحداث الأخبار")}
        description={bi(
          <>Do days with certain business events line up with the price model&apos;s <Term define={GLOSSARY.residual}>mistakes</Term>? Measured in places in the ranking of 15, <Term define={GLOSSARY.sameRank}>at the same predicted rank</Term>.</>,
          <>هل تتوافق الأيام التي فيها أحداث أعمال معيّنة مع <Term define={GLOSSARY.residual}>أخطاء</Term> نموذج السعر؟ القياس بالمراكز في ترتيب الشركات الـ15، <Term define={GLOSSARY.sameRank}>عند المركز المتوقع نفسه</Term>.</>,
        )}
        provenance={blocks.events}
        footnote={!real
          ? bi("Illustrative: computed exactly as it will be on the real output, but the events here are generated, so any pattern is not a result. The news-tone version above is real.", "توضيحي: محسوب تمامًا كما سيُحسب على المخرجات الحقيقية، لكن الأحداث هنا مولَّدة، فأي نمط ليس نتيجة. نسخة نبرة الأخبار أعلاه حقيقية.")
          : llmSummary
            ? bi(
                `Real news events from the ${int(llmSummary.approvedArticles)} articles that passed the quality checks (${int(llmSummary.eventDays)} company-days with an event). ${llmSummary.tests} tests were fixed before the run and corrected together: the smallest corrected p-value is ${num(llmSummary.smallestHolmP, 2)}, so none passes. ${significant} of the ${llmResidual.length} shown fall under p = 0.05 before correction; read them as hints to check, not findings.`,
                `أحداث أخبار حقيقية من ${int(llmSummary.approvedArticles)} مقالة اجتازت فحوصات الجودة (${arN(llmSummary.eventDays, "يوم شركة", "أيام شركة", "يوما شركة")} فيها حدث). حُدّدت ${llmSummary.tests} اختبارًا قبل التشغيل وصُحّحت معًا: أصغر قيمة احتمالية مصحّحة هي ${num(llmSummary.smallestHolmP, 2)}، فلا يجتاز أيٌّ منها. ${significant} من ${llmResidual.length} معروضة تقع تحت p = 0.05 قبل التصحيح؛ اقرأها تلميحات للتحقق، لا نتائج.`,
              )
            : bi(
                `Real news events, approved articles only. ${llmResidual.length} tests side by side, so about ${num(llmResidual.length * 0.05, 1)} would fall under p = 0.05 by chance alone; ${significant} did. Read a single small p-value as a hint to check, not a finding.`,
                `أحداث أخبار حقيقية، من المقالات المقبولة فقط. ${llmResidual.length} اختبارًا جنبًا إلى جنب، لذا يُتوقع أن يقع نحو ${num(llmResidual.length * 0.05, 1)} منها تحت p = 0.05 بالصدفة وحدها؛ ووقع ${significant}. اقرأ القيمة الاحتمالية الصغيرة المنفردة تلميحًا للتحقق، لا نتيجة.`,
              )}
      >
        <LlmResidualTable rows={llmResidual} />
        {llmSummary && (
          <p className="mt-4 text-dense text-text-2">
            {bi("Can the event measures predict the price model’s mistakes on days they were not trained on? No: compared with knowing only the predicted rank, they explain", "هل تتوقع مقاييس الأحداث أخطاء نموذج السعر في أيام لم تتدرّب عليها؟ لا: مقارنةً بمعرفة المركز المتوقع وحده، تفسّر")}{" "}
            {llmSummary.beyondRank.map((b, i) => (
              <span key={b.sessions}>{i ? (i === llmSummary.beyondRank.length - 1 ? bi(" and ", " و") : bi(", ", "، ")) : ""}<span className="num font-medium text-foreground">{pct(b.r2, 1, true)}</span> ({b.sessions === 1 ? bi("next trading day", "يوم التداول التالي") : bi(`next ${b.sessions} trading days`, `أيام التداول الـ${b.sessions} التالية`)})</span>
            ))}{" "}
            {bi("of what remains. Below zero means worse than not using them.", "مما يتبقّى. تحت الصفر يعني أسوأ من عدم استخدامها.")}
          </p>
        )}
      </Panel>

      <Panel
        id="ablation"
        title={bi("Adding news inputs one at a time (steps 0 to 6)", "إضافة مدخلات الأخبار واحدًا تلو الآخر (الخطوات 0 إلى 6)")}
        description={bi(
          <>M0 ranks on prices only. M1 to M6 each add one more news-tone input. Scored with <Term define={GLOSSARY.ndcg}>NDCG@3</Term>: does the model put the truly most volatile 3 on top?</>,
          <>M0 يرتّب بالأسعار وحدها. وكل من M1 إلى M6 يضيف مدخلًا آخر لنبرة الأخبار. التقييم بـ<Term define={GLOSSARY.ndcg}>دقة ترتيب أول 3</Term>: هل يضع النموذج الشركات الثلاث الأكثر تذبذبًا فعلًا في القمة؟</>,
        )}
        provenance={ablationProv}
        footnote={bi(
          `Rule, fixed before testing: ${ablation.rule} The unseen test was looked at only once, after the choice. ${unseenNote()} A random order scores about ${ranker ? num(ranker.randomNdcgAt3, 2) : "0.35"}; ${ranker ? pct(ranker.newsCoverage, 0) : "—"} of company-days had any news.`,
          `القاعدة، المحددة قبل الاختبار: ${apiTextIn(ablation.rule, "ar")} لم يُنظر في الاختبار النهائي إلا مرة واحدة، بعد الاختيار. ${unseenNote()} الترتيب العشوائي يسجّل نحو ${ranker ? num(ranker.randomNdcgAt3, 2) : "0.35"}؛ و${ranker ? pct(ranker.newsCoverage, 0) : "—"} من أيام الشركات كان فيها أي خبر.`,
        )}
      >
        <div className="grid gap-6">
          {ranker && <AblationRun run={ranker} />}
          {ablation.runs.length > 1 && (
            <More label={bi(`Show the ${ablation.runs.length - 1} other experiments`, `اعرض التجارب الـ${ablation.runs.length - 1} الأخرى`)}>
              <div className="grid gap-8">
                {ablation.runs.filter((r) => r !== ranker).map((r) => <AblationRun key={r.key} run={r} />)}
              </div>
            </More>
          )}
        </div>
      </Panel>

      <Panel
        id="screening"
        title={bi("Risk and opportunity screen", "فرز المخاطر والفرص")}
        description={bi(
          `The latest ${int(screening.sessions)} trading days (${date(screening.from)} to ${date(screening.to)}): each company's volatility rank, with flags where the news stands out. The ranking itself is unchanged.`,
          `آخر ${tradingDays(screening.sessions)} (من ${date(screening.from)} إلى ${date(screening.to)}): ترتيب التذبذب لكل شركة، مع تنبيهات حيث تبرز الأخبار. الترتيب نفسه لا يتغير.`,
        )}
        provenance={screenProv}
        footnote={
          <span className="grid gap-1.5">
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="negative" /> {bi(`at least ${pct(screening.thresholds.negative_share, 0)} of ${int(screening.thresholds.negative_min_articles)}+ articles read negative (real)`, `${pct(screening.thresholds.negative_share, 0)} على الأقل من ${int(screening.thresholds.negative_min_articles)} مقالات أو أكثر بدت سلبية (حقيقي)`)}</span>
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="pending" /> {bi(`${int(screening.thresholds.pending)}+ proposed, announced or approved events`, `${int(screening.thresholds.pending)} أحداث أو أكثر مقترحة أو معلنة أو معتمدة`)}</span>
            <span className="flex flex-wrap items-center gap-2"><FlagChip kind="positive" /> {bi(`${int(screening.thresholds.positive_strong)}+ positive events with intensity ${num(screening.thresholds.strong, 1)} or more`, `${int(screening.thresholds.positive_strong)} أحداث إيجابية أو أكثر بشدة ${num(screening.thresholds.strong, 1)} أو أعلى`)}</span>
            <span>{real ? bi("Event flags come from news events in approved articles; the thresholds were set before the real output arrived. ", "تنبيهات الأحداث مصدرها أحداث الأخبار في المقالات المقبولة؛ وحُدّدت العتبات قبل وصول المخرجات الحقيقية. ") : bi("* From the illustrative news-event block; thresholds will be reviewed on the real output. ", "* من قسم الأحداث التوضيحي؛ وستُراجع العتبات على المخرجات الحقيقية. ")}{bi("A flag is a reason to read the news, not a trading signal.", "التنبيه سبب لقراءة الأخبار، وليس إشارة تداول.")}</span>
          </span>
        }
      >
        <ScreeningTable screening={screening} />
      </Panel>
    </div>
  );
}
