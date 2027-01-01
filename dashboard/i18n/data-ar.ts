/**
 * Arabic for the data tables in lib/models.ts (model names, inputs, periods). These tables are read synchronously
 * by server and client components alike, so they live here instead of messages/ar.json; TypeScript checks that
 * every English entry has an Arabic one. Terms follow docs/glossary.md.
 */
import type { ModelInfo, ModelInput, ModelKey, ModelStatus } from "@/lib/models";
import type { MetricId, MetricInfo } from "@/lib/metrics";

type Texts = Pick<ModelInfo, "label" | "name" | "hint" | "about" | "question" | "adds">;

export const MODELS_AR: Record<ModelKey, Texts> = {
  price: {
    label: "السعر", name: "النموذج A (السعر)", hint: "الأسعار السابقة فقط",
    about: "يرتّب الشركات الـ15 حسب التذبذب المتوقع من الأسعار والتداول السابقين وحدهما. وهو المرجع الذي تُقارن به النماذج الثلاثة الأخرى.",
    question: "ما مدى جودة الأسعار وحدها في ترتيب المخاطر؟", adds: "لا شيء",
  },
  sentiment: {
    label: "السعر + نبرة الأخبار", name: "النموذج B (السعر + نبرة الأخبار)", hint: "الأسعار مع مدى إيجابية الأخبار أو سلبيتها",
    about: "نموذج السعر مع ستة مقاييس لمدى إيجابية أو سلبية أخبار كل شركة، كما يقيّمها نموذج ذكاء اصطناعي.",
    question: "هل تضيف نبرة الأخبار ما تغفله الأسعار؟", adds: "نبرة الأخبار",
  },
  analysis: {
    label: "السعر + أحداث الأخبار", name: "النموذج C (السعر + أحداث الأخبار)", hint: "الأسعار مع نبرة الأخبار والأحداث التجارية الواردة فيها",
    about: "نموذج السعر مع القراءة الكاملة للأخبار بالذكاء الاصطناعي: ستة مقاييس لنبرة الأخبار وأربعة مقاييس للأحداث التجارية التي وجدها نموذج لغوي في المقالات المقبولة خلال آخر 20 يوم تداول (عددها، وعدد ما زال منها قيد المراجعة، وعدد السلبي منها بشدة، ونبرتها).",
    question: "هل تضيف أحداث الأخبار ما تغفله الأسعار؟", adds: "نبرة الأخبار وأحداثها",
  },
  newsOnly: {
    label: "الأخبار فقط", name: "النموذج D (الأخبار فقط)", hint: "نبرة الأخبار وأحداثها، بلا أسعار",
    about: "يرتّب من الأخبار وحدها، دون بيانات أسعار: مقاييس النبرة الستة نفسها ومقاييس الأحداث الأربعة. يُظهر ما تعرفه الأخبار وحدها.",
    question: "ما الذي تعرفه الأخبار وحدها؟", adds: "الأخبار وحدها بدلًا من الأسعار",
  },
};

export const INPUT_LABEL_AR: Record<ModelInput, string> = { prices: "الأسعار", tone: "نبرة الأخبار", events: "أحداث الأخبار" };
export const STATUS_LABEL_AR: Record<ModelStatus, string> = { live: "مرجع", tested: "بحث مبكر", waiting: "لم يُدرَّب بعد" };
export const PERIOD_LABEL_AR = { development: "التطوير", final_test: "الاختبار النهائي" } as const;

export const TEXT_AR = {
  study: "دراسة تاريخية، أغسطس 2021 إلى يوليو 2022",
  outside: "خارج فترتَي الاختبار",
  unseen: "أيام الاختبار الـ42 لا تحتوي إلا على نحو 2 من النوافذ المستقلة، كل منها 20 يوم تداول، لذا تعامل مع هذه النطاقات على أنها تقريبية.",
  noEvidence: "لا دليل على تحسّن في فترة الاختبار هذه",
};

/** The 15 companies' industries as the API sends them (stable English values), in Arabic. Unknown values stay as sent. */
export const INDUSTRY_AR: Record<string, string> = {
  Fertilizers: "الأسمدة", Mining: "التعدين", Banking: "البنوك", Tobacco: "التبغ", Aluminium: "الألومنيوم",
  Telecommunications: "الاتصالات", Automotive: "السيارات", "Investment banking": "بنوك الاستثمار",
  "Pharmaceutical distribution": "توزيع الأدوية", "Real estate": "العقارات", Pharmaceuticals: "الأدوية",
  Petrochemicals: "البتروكيماويات", "Food (sugar)": "الأغذية (السكر)", "Electrical equipment": "المعدات الكهربائية",
};
export const industryIn = (industry: string, locale: string) => (locale === "ar" ? INDUSTRY_AR[industry] ?? industry : industry);

/**
 * The ranking's reason headlines, as the API sends them (a fixed set built in src/egx_mi/models/risk_reasons.py,
 * sentiment_daily.py and news_models_daily.py). Translated by their exact English text; anything new stays English.
 */
export const REASON_AR: Record<string, string> = {
  "High long-run volatility": "تذبذب مرتفع على المدى الطويل",
  "Low long-run volatility": "تذبذب منخفض على المدى الطويل",
  "Above-average long-run volatility": "تذبذب أعلى من المتوسط على المدى الطويل",
  "Below-average long-run volatility": "تذبذب أقل من المتوسط على المدى الطويل",
  "Long-run volatility in line with peers": "تذبذب طويل المدى مماثل للشركات الأخرى",
  "High volatility this past week": "تذبذب مرتفع خلال الأسبوع الماضي",
  "Low volatility this past week": "تذبذب منخفض خلال الأسبوع الماضي",
  "Above-average volatility this past week": "تذبذب أعلى من المتوسط خلال الأسبوع الماضي",
  "Below-average volatility this past week": "تذبذب أقل من المتوسط خلال الأسبوع الماضي",
  "Volatility this past week in line with peers": "تذبذب الأسبوع الماضي مماثل للشركات الأخرى",
  "High volatility over the past month": "تذبذب مرتفع خلال الشهر الماضي",
  "Low volatility over the past month": "تذبذب منخفض خلال الشهر الماضي",
  "Above-average volatility over the past month": "تذبذب أعلى من المتوسط خلال الشهر الماضي",
  "Below-average volatility over the past month": "تذبذب أقل من المتوسط خلال الشهر الماضي",
  "Volatility over the past month in line with peers": "تذبذب الشهر الماضي مماثل للشركات الأخرى",
  "Heavily traded compared with peers": "تداول كثيف مقارنةً بالشركات الأخرى",
  "Thinly traded compared with peers": "تداول ضعيف مقارنةً بالشركات الأخرى",
  "Traded more than average compared with peers": "تداول أكثر من المتوسط مقارنةً بالشركات الأخرى",
  "Traded less than average compared with peers": "تداول أقل من المتوسط مقارنةً بالشركات الأخرى",
  "Trading activity in line with peers": "نشاط تداول مماثل للشركات الأخرى",
  "No single dominant factor": "لا يوجد عامل واحد غالب",
  "No news this session": "لا أخبار في يوم التداول هذا",
  "Negative news": "أخبار سلبية",
  "Positive news": "أخبار إيجابية",
  "Mixed or neutral news": "أخبار مختلطة أو محايدة",
  "No news events in the last 20 sessions": "لا أحداث أخبار في آخر 20 يوم تداول",
  "Strong negative news events": "أحداث أخبار سلبية بشدة",
  "Pending news events": "أحداث أخبار لم تكتمل بعد",
  "News events reported": "أحداث أخبار مُبلَّغ عنها",
};
export const reasonIn = (reason: string, locale: string) => (locale === "ar" ? REASON_AR[reason] ?? reason : reason);

/** Explanation factor groups (API ids). */
export const GROUP_AR: Record<string, string> = {
  usual: "التذبذب طويل المدى",
  recent: "التذبذب قصير المدى (أسبوع)",
  month: "التذبذب متوسط المدى (شهر)",
  trading: "نشاط التداول",
  news: "نبرة الأخبار",
  events: "أحداث الأخبار",
};
/** Explanation measures (API ids). */
export const FEATURE_AR: Record<string, string> = {
  vol_5: "التذبذب اليومي، 5 أيام تداول",
  vol_10: "التذبذب اليومي، 10 أيام تداول",
  vol_20: "التذبذب اليومي، 20 يوم تداول",
  vol_60: "التذبذب اليومي، 60 يوم تداول",
  vol_all_history: "التذبذب اليومي، كل التاريخ",
  range_5: "الفرق اليومي بين الأعلى والأدنى، 5 أيام تداول",
  range_20: "الفرق اليومي بين الأعلى والأدنى، 20 يوم تداول",
  range_60: "الفرق اليومي بين الأعلى والأدنى، 60 يوم تداول",
  downside_20: "تذبذب الهبوط، 20 يوم تداول",
  largest_move_20: "أكبر تحرك في يوم واحد، 20 يوم تداول",
  traded_value_20: "متوسط قيمة التداول اليومية، 20 يوم تداول",
  net_sentiment: "صافي النبرة",
  negative_sentiment: "احتمال السلبية",
  news_intensity: "عدد المقالات",
  sentiment_dispersion: "الاختلاف بين المقالات",
  sentiment_trend: "النبرة مقارنة بآخر 5 أيام تداول",
  sentiment_shock: "مفاجأة النبرة (20 يوم تداول)",
  events_20: "أحداث الأخبار، 20 يوم تداول",
  pending_events_20: "الأحداث التي لم تكتمل بعد، 20 يوم تداول",
  risk_signals_20: "الأحداث السلبية بشدة، 20 يوم تداول",
  event_tone_20: "نبرة الأحداث، 20 يوم تداول",
};

/** "EGP 5.5 million" / "EGP 850 thousand" -> "5.5 مليون جنيه" / "850 ألف جنيه"; percentages stay as they are. */
const moneyAr = (v: string) => v.replace(/^EGP ([\d.,]+) million$/, "$1 مليون جنيه").replace(/^EGP ([\d.,]+) thousand$/, "$1 ألف جنيه");
/** "highest of 15", "4th highest of 15", "the middle of 15". */
function standingAr(s: string): string {
  const mid = s.match(/^the middle of (\d+)$/);
  if (mid) return `في المنتصف بين ${mid[1]}`;
  const m = s.match(/^(?:(\d+)(?:st|nd|rd|th) )?(highest|lowest) of (\d+)$/);
  if (!m) return s;
  const side = m[2] === "highest" ? "الأعلى" : "الأدنى";
  return m[1] ? `المرتبة ${m[1]} من ${side} بين ${m[3]}` : `${side} بين ${m[3]}`;
}
const PEER = /, against a peer median of (.+): (.+)\.$/;
/** "5 أيام تداول" (3 to 10 take the plural), "20 يوم تداول". */
export const tradingDays = (n: string | number) => (Number(n) >= 3 && Number(n) <= 10 ? `${n} أيام تداول` : `${n} يوم تداول`);

/**
 * The evidence sentences the API writes from fixed templates (src/egx_mi/models/risk_reasons.py, sentiment_daily.py,
 * news_models_daily.py), said in Arabic with the same figures. A sentence that matches no template stays in English
 * rather than being guessed.
 */
export function evidenceAr(en: string): string {
  const peer = en.match(PEER);
  const tail = peer ? `، مقابل وسيط ${moneyAr(peer[1])} بين الشركات: ${standingAr(peer[2])}.` : "";
  const head = peer ? en.slice(0, peer.index) : en;
  let m: RegExpMatchArray | null;
  if (peer && (m = head.match(/^Daily volatility of (\S+) (?:over (\d+) sessions|(since April 2021)) \(about (\S+) annualised\)$/)))
    return `تذبذب يومي ${m[1]} ${m[3] ? "منذ أبريل 2021" : `على مدى ${tradingDays(m[2])}`} (نحو ${m[4]} سنويًا)${tail}`;
  if (peer && (m = head.match(/^Average gap of (\S+) between the day's high and low over (\d+) sessions$/)))
    return `متوسط الفرق بين أعلى سعر وأدناه في اليوم ${m[1]} على مدى ${tradingDays(m[2])}${tail}`;
  if (peer && (m = head.match(/^Downside volatility \(falls only\) of (\S+) a day over (\d+) sessions$/)))
    return `تذبذب الهبوط (الانخفاضات فقط) ${m[1]} يوميًا على مدى ${tradingDays(m[2])}${tail}`;
  if (peer && (m = head.match(/^Largest one-day move of (\S+) in (\d+) sessions$/)))
    return `أكبر تحرك في يوم واحد ${m[1]} خلال ${tradingDays(m[2])}${tail}`;
  if (peer && (m = head.match(/^Average trading value of (EGP [\d.,]+ (?:million|thousand)) a day over (\d+) sessions$/)))
    return `متوسط قيمة التداول ${moneyAr(m[1])} يوميًا على مدى ${tradingDays(m[2])}${tail}`;
  if (/^No article about the company was published for this session/.test(en))
    return "لم يُنشر أي مقال عن الشركة في يوم التداول هذا، لذا مقاييس أخبارها صفر. أي أثر ظاهر يأتي فقط من مقارنتها بشركات كانت لها أخبار.";
  if ((m = en.match(/^(\d+) articles? this session\. The tone reading's average negative probability (\d+)% and net tone ([+-]?[\d.]+) on a scale of -1 to \+1(?:; (more positive|more negative) than its last five sessions by ([\d.]+))?\.$/i)))
    return `${m[1]} مقال في يوم التداول هذا. متوسط احتمال السلبية في قراءة النبرة ${m[2]}% وصافي النبرة ${m[3]} على مقياس من -1 إلى +1${m[4] ? `؛ ${m[4] === "more positive" ? "أكثر إيجابية" : "أكثر سلبية"} من أيام التداول الخمسة السابقة بمقدار ${m[5]}` : ""}.`;
  if (/^The AI found no event about the company in approved articles over the last 20 sessions/.test(en))
    return "لم يجد الذكاء الاصطناعي أي حدث عن الشركة في المقالات المقبولة خلال آخر 20 يوم تداول، لذا مقاييس أحداثها صفر. أي أثر ظاهر يأتي فقط من مقارنتها بشركات كانت لها أحداث.";
  if ((m = en.match(/^(\d+) events? in approved articles over the last 20 sessions; (\d+) still pending \(proposed, announced or approved\) and (\d+) strongly negative\.(?: Average event tone ([+-]?[\d.]+) on a scale of -1 to \+1\.)?$/)))
    return `${m[1]} حدث في المقالات المقبولة خلال آخر 20 يوم تداول؛ ${m[2]} منها لم تكتمل بعد (مقترحة أو معلنة أو معتمدة) و${m[3]} سلبية بشدة.${m[4] ? ` متوسط نبرة الأحداث ${m[4]} على مقياس من -1 إلى +1.` : ""}`;
  if ((m = en.match(/^The factors add up to ([+-]?[\d.]+) points compared with the average company\.$/)))
    return `مجموع العوامل ${m[1]} نقطة مقارنة بالشركة المتوسطة.`;
  return en;
}
/** Keep signed numbers and percentages left-to-right inside Arabic text ("+3.8%", not "%3.8+"); see lib/format.ts. */
export const ltrNumbers = (s: string) => s.replace(/(?<![\d\u2066])[+\u2212±-]?\d[\d.,]*%|[+\u2212±]\d[\d.,]*(?![\d%])/g, "\u2066$&\u2069");
export const evidenceIn = (en: string, locale: string) => (locale === "ar" ? ltrNumbers(evidenceAr(en)) : en);

/** The ranking metrics (lib/metrics.ts): plain name and explanations. The technical label (NDCG@3 …) stays. */
export const METRICS_AR: Record<MetricId, Pick<MetricInfo, "name" | "line" | "business">> = {
  ndcg_3: { name: "دقة ترتيب أول 3", line: "مدى تطابق الشركات الـ3 المرتّبة الأكثر تذبذبًا مع الـ3 التي تحركت أكثر فعليًا، بالترتيب الصحيح. القيمة 1.00 مثالية.", business: "يناسب مكتبًا لا يتصرف إلا على أول 3 تنبيهات كل يوم." },
  ndcg_5: { name: "دقة ترتيب أول 5", line: "الفحص نفسه على أول 5: هل الشركات الـ5 المرتّبة الأكثر تذبذبًا هي فعلًا الأكثر تذبذبًا، بالترتيب؟ القيمة 1.00 مثالية.", business: "يناسب قائمة متابعة قصيرة من 5 أسماء." },
  ndcg_10: { name: "دقة ترتيب أول 10", line: "الفحص نفسه على أول 10 من 15، والأخطاء قرب القمة تكلّف أكثر من الأخطاء قرب القاع. القيمة 1.00 مثالية.", business: "يناسب تحديد أيّ ثلثَي الشركات يحتاجان إلى انتباه." },
  ndcg_15: { name: "دقة الترتيب الكامل", line: "الترتيب الكامل للشركات الـ15 مقابل ما حدث فعلًا، مع وزن أكبر للقمة. القيمة 1.00 مثالية.", business: "يناسب تحديد حجم كل مركز حسب تذبذبه المتوقع، لا أول الأسماء فقط." },
  hits_3: { name: "نسبة الإصابة في أول 3", line: "من الشركات الـ3 المصنّفة الأكثر تذبذبًا، نسبة التي كانت فعلًا بين الـ3 الأكثر تذبذبًا. الاختيار العشوائي يصيب 20%.", business: "أبسط اختبار لقائمة التنبيهات: كم تنبيهًا كان صحيحًا." },
  hits_5: { name: "نسبة الإصابة في أول 5", line: "من الشركات الـ5 المصنّفة الأكثر تذبذبًا، نسبة التي كانت فعلًا بين الـ5 الأكثر تذبذبًا. الاختيار العشوائي يصيب 33%.", business: "كم اسمًا في قائمة متابعة من 5 أسماء استحق أن يكون فيها." },
  rank_ic: { name: "ارتباط الترتيب", line: "مدى اتباع الترتيب الكامل للترتيب الفعلي، من −1 (معكوس) إلى +1 (متطابق). الترتيب العشوائي يسجّل 0.", business: "المقياس الكمّي المعتاد لإشارة الترتيب؛ ما فوق 0.1 يُعدّ عادةً مفيدًا." },
  rank_error: { name: "متوسط خطأ الترتيب", line: "كم مرتبة، في المتوسط، ابتعدت المرتبة المتوقعة للشركة عن مرتبتها الفعلية. الأقل أفضل؛ العشوائي نحو 5.", business: "إلى أيّ حد يمكن أن تبتعد مرتبة تذبذب شركة واحدة." },
};
export const METRIC_GROUPS_AR: { id: MetricInfo["group"]; label: string }[] = [
  { id: "top", label: "دقة الترتيب (NDCG)" },
  { id: "hits", label: "نسبة الإصابة" },
  { id: "order", label: "الترتيب الكامل" },
];
