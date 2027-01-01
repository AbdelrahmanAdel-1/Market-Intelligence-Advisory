import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { TechnicalDetails } from "@/components/data/technical";
import Link from "next/link";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { PanelSkeleton } from "@/components/data/states";
import { InShort, More, Term } from "@/components/news-analysis/ux";
import { NewsUnavailable } from "@/components/news-analysis/parts";
import { Pagination } from "@/components/news/news-feed";
import { flagLookup } from "@/components/news/poc-feed";
import { CompanyQuality, ConfidenceBars, DecisionStrip, ExampleList, GuardrailList, HeldFilters, HeldList, MonthlyQuality } from "@/components/nlp-quality/guardrail-parts";
import { getGuardrails } from "@/lib/data";
import type { Provenance } from "@/lib/data/schemas";
import { int, num, pct } from "@/lib/format";
import { arN, bi } from "@/lib/bi";
import { GUARDRAIL_AR } from "@/i18n/data-ar";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("quality.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;
const HELD_PAGE = 20;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

const HEADER: Provenance = {
  kind: "real",
  note: "The saved quality-check run on the news tone and news events of the 1,803 articles in this prototype. It is imported as it is, not re-run.",
  sources: ["Evaluation Layer v1.9", "JAIS event output", "Laya output", "PostgreSQL"],
};

export default async function NlpQualityPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("quality.title")}
        description={tp("quality.description")}
        provenance={HEADER}
      />
      <Suspense fallback={<PanelSkeleton height={520} />}>
        <Quality searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Quality({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const [result, params] = await Promise.all([getGuardrails(), searchParams]);
  if (!result.ok) return <NewsUnavailable problem={result.problem} />;
  const { data: q, provenance } = result;
  const total = q.units.total;
  const all = q.guardrails.flatMap((g) => g.findings.map((f) => ({ ...f, guardrail: g.id })));
  const holds = all.filter((f) => f.holds).sort((a, b) => b.count - a.count);
  const notes = all.filter((f) => !f.holds).sort((a, b) => b.count - a.count);
  const pass = q.decisions.PASS ?? 0;
  const review = q.decisions.REVIEW ?? 0;
  const reject = q.decisions.REJECT ?? 0;
  const off = q.guardrails.filter((g) => g.role === "disabled");
  const disagree = total - q.laya.methodsAgree;
  const info = flagLookup(q.guardrails);
  const list = (items: typeof all) =>
    items.map((n, i) => (
      <span key={n.code}>
        {i > 0 && (i === items.length - 1 ? bi(" and ", " و") : bi(", ", "، "))}
        {int(n.count)} × “{info[n.code]?.label ?? n.label}” ({n.guardrail})
      </span>
    ));

  // Held list: filtered and paged on the server, so 887 articles never reach the browser at once.
  const group = ["noEvent", "problem"].includes(one(params.group)) ? one(params.group) : "";
  const reason = holds.some((h) => h.code === one(params.reason)) ? one(params.reason) : "";
  const filtered = q.held.filter((h) => (!group || h.reviewGroup === group) && (!reason || h.codes.includes(reason)));
  const pages = Math.max(1, Math.ceil(filtered.length / HELD_PAGE));
  const page = Math.min(pages, Math.max(1, Number.parseInt(one(params.page), 10) || 1));
  const shown = filtered.slice((page - 1) * HELD_PAGE, page * HELD_PAGE);
  const match = q.run.llmFile;

  return (
    <div className="grid gap-6">
      <p className="-mt-2 text-caption text-muted-foreground">
        {bi("Run ", "التشغيل ")}<span className="num font-medium text-text-2">{q.run.runId}</span> · <span dir="ltr">{q.run.configVersion}</span>
        {q.run.eventModel ? <> · {bi("events from ", "الأحداث من ")}<span dir="ltr">{q.run.eventModel}</span></> : null}
      </p>

      <InShort
        items={[
          <>
            <strong>{bi(`${int(pass)} of ${int(total)} articles passed`, `اجتاز ${int(pass)} من ${int(total)} مقالة`)}</strong>{" "}
            {bi(
              `and are approved for the next NLP stage (${int(q.level2)} event-company records). ${int(review)} are held for review${reject ? `, ${int(reject)} rejected` : ", none rejected"}.`,
              `واعتُمدت للمرحلة التالية من تحليل النصوص (${arN(q.level2, "سجل", "سجلات")} حدث وشركة). ${arN(review, "مقالة معلَّقة", "مقالات معلَّقة")} للمراجعة${reject ? `، و${arN(reject, "مقالة مرفوضة", "مقالات مرفوضة")}` : "، ولا مقالات مرفوضة"}.`,
            )}
          </>,
          <>
            {bi(
              `Of the ${int(review)} held: ${int(q.reviewGroups.noEvent)} have no event and the run cannot confirm the AI finished them; ${int(q.reviewGroups.problem)} have a problem a check found.`,
              `من بين ${int(review)} مقالة معلَّقة: ${int(q.reviewGroups.noEvent)} بلا حدث ولا يستطيع التشغيل تأكيد أن الذكاء الاصطناعي أنهاها؛ و${int(q.reviewGroups.problem)} فيها مشكلة وجدها أحد الفحوص.`,
            )}{" "}
            <a href="#held" className="font-medium text-link hover:underline">
              {bi("See them", "اعرضها")}
            </a>
          </>,
          ...(holds.length ? [<>{bi("Most common reasons: ", "أكثر الأسباب شيوعًا: ")}{list(holds.slice(0, 4))}.</>] : []),
          <>
            {notes.length ? <>{bi("Notes never block an article; the most common: ", "الملاحظات لا توقف أي مقال أبدًا؛ وأكثرها شيوعًا: ")}{list(notes.slice(0, 3))}.</> : bi("No check raised a note.", "لم يسجّل أي فحص ملاحظة.")}
            {off.length
              ? bi(
                  ` ${off.map((g) => g.id).join(", ")} (${off.map((g) => g.name.toLowerCase()).join(", ")}) is switched off in this prototype.`,
                  ` ${off.map((g) => g.id).join("، ")} (${off.map((g) => GUARDRAIL_AR[g.id]?.name ?? g.name).join("، ")}) مُعطَّل في هذا النموذج الأولي.`,
                )
              : ""}
          </>,
        ]}
        note={
          <>
            {bi("The checks make sure the output is complete, well-formed, consistent and on time. They do not say whether the tone or the event the AI found is ", "تتأكد الفحوص من أن المخرجات كاملة وسليمة الصيغة ومتسقة وفي وقتها. لكنها لا تقول هل النبرة أو الحدث الذي وجده الذكاء الاصطناعي ")}
            <em>{bi("right", "صحيح")}</em>
            {bi(": that needs a set of articles labelled by people.", ": فذلك يحتاج إلى مجموعة مقالات صنّفها أشخاص.")}
          </>
        }
      />

      <DecisionStrip decisions={q.decisions} level2={q.level2} level2Articles={q.level2Articles} reviewGroups={q.reviewGroups} total={total} />

      <Panel
        id="held"
        title={bi(`Held for review (${int(q.held.length)})`, `معلَّق للمراجعة (${int(q.held.length)})`)}
        description={
          <>
            {bi(
              `Each article shows why it was held and which step fixes it. In the layer’s correction loop the step that produced the problem redoes its part, then the article is checked again${q.maxCorrectionAttempts ? `; after ${int(q.maxCorrectionAttempts)} failed attempts it becomes Reject` : ""}. Until then it is not used.`,
              `يوضح كل مقال سبب تعليقه والخطوة التي تصلحه. في حلقة التصحيح تعيد الخطوة التي سببت المشكلة عملها، ثم يُفحص المقال مرة أخرى${q.maxCorrectionAttempts ? `؛ وبعد ${int(q.maxCorrectionAttempts)} محاولات فاشلة يصبح مرفوضًا` : ""}. وحتى ذلك الحين لا يُستخدم.`,
            )}
          </>
        }
        provenance={provenance}
        footnote={
          <Link href="/news?decision=REVIEW" className="font-medium text-link hover:underline">
            {bi("Read the held articles in the news feed", "اقرأ المقالات المعلَّقة في صفحة الأخبار")}
          </Link>
        }
      >
        {q.held.length ? (
          <>
            <HeldFilters
              group={group}
              reason={reason}
              groups={[
                { value: "", label: bi("All", "الكل"), count: q.held.length },
                { value: "noEvent", label: bi("No event, unconfirmed", "لا حدث، غير مؤكَّد"), count: q.reviewGroups.noEvent },
                { value: "problem", label: bi("Problem found", "وُجدت مشكلة"), count: q.reviewGroups.problem },
              ]}
              reasons={holds.map((h) => ({ value: h.code, label: info[h.code]?.label ?? h.label, guardrail: h.guardrail, count: h.count }))}
              href={(patch) => `/nlp-quality${toQuery({ group, reason, ...patch })}#held`}
            />
            <p className="mt-3 text-caption text-muted-foreground" role="status">
              {bi(
                `${filtered.length === q.held.length ? `${int(filtered.length)} articles` : `${int(filtered.length)} of ${int(q.held.length)} articles`}, newest first${pages > 1 ? ` · page ${page} of ${pages}` : ""}`,
                `${filtered.length === q.held.length ? arN(filtered.length, "مقالة", "مقالات") : `${int(filtered.length)} من ${int(q.held.length)} مقالة`}، الأحدث أولًا${pages > 1 ? ` · صفحة ${page} من ${pages}` : ""}`,
              )}
            </p>
            <HeldList held={shown} info={info} />
            {pages > 1 && (
              <div className="mt-3">
                <Pagination page={page} pages={pages} href={(p) => `/nlp-quality${toQuery({ group, reason, page: String(p) })}#held`} />
              </div>
            )}
          </>
        ) : (
          <p className="text-dense text-muted-foreground">{bi("No article was held.", "لم يُعلَّق أي مقال.")}</p>
        )}
      </Panel>

      <Panel
        id="guardrails"
        title={bi("The eight checks", "الفحوص الثمانية")}
        description={bi("One row per check: what it looks at, whether a failure can stop an article, and what it found in this run. Counted in articles.", "صف لكل فحص: ما الذي يفحصه، وهل يمكن أن يوقف فشلُه المقال، وما الذي وجده في هذا التشغيل. العدّ بالمقالات.")}
        provenance={provenance}
      >
        <GuardrailList guardrails={q.guardrails} total={total} />
      </Panel>

      <div className="grid gap-6 main-xl:grid-cols-2">
        <Panel
          id="laya"
          title={bi("How sure is the tone reading?", "ما مدى ثقة قراءة النبرة؟")}
          description={
            <>
              {bi("The tone reading gives each article three probabilities. The highest one is its label. A low top probability, or a small", "تعطي قراءة النبرة كل مقال ثلاثة احتمالات، وأعلاها هو تصنيفه. الاحتمال الأعلى المنخفض، أو")}{" "}
              <Term define={bi("The gap between the most likely and the second most likely label. Below 10 points, the label could easily have gone the other way.", "الفرق بين التصنيف الأرجح والتصنيف الذي يليه. تحت 10 نقاط، كان يمكن أن يذهب التصنيف بسهولة إلى الاتجاه الآخر.")}>{bi("margin", "الفارق")}</Term>{" "}
              {bi("over the runner-up, means a close call.", "الصغير عن التالي، يعني أن الحكم متقارب.")}
            </>
          }
          provenance={provenance}
        >
          <dl className="mb-4 grid grid-cols-3 gap-3">
            {[
              { k: bi("Typical top probability", "الاحتمال الأعلى المعتاد"), v: q.laya.medianTop == null ? "—" : pct(q.laya.medianTop, 0), d: bi("median", "الوسيط") },
              { k: bi("Close calls", "أحكام متقاربة"), v: int(q.laya.closeCalls), d: bi(`margin under 10 points · ${pct(q.laya.closeCalls / total, 0)}`, `فارق أقل من 10 نقاط · ${pct(q.laya.closeCalls / total, 0)}`) },
              { k: bi("Methods agree", "الطرق متفقة"), v: pct(q.laya.methodsAgree / total, 0), d: bi(`${int(q.laya.methodsAgree)} of ${int(total)}`, `${int(q.laya.methodsAgree)} من ${int(total)}`) },
            ].map((s) => (
              <div key={s.k} className="rounded-lg border border-border p-3">
                <dt className="text-caption text-muted-foreground">{s.k}</dt>
                <dd className="num mt-0.5 text-[20px] leading-7 font-semibold text-foreground">{s.v}</dd>
                <dd className="text-[11px] text-subtle">{s.d}</dd>
              </div>
            ))}
          </dl>
          <ConfidenceBars bins={q.laya.confidence} />
          <p className="mt-3 text-caption text-muted-foreground">
            {bi(
              `Labels: ${int(q.laya.labels.positive ?? 0)} positive, ${int(q.laya.labels.neutral ?? 0)} neutral, ${int(q.laya.labels.negative ?? 0)} negative. These are the AI’s own probabilities, not calibrated accuracy (median margin ${q.laya.medianMargin == null ? "—" : num(q.laya.medianMargin, 2)}).`,
              `التصنيفات: ${int(q.laya.labels.positive ?? 0)} إيجابي، ${int(q.laya.labels.neutral ?? 0)} محايد، ${int(q.laya.labels.negative ?? 0)} سلبي. هذه احتمالات الذكاء الاصطناعي نفسه، وليست دقة معايَرة (وسيط الفارق ${q.laya.medianMargin == null ? "—" : num(q.laya.medianMargin, 2)}).`,
            )}
          </p>
        </Panel>

        <Panel
          id="disagree"
          title={bi("When the tone methods disagree", "عندما تختلف طرق قراءة النبرة")}
          description={bi(
            `Long articles are scored in chunks. The tone reading combines them three ways and uses the length-weighted one. In ${int(disagree)} articles (${pct(disagree / total, 0)}) the three did not agree. G4 notes this; on its own it does not hold the article.`,
            `المقالات الطويلة تُقيَّم على أجزاء. تجمع قراءة النبرة الأجزاء بثلاث طرق وتستخدم الطريقة الموزونة بالطول. في ${int(disagree)} مقالة (${pct(disagree / total, 0)}) لم تتفق الطرق الثلاث. يسجّل G4 ذلك كملاحظة، ولا يعلّق المقال بسببه وحده.`,
          )}
          provenance={provenance}
        >
          <ExampleList examples={q.examples.methods.slice(0, 5)} />
        </Panel>
      </div>

      <Panel id="companies" title={bi("By company", "حسب الشركة")} description={bi("The 15 companies in this prototype. Click a ticker to read its articles.", "الشركات الخمس عشرة في هذا النموذج الأولي. اضغط على رمز السهم لقراءة مقالاته.")} provenance={provenance}>
        <CompanyQuality companies={q.companies} />
      </Panel>

      <More label={bi("Show more: pass and review by month, timing notes and run details", "اعرض المزيد: المقبول وما يحتاج مراجعة حسب الشهر، وملاحظات التوقيت، وتفاصيل التشغيل")}>
        <div className="grid gap-6 main-xl:grid-cols-2">
          <Panel id="monthly" title={bi("By month", "حسب الشهر")} description={bi("Articles per month by the trading day they count for, split into Pass and Review.", "المقالات في كل شهر حسب يوم التداول الذي تُحتسب له، مقسمة إلى مقبول ويحتاج مراجعة.")} provenance={provenance}>
            <MonthlyQuality monthly={q.monthly} />
          </Panel>
          <Panel
            id="timing"
            title={bi("Timing notes (G7)", "ملاحظات التوقيت (G7)")}
            description={bi(
              `Each article counts for the first trading day it can affect: before ${q.run.sessionCutoff} Cairo time on a trading day, that day; otherwise the next one. An article published after that day’s own close is held (red); the others were mapped with a note.`,
              `يُحتسب كل مقال لأول يوم تداول يمكن أن يؤثر فيه: قبل ${q.run.sessionCutoff} بتوقيت القاهرة في يوم تداول، فذلك اليوم؛ وإلا فاليوم التالي. المقال المنشور بعد إغلاق ذلك اليوم يُعلَّق (بالأحمر)؛ والباقي رُبط مع ملاحظة.`,
            )}
            provenance={provenance}
          >
            {q.examples.timing.length ? <ExampleList examples={q.examples.timing.slice(0, 6)} timing info={info} /> : <p className="text-dense text-muted-foreground">{bi("No timing notes.", "لا ملاحظات توقيت.")}</p>}
          </Panel>
          <Panel id="run" title={bi("Run details", "تفاصيل التشغيل")} description={bi("What the run used, for anyone checking it. The technical names are kept here so the run can be traced.", "ما استخدمه التشغيل، لمن يريد التحقق منه. الأسماء التقنية باقية هنا ليمكن تتبع التشغيل.")} provenance={provenance} className="main-xl:col-span-2">
            <TechnicalDetails label={bi("Show the run details", "اعرض تفاصيل التشغيل")}>
            <dl className="grid gap-x-8 gap-y-2 text-dense main-sm:grid-cols-2">
              {[
                [bi("Run id", "رقم التشغيل"), q.run.runId],
                [bi("Config", "الإعدادات"), q.run.configVersion],
                [bi("Output schema", "صيغة المخرجات"), `Unified guardrail output v${q.run.unifiedOutput} · contract ${q.run.schemaVersion}`],
                [
                  bi("Counted in", "وحدة العدّ"),
                  bi(
                    `${int(q.units.articles)} articles (checked as ${int(q.units.reports ?? q.units.articles)} units: ${int(q.units.eventUnits)} event-company units plus whole articles)`,
                    `${int(q.units.articles)} مقالة (فُحصت كـ ${int(q.units.reports ?? q.units.articles)} وحدة: ${int(q.units.eventUnits)} وحدة حدث وشركة إضافة إلى المقالات كاملة)`,
                  ),
                ],
                [bi("Event model", "نموذج الأحداث"), q.run.eventModel ?? "—"],
                [
                  bi("Loaded JAIS file", "ملف JAIS المحمَّل"),
                  match
                    ? bi(
                        `${int(match.approvedSame)} of ${int(match.approved)} approved articles have the same events as this run; ${int(match.articles - match.same)} held articles differ`,
                        `${int(match.approvedSame)} من ${int(match.approved)} مقالة مقبولة لها الأحداث نفسها في هذا التشغيل؛ و${int(match.articles - match.same)} مقالة معلَّقة مختلفة`,
                      )
                    : "—",
                ],
                [bi("Company names", "أسماء الشركات"), bi(`${int(q.run.aliases.usable_aliases)} names and tickers for ${q.run.aliases.companies} companies`, `${int(q.run.aliases.usable_aliases)} اسمًا ورمزًا لـ ${q.run.aliases.companies} شركة`)],
                [bi("Trading days", "أيام التداول"), q.run.calendar],
                [bi("Cut-off time", "موعد الفصل"), `${q.run.sessionCutoff} ${q.run.timezone}`],
                [bi("Correction attempts", "محاولات التصحيح"), q.maxCorrectionAttempts == null ? "—" : bi(`${q.maxCorrectionAttempts} per article, then Reject`, `${q.maxCorrectionAttempts} لكل مقال، ثم يُرفض`)],
                [bi("Laya required", "هل ليا مطلوب"), q.run.layaRequired ? bi("Yes", "نعم") : bi("No (team decision pending)", "لا (قرار الفريق معلَّق)")],
                [bi("Not supplied", "غير مقدَّم"), q.run.missingReference.length ? q.run.missingReference.map((m) => m.replaceAll("_", " ")).join(", ") : "—"],
              ].map(([k, v]) => (
                <div key={k} className="flex gap-3 border-b border-border/60 py-1.5">
                  <dt className="w-36 shrink-0 text-muted-foreground">{k}</dt>
                  <dd className="min-w-0 text-foreground [overflow-wrap:anywhere]">{v}</dd>
                </div>
              ))}
            </dl>
            </TechnicalDetails>
            <p className="mt-4 text-caption text-muted-foreground">{bi("The run was made by the quality-check team and is imported, not re-run. To reload this page from its files:", "أجرى فريق فحص الجودة هذا التشغيل، وهو مستورد ولم يُعَد تشغيله. لإعادة تحميل هذه الصفحة من ملفاتها:")}</p>
            <pre dir="ltr" className="mt-2 overflow-x-auto rounded-md bg-surface-2 p-3 text-[12px]">python -X utf8 -m egx_mi.models.news_analysis</pre>
          </Panel>
        </div>
      </More>
    </div>
  );
}

function toQuery(values: Record<string, string>): string {
  const qs = new URLSearchParams(Object.entries(values).filter(([, v]) => v)).toString();
  return qs ? `?${qs}` : "";
}
