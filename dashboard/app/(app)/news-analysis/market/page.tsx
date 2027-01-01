import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { NewsVolatilityCharts } from "@/components/news-analysis/charts";
import { CorrelationRows, JumpList, JumpRates, ReactionKey, ReactionTable, measureText } from "@/components/news-analysis/market";
import { NewsUnavailable, PolarityTag } from "@/components/news-analysis/parts";
import { GLOSSARY, InShort, More, PhaseTabs, Term } from "@/components/news-analysis/ux";
import { getNewsMarket } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { date, int, num, pct } from "@/lib/format";
import { llmIsReal } from "@/lib/llm";
import { arN, bi } from "@/lib/bi";
import { ltrNumbers, tradingDays } from "@/i18n/data-ar";
import { eventType } from "@/components/news-analysis/parts";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("market.title") };
}

const TONE: Record<string, React.ReactNode> = {
  negative: <span className="inline-flex items-center gap-1"><PolarityTag polarity="negative" className="text-dense" /> <NewsWord /></span>,
  positive: <span className="inline-flex items-center gap-1"><PolarityTag polarity="positive" className="text-dense" /> <NewsWord /></span>,
  mixed_neutral: <MixedWord />,
};
function NewsWord() {
  return <>{bi("news", "أخبار")}</>;
}
function MixedWord() {
  return <>{bi("Neutral or mixed news", "أخبار محايدة أو مختلطة")}</>;
}

export default async function NewsMarketPage() {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("market.title")}
        description={tp("market.description")}
      />
      <PhaseTabs active={2} />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <MarketBody />
      </Suspense>
    </>
  );
}

async function MarketBody() {
  const result = await getNewsMarket();
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const m = result.data;
  const { blocks } = m;
  const real = llmIsReal(blocks.events);
  const mixed: Provenance = real
    ? { kind: "real", note: bi("Prices and Laya tone are real. Rows marked * come from JAIS events on approved articles.", "الأسعار ونبرة الأخبار حقيقية. الصفوف المعلّمة بـ* مصدرها أحداث الأخبار في المقالات المقبولة."), sources: [...blocks.pulse.sources, ...blocks.events.sources] }
    : { kind: "mixed", note: bi("Prices and Laya tone are real. Rows and columns marked * come from the illustrative LLM event block.", "الأسعار ونبرة الأخبار حقيقية. الصفوف والأعمدة المعلّمة بـ* مصدرها قسم الأحداث التوضيحي."), sources: [...blocks.pulse.sources, ...blocks.events.sources] };
  const star = real ? bi("* From news events in approved articles.", "* من أحداث الأخبار في المقالات المقبولة.") : bi("* Illustrative news-event rows.", "* صفوف أحداث أخبار توضيحية.");
  const neg = m.reactionTone.find((r) => r.group === "negative");
  const anyNews = m.jumpRates.find((r) => r.condition === "Any news");

  const main = m.measures.filter((x) => ["abnormal_range_0", "abnormal_range_1", "abnormal_volume_0"].includes(x.key));

  return (
    <div className="grid gap-6">
      <ChartPanel
        id="weekly"
        title={bi("The year at a glance", "السنة في لمحة")}
        description={bi("Articles per week and how much prices moved, for all 15 companies.", "المقالات في كل أسبوع ومقدار تحرك الأسعار، للشركات الـ15 كلها.")}
        provenance={blocks.pulse}
        table={<DataTable caption={bi("Weekly articles and volatility", "المقالات والتذبذب أسبوعيًا")} head={bi(["Week", "Articles", "Typical daily move", "Negative share"], ["الأسبوع", "المقالات", "التحرك اليومي المعتاد", "نسبة السلبي"])} rows={m.weeks.map((w) => [date(w.week), int(w.articles), bi(`±${num(w.volatility * 100, 2)}%`, ltrNumbers(`±${num(w.volatility * 100, 2)}%`)), w.negativeShare == null ? "—" : pct(w.negativeShare, 0)])} />}
        footnote={bi("Typical daily move: the standard deviation of daily returns that week, averaged over the companies. Two charts on one time line, so each keeps its own scale.", "التحرك اليومي المعتاد: الانحراف المعياري للعوائد اليومية في ذلك الأسبوع، بمتوسط الشركات. رسمان على خط زمني واحد، ليحتفظ كل منهما بمقياسه.")}
      >
        <NewsVolatilityCharts weeks={m.weeks} />
      </ChartPanel>

      <InShort
        items={[
          bi(
            `News days are busier: with negative news, trading ran ${measureText("abnormal_volume_0", neg?.measures.abnormal_volume_0?.difference ?? null)} above normal and prices swung ${measureText("abnormal_range_0", neg?.measures.abnormal_range_0?.difference ?? null)} more.`,
            `أيام الأخبار أنشط: مع الأخبار السلبية جرى التداول أعلى من المعتاد بـ${measureText("abnormal_volume_0", neg?.measures.abnormal_volume_0?.difference ?? null)}، وتأرجحت الأسعار أكثر بـ${measureText("abnormal_range_0", neg?.measures.abnormal_range_0?.difference ?? null)}.`,
          ),
          bi("The effect fades within days, and news does not tell which way the price goes.", "يتلاشى الأثر خلال أيام، ولا تخبر الأخبار في أي اتجاه سيتحرك السعر."),
          anyNews
            ? bi(`News did not warn of rank jumps: it came before ${pct(anyNews.jumpRate, 0)} of jumps, but also on ${pct(anyNews.baseRate, 0)} of ordinary days.`, `لم تُنذر الأخبار بقفزات الترتيب: سبقت ${pct(anyNews.jumpRate, 0)} من القفزات، لكنها ظهرت أيضًا في ${pct(anyNews.baseRate, 0)} من الأيام العادية.`)
            : bi("News did not warn of rank jumps.", "لم تُنذر الأخبار بقفزات الترتيب."),
        ]}
        note={bi("Associations, not proof that the news caused the move.", "ارتباطات، وليست دليلًا على أن الأخبار سبّبت الحركة.")}
      />

      <Panel
        id="reaction-tone"
        title={bi("How the market moves on news days", "كيف يتحرك السوق في أيام الأخبار")}
        description={bi(
          <>Against the same companies on days without news. <Term define={GLOSSARY.abnormal}>Above normal</Term> means beyond the company&apos;s own usual level.</>,
          <>مقارنةً بالشركات نفسها في أيام بلا أخبار. <Term define={GLOSSARY.abnormal}>فوق المعتاد</Term> يعني أعلى من المستوى المعتاد للشركة نفسها.</>,
        )}
        provenance={blocks.pulse}
        footnote={bi("Price range: high minus low, against the company's 60-session average. Traded value against its 20-session average. 95% intervals resample whole weeks.", "نطاق السعر: الأعلى ناقص الأدنى، مقارنةً بمتوسط الشركة لآخر 60 يوم تداول. قيمة التداول مقارنةً بمتوسطها لآخر 20 يوم تداول. النطاقات المرجّحة (95%) تعيد معاينة أسابيع كاملة.")}
      >
        <ReactionTable rows={m.reactionTone} measures={main} caption={bi("Market reaction by news tone", "تفاعل السوق حسب نبرة الأخبار")} groupLabel={(g) => TONE[g] ?? g} />
        <ReactionKey />
        <More label={bi("Show more measures and event types", "اعرض مقاييس وأنواع أحداث أخرى")} className="mt-4">
          <div className="grid gap-6 [&>*]:min-w-0">
            <div>
              <h3 className="mb-2 text-dense font-semibold text-foreground">{bi("All measures, by tone", "كل المقاييس، حسب النبرة")}</h3>
              <ReactionTable rows={m.reactionTone} measures={m.measures} caption={bi("Market reaction by news tone, all measures", "تفاعل السوق حسب نبرة الأخبار، كل المقاييس")} groupLabel={(g) => TONE[g] ?? g} />
            </div>
            <div>
              <h3 className="text-dense font-semibold text-foreground">{bi("By type of event", "حسب نوع الحدث")} {real ? <span className="font-normal text-muted-foreground">{bi("(approved articles)", "(المقالات المقبولة)")}</span> : <span className="font-normal text-warn">{bi("(illustrative)", "(توضيحي)")}</span>}</h3>
              <p className="mb-2 text-caption text-muted-foreground">{real ? bi("Events the AI found in approved articles. Some types are rare, so their ranges are wide.", "أحداث وجدها الذكاء الاصطناعي في المقالات المقبولة. بعض الأنواع نادرة، لذا نطاقاتها واسعة.") : bi("Events are generated from real headlines in the AI's format until the real output is loaded.", "الأحداث مولَّدة من عناوين حقيقية بصيغة الذكاء الاصطناعي إلى أن تُحمَّل المخرجات الحقيقية.")}</p>
              <ReactionTable rows={m.reactionEvents} measures={main} caption={bi("Market reaction by news event type", "تفاعل السوق حسب نوع حدث الأخبار")} groupLabel={(g) => eventType(g)} />
            </div>
          </div>
        </More>
      </Panel>

      <div className="grid gap-6 main-xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Panel
          id="jump-rates"
          title={bi("Was there news before the jumps?", "هل سبقت الأخبارُ القفزات؟")}
          description={bi(
            `A jump: a company moved ${m.jumpRule.places}+ places higher in the volatility ranking within ${m.jumpRule.sessions} trading days. If news warned of jumps, the top bar would be clearly longer.`,
            `القفزة: صعود شركة ${m.jumpRule.places} مراكز أو أكثر في ترتيب التذبذب خلال ${tradingDays(m.jumpRule.sessions)}. لو أنذرت الأخبار بالقفزات، لكان الشريط العلوي أطول بوضوح.`,
          )}
          provenance={mixed}
          footnote={bi(`Only ${m.jumps.length} jumps, so the ranges are wide. ${star}`, `${arN(m.jumps.length, "قفزة", "قفزات", "قفزتان")} فقط، لذا النطاقات واسعة. ${star}`)}
        >
          <JumpRates rates={m.jumpRates.map((r) => ({ ...r, condition: r.condition.startsWith("Any news event") || r.condition.startsWith("News-event") ? `${r.condition}*` : r.condition }))} />
        </Panel>
        <Panel id="jumps" title={bi("Rank jumps and the headlines before them", "قفزات الترتيب والعناوين التي سبقتها")} description={bi("What a reader would have seen just before each jump.", "ما كان القارئ سيراه قبيل كل قفزة.")} provenance={mixed} footnote={real ? bi("Headlines, tone and event counts are real; events count approved articles only.", "العناوين والنبرة وأعداد الأحداث حقيقية؛ والأحداث تُعدّ من المقالات المقبولة فقط.") : bi("Headlines and tone are real. Event counts marked * are illustrative.", "العناوين والنبرة حقيقية. أعداد الأحداث المعلّمة بـ* توضيحية.")}>
          <JumpList jumps={m.jumps.slice(0, 4)} />
          {m.jumps.length > 4 && <More label={bi(`Show ${m.jumps.length - 4} more jumps`, `اعرض ${arN(m.jumps.length - 4, "قفزة", "قفزات", "قفزتين")} أخرى`)} className="mt-3"><JumpList jumps={m.jumps.slice(4)} /></More>}
        </Panel>
      </div>

      <Panel
        id="correlations"
        title={bi("Busier news weeks, more volatile weeks?", "أسابيع أخبار أكثر، أسابيع أكثر تذبذبًا؟")}
        description={bi(
          <>Within each company. <Term define={GLOSSARY.correlation}>Correlation</Term> runs from −1 to +1; 0 means no link.</>,
          <>داخل كل شركة. <Term define={GLOSSARY.correlation}>الارتباط</Term> من −1 إلى +1؛ و0 يعني لا علاقة.</>,
        )}
        provenance={mixed}
        footnote={bi(`Each company's own average is removed first. 95% intervals resample whole weeks. ${star}`, `يُطرح متوسط كل شركة أولًا. النطاقات المرجّحة (95%) تعيد معاينة أسابيع كاملة. ${star}`)}
      >
        <CorrelationRows rows={m.correlations} />
      </Panel>
    </div>
  );
}
