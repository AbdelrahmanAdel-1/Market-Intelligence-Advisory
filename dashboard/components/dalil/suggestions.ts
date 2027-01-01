import type { DalilAction, DalilContext } from "./types";

/**
 * Five suggested questions per page. Each carries the structured action it stands for, so a suggestion is
 * answered from our data directly (no Gemini request). Model, date and company come from the page context.
 */
export type Suggestion = { text: string; lang: "en" | "ar"; action: DalilAction };

/**
 * Each suggestion in both languages. In an English app the first four are English and the fifth shows that Arabic
 * works too; in an Arabic app it is the other way round. The answer follows the language of the question.
 */
type Pair = [en: string, ar: string, action: DalilAction];
function pick(pairs: Pair[], app: "en" | "ar"): Suggestion[] {
  const other = app === "ar" ? "en" : "ar";
  return pairs.map(([en, ar, action], i) => {
    const lang = i === pairs.length - 1 ? other : app;
    return { text: lang === "ar" ? ar : en, lang, action: { ...action, language: lang } };
  });
}

export function suggestionsFor(ctx: DalilContext, app: "en" | "ar" = "en"): Suggestion[] {
  const c = ctx.company;
  const page = ctx.page;
  if (page.startsWith("/companies/") && c && page !== "/companies/compare") {
    return pick([
      [`Give me a summary of ${c}`, `أعطني ملخصًا عن ${c}`, { intent: "company_summary", companies: [c] }],
      [`Why is ${c} ranked where it is?`, `لماذا رتّب النموذج ${c} في هذا المركز؟`, { intent: "why_rank", companies: [c] }],
      [`Why did ${c}'s rank change?`, `لماذا تغيّرت مرتبة ${c}؟`, { intent: "rank_change", companies: [c] }],
      [`Show the news for ${c}`, `اعرض أخبار ${c}`, { intent: "news", companies: [c] }],
      [`Where does ${c} rank for expected volatility?`, `ما ترتيب ${c} في التذبذب المتوقع؟`, { intent: "company_rank", companies: [c] }],
    ], app);
  }
  if (page === "/explainability" && c) {
    return pick([
      [`Why is ${c} ranked here?`, `لماذا رتّب النموذج ${c} هنا؟`, { intent: "why_rank", companies: [c] }],
      [`Why did ${c}'s rank change?`, `لماذا تغيّرت مرتبة ${c}؟`, { intent: "rank_change", companies: [c] }],
      [`Predicted vs actual for ${c}`, `المتوقع مقابل الفعلي لـ ${c}`, { intent: "predicted_vs_actual", companies: [c] }],
      ["What are contribution points?", "ما معنى نقاط المساهمة؟", { intent: "glossary", term: "contribution_points" }],
      [`Why is ${c} ranked where it is?`, `لماذا رتّب النموذج ${c} في هذا المركز؟`, { intent: "why_rank", companies: [c] }],
    ], app);
  }
  if (page === "/model-comparison" || page.startsWith("/news-analysis/value")) {
    return pick([
      ["Compare models A to D and the simple rule", "قارن النماذج من A إلى D والقاعدة البسيطة", { intent: "compare_models" }],
      ["Does news help?", "هل تساعد الأخبار؟", { intent: "news_help" }],
      ["What is the top-3 score?", "ما معنى دقة ترتيب أول 3؟", { intent: "glossary", term: "ndcg3" }],
      ["What is the unseen test?", "ما معنى الاختبار النهائي؟", { intent: "glossary", term: "unseen_test" }],
      ["Does news help rank volatility?", "هل تساعد الأخبار في ترتيب التذبذب؟", { intent: "news_help" }],
    ], app);
  }
  if (page.startsWith("/news") || page === "/nlp-quality") {
    return pick([
      ["Show the latest stored headlines", "اعرض أحدث العناوين المحفوظة", { intent: "news" }],
      ["Show news from the unseen test period", "اعرض أخبار فترة الاختبار النهائي", { intent: "news", period: "unseen" }],
      ["Does news help?", "هل تساعد الأخبار؟", { intent: "news_help" }],
      ["What is net tone?", "ما معنى صافي النبرة؟", { intent: "glossary", term: "net_tone" }],
      ["How many articles are in the data?", "كم عدد المقالات في البيانات؟", { intent: "available_data" }],
    ], app);
  }
  if (page === "/data-universe") {
    return pick([
      ["What data does the app hold?", "ما البيانات المتاحة في التطبيق؟", { intent: "available_data" }],
      ["What is the development period?", "ما معنى فترة التطوير؟", { intent: "glossary", term: "development_period" }],
      ["What does trained only on the past mean?", "ما معنى يتدرّب على الماضي فقط؟", { intent: "glossary", term: "walk_forward" }],
      ["What can Dalil do?", "ماذا يستطيع دليل؟", { intent: "capabilities" }],
      ["What data does the app hold?", "ما البيانات المتاحة في التطبيق؟", { intent: "available_data" }],
    ], app);
  }
  const model = ctx.model || page === "/" || page.startsWith("/risk-ranking") || page === "/explainability" || page === "/companies/compare";
  if (model) {
    return pick([
      ["Which companies are expected to move most?", "أيّ الشركات يُتوقع أن تتحرك أكثر؟", { intent: "ranking", top_n: 5 }],
      ["Predicted vs actual for this day", "المتوقع مقابل الفعلي لهذا اليوم", { intent: "predicted_vs_actual" }],
      ["Does news help?", "هل تساعد الأخبار؟", { intent: "news_help" }],
      ["Compare models A to D", "قارن النماذج من A إلى D", { intent: "compare_models" }],
      ["Top 3 for expected volatility", "ما أعلى 3 شركات في التذبذب المتوقع؟", { intent: "ranking", top_n: 3 }],
    ], app);
  }
  return pick([
    ["What can Dalil do?", "ماذا يستطيع دليل؟", { intent: "capabilities" }],
    ["Does news help?", "هل تساعد الأخبار؟", { intent: "news_help" }],
    ["Compare models A to D", "قارن النماذج من A إلى D", { intent: "compare_models" }],
    ["What data does the app hold?", "ما البيانات المتاحة في التطبيق؟", { intent: "available_data" }],
    ["What is the volatility ranking?", "ما معنى ترتيب التذبذب؟", { intent: "glossary", term: "volatility_ranking" }],
  ], app);
}

/**
 * The welcome screen's 4 cards: Ranking, Why, Compare and Does news help?, based on the current page, in the app
 * language. Each is a structured action (no language-model request). `top` is the first company of the model's
 * ranking on the day the question will use, when known, so "Why" names a real company; otherwise Dalil asks which.
 */
export type WelcomeCardData = { kind: "ranking" | "why" | "compare" | "news"; title: string; text: string; action: DalilAction };

export function welcomeCards(ctx: DalilContext, top: string | null, lang: "en" | "ar" = "en"): WelcomeCardData[] {
  const c = ctx.company;
  const L = (en: string, ar: string) => (lang === "ar" ? ar : en);
  const act = (action: DalilAction): DalilAction => ({ language: lang, ...action });
  const onCompanies = ctx.page === "/companies/compare";
  const whyCompany = c ?? top;
  const titles = { ranking: L("Ranking", "الترتيب"), why: L("Why", "لماذا"), compare: L("Compare", "مقارنة"), news: L("Does news help?", "هل تساعد الأخبار؟") };
  return [
    c
      ? { kind: "ranking", title: titles.ranking, text: L(`Where does ${c} rank for expected volatility?`, `ما ترتيب ${c} في التذبذب المتوقع؟`), action: act({ intent: "company_rank", companies: [c] }) }
      : { kind: "ranking", title: titles.ranking, text: L("Which companies are expected to move most?", "أيّ الشركات يُتوقع أن تتحرك أكثر؟"), action: act({ intent: "ranking", top_n: 5 }) },
    whyCompany
      ? { kind: "why", title: titles.why, text: c ? L(`Why is ${c} ranked where it is?`, `لماذا رتّب النموذج ${c} في هذا المركز؟`) : L(`Why is ${whyCompany} ranked first?`, `لماذا جاءت ${whyCompany} في المركز الأول؟`), action: act({ intent: "why_rank", companies: [whyCompany] }) }
      : { kind: "why", title: titles.why, text: L("Why is a company ranked where it is?", "لماذا تأتي شركة في مركزها؟"), action: act({ intent: "why_rank" }) },
    onCompanies || c
      ? { kind: "compare", title: titles.compare, text: L("Predicted vs what actually happened", "المتوقع مقابل ما حدث فعلًا"), action: act({ intent: "predicted_vs_actual", ...(c ? { companies: [c] } : {}) }) }
      : { kind: "compare", title: titles.compare, text: L("How do models A to D compare?", "كيف تُقارن النماذج من A إلى D؟"), action: act({ intent: "compare_models" }) },
    { kind: "news", title: titles.news, text: L("Do the news models beat prices alone?", "هل تتفوّق نماذج الأخبار على الأسعار وحدها؟"), action: act({ intent: "news_help" }) },
  ];
}

/**
 * "Never show the same generic buttons twice in a row": when a refusal, not-found or clarification would offer
 * exactly the buttons of the previous Dalil message, offer these instead (fixed labels, structured actions, in the
 * answer's language). Company questions are offered only when the page names a company.
 */
type Button = { label: string; action: DalilAction };
const ALT: { en: string; ar: string; action: DalilAction; company?: true }[] = [
  { en: "Show the top 5", ar: "اعرض أعلى 5", action: { intent: "ranking", top_n: 5 } },
  { en: "Least volatile first", ar: "الأقل تذبذبًا أولًا", action: { intent: "ranking", top_n: 5, order: "least" } },
  { en: "Why is it ranked here?", ar: "لماذا هذا الترتيب؟", action: { intent: "why_rank" }, company: true },
  { en: "Compare models", ar: "قارن النماذج", action: { intent: "compare_models" } },
  { en: "Does news help?", ar: "هل تساعد الأخبار؟", action: { intent: "news_help" } },
  { en: "Latest headlines", ar: "أحدث العناوين", action: { intent: "news" } },
  { en: "What data is here?", ar: "ما البيانات المتاحة؟", action: { intent: "available_data" } },
  { en: "What can Dalil do?", ar: "ماذا يستطيع دليل؟", action: { intent: "capabilities" } },
];

const sameLabels = (a: Button[], b: Button[]) => a.length > 0 && a.length === b.length && a.every((x, i) => x.label === b[i].label);

export function freshButtons(buttons: Button[], previous: Button[] | null, ctx: DalilContext, lang: "en" | "ar"): Button[] {
  if (!previous || !sameLabels(buttons, previous)) return buttons;
  const used = new Set(previous.map((b) => b.label));
  return ALT.filter((o) => !used.has(o[lang]) && (!o.company || ctx.company))
    .slice(0, 3)
    .map((o) => ({ label: o[lang], action: { ...o.action, language: lang, ...(o.company && ctx.company ? { companies: [ctx.company] } : {}) } }));
}
