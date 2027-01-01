import type { DalilAction, DalilContext } from "./types";

/**
 * Five suggested questions per page. Each carries the structured action it stands for, so a suggestion is
 * answered from our data directly (no Gemini request). Model, date and company come from the page context.
 */
export type Suggestion = { text: string; lang: "en" | "ar"; action: DalilAction };

const s = (text: string, action: DalilAction, lang: "en" | "ar" = "en"): Suggestion => ({ text, lang, action: { language: lang, ...action } });

export function suggestionsFor(ctx: DalilContext): Suggestion[] {
  const c = ctx.company;
  const page = ctx.page;
  if (page.startsWith("/companies/") && c && page !== "/companies/compare") {
    return [
      s(`Give me a summary of ${c}`, { intent: "company_summary", companies: [c] }),
      s(`Why is ${c} ranked where it is?`, { intent: "why_rank", companies: [c] }),
      s(`Why did ${c}'s rank change?`, { intent: "rank_change", companies: [c] }),
      s(`Show the news for ${c}`, { intent: "news", companies: [c] }),
      s(`ما ترتيب ${c} في التذبذب المتوقع؟`, { intent: "company_rank", companies: [c] }, "ar"),
    ];
  }
  if (page === "/explainability" && c) {
    return [
      s(`Why is ${c} ranked here?`, { intent: "why_rank", companies: [c] }),
      s(`Why did ${c}'s rank change?`, { intent: "rank_change", companies: [c] }),
      s(`Predicted vs actual for ${c}`, { intent: "predicted_vs_actual", companies: [c] }),
      s("What are contribution points?", { intent: "glossary", term: "contribution_points" }),
      s(`لماذا رتّب النموذج ${c} في هذا المركز؟`, { intent: "why_rank", companies: [c] }, "ar"),
    ];
  }
  if (page === "/model-comparison" || page.startsWith("/news-analysis/value")) {
    return [
      s("Compare models A to D and the naive baseline", { intent: "compare_models" }),
      s("Does news help?", { intent: "news_help" }),
      s("What is the top-3 score?", { intent: "glossary", term: "ndcg3" }),
      s("What is the unseen test?", { intent: "glossary", term: "unseen_test" }),
      s("هل تساعد الأخبار في ترتيب التذبذب؟", { intent: "news_help" }, "ar"),
    ];
  }
  if (page.startsWith("/news") || page === "/nlp-quality") {
    return [
      s("Show the latest stored headlines", { intent: "news" }),
      s("Show news from the unseen test period", { intent: "news", period: "unseen" }),
      s("Does news help?", { intent: "news_help" }),
      s("What is net tone?", { intent: "glossary", term: "net_tone" }),
      s("كم عدد المقالات في البيانات؟", { intent: "available_data" }, "ar"),
    ];
  }
  if (page === "/data-universe") {
    return [
      s("What data does the app hold?", { intent: "available_data" }),
      s("What is the development period?", { intent: "glossary", term: "development_period" }),
      s("What is walk-forward training?", { intent: "glossary", term: "walk_forward" }),
      s("What can Dalil do?", { intent: "capabilities" }),
      s("ما البيانات المتاحة في التطبيق؟", { intent: "available_data" }, "ar"),
    ];
  }
  const model = ctx.model || page === "/" || page.startsWith("/risk-ranking") || page === "/explainability" || page === "/companies/compare";
  if (model) {
    return [
      s("Which companies are expected to move most?", { intent: "ranking", top_n: 5 }),
      s("Predicted vs actual for this day", { intent: "predicted_vs_actual" }),
      s("Does news help?", { intent: "news_help" }),
      s("Compare models A to D", { intent: "compare_models" }),
      s("ما أعلى 3 شركات في التذبذب المتوقع؟", { intent: "ranking", top_n: 3 }, "ar"),
    ];
  }
  return [
    s("What can Dalil do?", { intent: "capabilities" }),
    s("Does news help?", { intent: "news_help" }),
    s("Compare models A to D", { intent: "compare_models" }),
    s("What data does the app hold?", { intent: "available_data" }),
    s("ما معنى ترتيب التذبذب؟", { intent: "glossary", term: "volatility_ranking" }, "ar"),
  ];
}

/**
 * The welcome screen's 4 cards: Ranking, Why, Compare and Does news help?, based on the current page. Each is a
 * structured action (no language-model request). `top` is the first company of the model's ranking on the day the
 * question will use, when known, so "Why" names a real company; otherwise Dalil asks which company.
 */
export type WelcomeCardData = { kind: "ranking" | "why" | "compare" | "news"; title: string; text: string; action: DalilAction };

export function welcomeCards(ctx: DalilContext, top: string | null): WelcomeCardData[] {
  const c = ctx.company;
  const en = (action: DalilAction): DalilAction => ({ language: "en", ...action });
  const onCompanies = ctx.page === "/companies/compare";
  const whyCompany = c ?? top;
  return [
    c
      ? { kind: "ranking", title: "Ranking", text: `Where does ${c} rank for expected volatility?`, action: en({ intent: "company_rank", companies: [c] }) }
      : { kind: "ranking", title: "Ranking", text: "Which companies are expected to move most?", action: en({ intent: "ranking", top_n: 5 }) },
    whyCompany
      ? { kind: "why", title: "Why", text: c ? `Why is ${c} ranked where it is?` : `Why is ${whyCompany} ranked first?`, action: en({ intent: "why_rank", companies: [whyCompany] }) }
      : { kind: "why", title: "Why", text: "Why is a company ranked where it is?", action: en({ intent: "why_rank" }) },
    onCompanies || c
      ? { kind: "compare", title: "Compare", text: "Predicted vs what actually happened", action: en({ intent: "predicted_vs_actual", ...(c ? { companies: [c] } : {}) }) }
      : { kind: "compare", title: "Compare", text: "How do models A to D compare?", action: en({ intent: "compare_models" }) },
    { kind: "news", title: "Does news help?", text: "Do the news models beat prices alone?", action: en({ intent: "news_help" }) },
  ];
}
