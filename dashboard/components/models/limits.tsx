import { CircleSlash, Compass } from "lucide-react";
import { getDataSummary, getModels, getPocDaily } from "@/lib/data";
import { date as fmtDate, int } from "@/lib/format";
import { bi } from "@/lib/bi";
import { MODELS, noEvidence } from "@/lib/models";

/**
 * "Limits and next steps": what this study can and cannot tell, with every number read from the API.
 * The next steps say what would make the result firmer; they are not claims of work done.
 */
export async function Limits() {
  const [catalogue, daily, summary] = await Promise.all([getModels(), getPocDaily(), getDataSummary()]);
  if (!catalogue.ok || !daily.ok) return null;
  const c = catalogue.data;
  const price = c.models.find((m) => m.key === "price");
  const unseen = price?.periods.find((p) => p.key === "final_test");
  const dev = price?.periods.find((p) => p.key === "development");
  const companies = daily.data.companies.length;
  const sessions = daily.data.dates.length;
  const newsDays = daily.data.companies.map((co) => co.articles.filter((a) => a > 0).length);
  const fewest = Math.min(...newsDays);
  const most = Math.max(...newsDays);
  const windows = unseen ? Math.floor(unseen.dates / c.horizonSessions) : null;
  const s = summary.ok ? summary.data : null;

  const limits = [
    bi(`One market and one year: ${companies} EGX companies, ${fmtDate(c.studyStart)} to ${fmtDate(c.studyEnd)}.`,
      `سوق واحدة وسنة واحدة: ${companies} شركة في البورصة المصرية، من ${fmtDate(c.studyStart)} إلى ${fmtDate(c.studyEnd)}.`),
    unseen && windows != null
      ? bi(`A short unseen test: ${unseen.dates} days (${fmtDate(unseen.first)} to ${fmtDate(unseen.last)}), only about ${windows} independent ${c.horizonSessions}-session windows, so every interval is approximate.`,
        `اختبار نهائي قصير: ${unseen.dates} يوم (من ${fmtDate(unseen.first)} إلى ${fmtDate(unseen.last)})، أي نحو ${windows} من النوافذ المستقلة فقط، كل منها ${c.horizonSessions} يوم تداول، لذا كل نطاق تقريبي.`)
      : null,
    dev ? bi(`The development period (${dev.dates} days) was used to build the models, so its scores flatter them; only the unseen days count as a test.`,
      `استُخدمت فترة التطوير (${dev.dates} يوم) لبناء النماذج، لذا تُجمّل درجاتها أداءها؛ وأيام الاختبار النهائي وحدها تُعدّ اختبارًا.`) : null,
    bi(`${MODELS.sentiment.name}, ${MODELS.analysis.name} and ${MODELS.newsOnly.name} are early research, tested on the ${c.sharedDates.length} days all four models share: ${noEvidence()}.`,
      `${MODELS.sentiment.name} و${MODELS.analysis.name} و${MODELS.newsOnly.name} بحث مبكر، اختُبرت على الأيام الـ${c.sharedDates.length} المشتركة بين النماذج الأربعة: ${noEvidence()}.`),
    bi(`News coverage is uneven: between ${fewest} and ${most} of the ${sessions} ranked sessions have at least one article, depending on the company.`,
      `تغطية الأخبار غير متساوية: بين ${fewest} و${most} من أيام التداول المرتّبة الـ${sessions} فيها مقال واحد على الأقل، حسب الشركة.`),
    bi(`It ranks volatility, not returns: a high place means larger expected moves in either direction. It is a historical study, not trading advice.`,
      `يرتّب التذبذب لا العوائد: المرتبة العالية تعني تحركات متوقعة أكبر صعودًا أو هبوطًا. إنها دراسة تاريخية، وليست نصيحة تداول.`),
  ].filter((x): x is string => x != null);

  const next = [
    s ? bi(`Test on later, unseen data: the database already holds prices for ${int(s.securities)} companies up to ${fmtDate(s.prices.last)} and news up to ${fmtDate(s.news.last)}, far beyond this study.`,
      `الاختبار على بيانات لاحقة لم تُرَ: قاعدة البيانات تضم بالفعل أسعار ${int(s.securities)} شركة حتى ${fmtDate(s.prices.last)} وأخبارًا حتى ${fmtDate(s.news.last)}، أبعد بكثير من هذه الدراسة.`)
      : bi("Test on a later and longer unseen period, with more companies.", "الاختبار على فترة لاحقة وأطول لم تُرَ، مع شركات أكثر."),
    bi(`Fix the models and settings before looking at the new period, and report every model against the simple rule and a random order, as here.`,
      `تثبيت النماذج والإعدادات قبل النظر في الفترة الجديدة، وعرض كل نموذج مقابل القاعدة البسيطة والترتيب العشوائي، كما هنا.`),
    bi(`Only then judge whether news adds anything beyond prices. The verdict so far: ${noEvidence()}.`,
      `بعدها فقط يُحكم إن كانت الأخبار تضيف شيئًا بعد الأسعار. الحكم حتى الآن: ${noEvidence()}.`),
  ];

  return (
    <section id="limits" aria-labelledby="limits-title" data-tour="limits" className="scroll-mt-20 rounded-xl border border-border bg-surface-1 p-5 main-md:p-6">
      <h2 id="limits-title" className="text-title-lg font-semibold text-foreground">{bi("Limits and next steps", "الحدود والخطوات التالية")}</h2>
      <p className="mt-1 max-w-[70ch] text-body text-text-2">{bi("Enough to demonstrate the method end to end, not enough to prove a result. Read every number on these pages with these limits in mind.", "يكفي لعرض الطريقة من البداية إلى النهاية، ولا يكفي لإثبات نتيجة. اقرأ كل رقم في هذه الصفحات مع وضع هذه الحدود في الحسبان.")}</p>
      <div className="mt-5 grid gap-6 main-lg:grid-cols-[3fr_2fr]">
        <div>
          <h3 className="inline-flex items-center gap-2 text-body font-semibold text-foreground"><CircleSlash className="size-4 text-muted-foreground" aria-hidden />{bi("What this study cannot tell you", "ما لا تستطيع هذه الدراسة إخبارك به")}</h3>
          <ul className="mt-2 grid gap-2 text-dense text-text-2">
            {limits.map((l) => <li key={l} className="flex gap-2"><span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-muted-foreground" />{l}</li>)}
          </ul>
        </div>
        <div className="rounded-lg bg-surface-2 p-4">
          <h3 className="inline-flex items-center gap-2 text-body font-semibold text-foreground"><Compass className="size-4 text-accent-ink" aria-hidden />{bi("What would make it firmer", "ما الذي يجعلها أمتن")}</h3>
          <ol className="mt-2 grid list-decimal gap-2 ps-5 text-dense text-text-2 marker:text-muted-foreground">
            {next.map((n) => <li key={n}>{n}</li>)}
          </ol>
        </div>
      </div>
    </section>
  );
}
