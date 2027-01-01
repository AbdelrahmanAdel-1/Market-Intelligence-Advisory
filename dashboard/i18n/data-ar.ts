/**
 * Arabic for the data tables in lib/models.ts (model names, inputs, periods). These tables are read synchronously
 * by server and client components alike, so they live here instead of messages/ar.json; TypeScript checks that
 * every English entry has an Arabic one. Terms follow docs/glossary.md.
 */
import { plain } from "@/lib/plain";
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

/**
 * Provenance notes (API and page envelopes), keyed by the exact English text. An unknown note stays in English, so a
 * new note can never be shown with the wrong meaning. Terms follow docs/glossary.md.
 */
export const NOTE_AR: Record<string, string> = {
  "Rules are checked against the real daily data of the 15 companies in this prototype (volatility ranks and news tone), replayed over the study year. Rules are stored in this browser.":
    "تُفحص القواعد على البيانات اليومية الحقيقية للشركات الخمس عشرة في هذا النموذج الأولي (ترتيب التذبذب ونبرة الأخبار)، بإعادة تشغيل سنة الدراسة. تُحفظ القواعد في هذا المتصفح.",
  "Every number on this page is counted live from the project database.": "كل رقم في هذه الصفحة محسوب مباشرة من قاعدة بيانات المشروع.",
  "The saved quality-check run on the news tone and news events of the 1,803 articles in this prototype. It is imported as it is, not re-run.":
    "تشغيل فحص الجودة المحفوظ على نبرة الأخبار وأحداثها في 1,803 مقالة في هذا النموذج الأولي. وهو مستورد كما هو، ولم يُعَد تشغيله.",
  "Real results: a fixed simple rule (rank by the last 20 trading days' volatility) scored on the same days, companies and actual ranks as the four models; likely ranges from repeated resampling.":
    "نتائج حقيقية: قاعدة بسيطة ثابتة (الترتيب حسب تذبذب آخر 20 يوم تداول) قُيّمت على الأيام والشركات والترتيب الفعلي نفسه للنماذج الأربعة؛ والنطاقات المرجّحة من إعادة المعاينة المتكررة.",
  "Real index reviews and members, as stored in index_periods and index_constituents.":
    "مراجعات المؤشر وأعضاؤه الحقيقيون، كما هي محفوظة في index_periods وindex_constituents.",
  "Real counts of every article in the database, by month in Cairo time.":
    "أعداد حقيقية لكل مقالة في قاعدة البيانات، حسب الشهر بتوقيت القاهرة.",
  "Real prices: for each company and EGX week (Sunday to Thursday), the standard deviation of its daily returns that week. Weeks with fewer than 3 returns are left empty. This is what happened, and it is the same for every model.":
    "أسعار حقيقية: لكل شركة وكل أسبوع تداول في البورصة المصرية (الأحد إلى الخميس)، الانحراف المعياري لعوائدها اليومية في ذلك الأسبوع. الأسابيع التي فيها أقل من 3 عوائد تُترك فارغة. هذا ما حدث فعلًا، وهو واحد لكل النماذج.",
  "Real diagnostic: does the news tone explain the price model's mistakes? Compared at the same predicted rank, with date-bootstrap intervals.":
    "فحص حقيقي: هل تفسّر نبرة الأخبار أخطاء نموذج السعر؟ المقارنة عند المركز المتوقع نفسه، مع نطاقات من إعادة معاينة الأيام.",
  "Real news tone for the 1,803 articles about the 15 companies in this prototype.":
    "نبرة أخبار حقيقية لـ1,803 مقالة عن الشركات الـ15 في هذا النموذج الأولي.",
  "Real prices, news and news tone; news events as labelled per block.":
    "أسعار وأخبار ونبرة أخبار حقيقية؛ وأحداث الأخبار كما هو موضّح في كل قسم.",
  "Real experiment, trained only on the past: the price model against the same model with six news-tone inputs added, on the days whose outcome is known.":
    "تجربة حقيقية، يتدرّب فيها النموذج على الماضي فقط: نموذج السعر مقابل النموذج نفسه بعد إضافة ستة مدخلات لنبرة الأخبار، في الأيام التي عُرفت نتيجتها.",
  "Real run of the eight quality checks on the 1,803 articles in this prototype: their news events and news tone. Counted in articles; an article with several events counts once.":
    "تشغيل حقيقي لفحوصات الجودة الثمانية على 1,803 مقالة في هذا النموذج الأولي: أحداث أخبارها ونبرتها. العدّ بالمقالات؛ المقالة التي فيها عدة أحداث تُحسب مرة واحدة.",
  "Real news for the 15 companies in this prototype with each article's news tone and quality-check result (Approved or Needs review) and reasons.":
    "أخبار حقيقية للشركات الـ15 في هذا النموذج الأولي، مع نبرة كل مقالة ونتيجة فحوصات الجودة (مقبول أو يحتاج مراجعة) وأسبابها.",
  "Illustrative: generated in the AI's exact output format while the real output is being processed. Headlines are real; events and their sentiment are not results.":
    "توضيحي: مولَّد بصيغة مخرجات الذكاء الاصطناعي نفسها إلى أن تكتمل معالجة المخرجات الحقيقية. العناوين حقيقية؛ أما الأحداث ونبرتها فليست نتائج.",
  "Real news events found by the AI. Only articles that passed the quality checks feed the numbers; held articles are listed but marked.":
    "أحداث أخبار حقيقية وجدها الذكاء الاصطناعي. لا تدخل في الأرقام إلا المقالات التي اجتازت فحوصات الجودة؛ المقالات المعلّقة معروضة لكنها مميّزة.",
  "Real results, trained only on the past: the price model against the same model with six news-tone inputs and four news-event inputs (approved articles only) added, on the same days.":
    "نتائج حقيقية، يتدرّب فيها النموذج على الماضي فقط: نموذج السعر مقابل النموذج نفسه بعد إضافة ستة مدخلات لنبرة الأخبار وأربعة مدخلات لأحداث الأخبار (من المقالات المقبولة فقط)، في الأيام نفسها.",
  "Real results, trained only on the past: the price model against a model that learns from news alone (six news-tone and four news-event inputs, no prices), on the same days.":
    "نتائج حقيقية، يتدرّب فيها النموذج على الماضي فقط: نموذج السعر مقابل نموذج يتعلم من الأخبار وحدها (ستة مدخلات لنبرة الأخبار وأربعة لأحداث الأخبار، بلا أسعار)، في الأيام نفسها.",
  "Real results: the price + news tone model (the price model plus six news-tone inputs), trained only on the past on its own schedule. Tested, not in use.":
    "نتائج حقيقية: نموذج السعر + نبرة الأخبار (نموذج السعر مع ستة مدخلات لنبرة الأخبار)، يتدرّب على الماضي فقط وفق جدوله الخاص. مُختبَر، وغير مستخدم.",
  "Real results: the price + news events model (the price model plus six news-tone inputs and four news-event inputs from approved articles), trained only on the past on the same schedule as the other models. Tested, not in use.":
    "نتائج حقيقية: نموذج السعر + أحداث الأخبار (نموذج السعر مع ستة مدخلات لنبرة الأخبار وأربعة مدخلات لأحداث الأخبار من المقالات المقبولة)، يتدرّب على الماضي فقط وفق جدول النماذج الأخرى نفسه. مُختبَر، وغير مستخدم.",
  "Real results: the news-only model, which learns from the six news-tone inputs and four news-event inputs only, with no prices, trained only on the past on the same schedule. Tested, not in use.":
    "نتائج حقيقية: نموذج الأخبار فقط، الذي يتعلم من ستة مدخلات لنبرة الأخبار وأربعة مدخلات لأحداث الأخبار فقط، بلا أسعار، ويتدرّب على الماضي فقط وفق الجدول نفسه. مُختبَر، وغير مستخدم.",
  // Page envelopes (dashboard)
  "Real data for the 15 companies in this prototype, 1 Aug 2021 to 31 Jul 2022: EGX prices, the selected model's volatility rank and news tone. Industry is public company information.":
    "بيانات حقيقية للشركات الـ15 في هذا النموذج الأولي، من 1 أغسطس 2021 إلى 31 يوليو 2022: أسعار البورصة المصرية، وترتيب التذبذب في النموذج المختار، ونبرة الأخبار. القطاع معلومة عامة عن الشركة.",
  "Real EGX prices, each model's daily volatility rank and reasons, and news tone for the study year (1 Aug 2021 to 31 Jul 2022).":
    "أسعار حقيقية من البورصة المصرية، وترتيب التذبذب اليومي لكل نموذج وأسبابه، ونبرة الأخبار لسنة الدراسة (1 أغسطس 2021 إلى 31 يوليو 2022).",
  "Real: the 1,803 articles about the 15 companies (Aug 2021 – Jul 2022), the news tone of each and the quality-check result of each.":
    "حقيقي: 1,803 مقالة عن الشركات الـ15 (أغسطس 2021 – يوليو 2022)، ونبرة كل منها ونتيجة فحوصات الجودة لكل منها.",
  "Headlines, the news tone and the news events are all real.":
    "العناوين ونبرة الأخبار وأحداث الأخبار كلها حقيقية.",
  "Headlines and the news tone are real; the news events are illustrative.":
    "العناوين ونبرة الأخبار حقيقية؛ أما أحداث الأخبار فتوضيحية.",
  "Real walk-forward experiments on the 15 POC companies, read from their saved summaries.":
    "تجارب حقيقية يتدرّب فيها النموذج على الماضي فقط، على الشركات الـ15 في النموذج الأولي، مقروءة من ملخصاتها المحفوظة.",
  "Headlines, dates, links, Laya labels and JAIS events are real. Events of articles held for review are shown but not counted.":
    "العناوين والتواريخ والروابط ونبرة الأخبار وأحداث الأخبار حقيقية. أحداث المقالات المعلّقة للمراجعة معروضة لكنها غير محسوبة.",
  "Headlines, dates, links and Laya labels are real. Events under each headline are illustrative until the JAIS output is loaded.":
    "العناوين والتواريخ والروابط ونبرة الأخبار حقيقية. الأحداث تحت كل عنوان توضيحية إلى أن تُحمَّل المخرجات الحقيقية.",
  "Real data for the 15 companies in this prototype: adjusted prices, the selected model's daily volatility rank and news tone. Your lists are stored in this browser.":
    "بيانات حقيقية للشركات الـ15 في هذا النموذج الأولي: الأسعار المعدّلة، وترتيب التذبذب اليومي في النموذج المختار، ونبرة الأخبار. قوائمك محفوظة في هذا المتصفح.",
  "Illustrative — pending backtest. Produced by a seeded generator over the real tickers; not a research result.":
    "توضيحي — بانتظار الاختبار على البيانات السابقة. مولَّد آليًا على رموز الشركات الحقيقية؛ ليس نتيجة بحثية.",
};
export const noteIn = (note: string, locale: string) => (locale === "ar" ? NOTE_AR[note] ?? note : note);

/**
 * Labels that the news research payloads carry (market measures, jump conditions, correlations, tests, experiment
 * runs and inputs), keyed by their English text. The adapter rewords technical names first (lib/plain.ts), so each
 * key is also stored in its reworded form. Unknown text stays in English.
 */
const API_TEXT_AR_RAW: Record<string, string> = {
  "Price range, news day": "نطاق السعر، يوم الخبر",
  "Price range, next session": "نطاق السعر، يوم التداول التالي",
  "Price range, next 5 sessions": "نطاق السعر، أيام التداول الـ5 التالية",
  "Size of the move, news day": "حجم الحركة، يوم الخبر",
  "Return, next session": "العائد، يوم التداول التالي",
  "Traded value, news day": "قيمة التداول، يوم الخبر",
  "Any news": "أي خبر",
  "Negative news (Laya)": "أخبار سلبية",
  "Any LLM event": "أي حدث أخبار",
  "LLM risk signal": "إشارة خطر من أحداث الأخبار",
  "More articles, same week": "مقالات أكثر، في الأسبوع نفسه",
  "More articles, next week": "مقالات أكثر، في الأسبوع التالي",
  "More negative tone, same week": "نبرة أكثر سلبية، في الأسبوع نفسه",
  "More negative tone, next week": "نبرة أكثر سلبية، في الأسبوع التالي",
  "More LLM events, same week": "أحداث أخبار أكثر، في الأسبوع نفسه",
  "More risk signals, next week": "إشارات خطر أكثر، في الأسبوع التالي",
  "News volume": "حجم الأخبار",
  "Volatility, same week": "التذبذب، في الأسبوع نفسه",
  "Volatility, next week": "التذبذب، في الأسبوع التالي",
  "Negative share": "نسبة السلبي",
  "Event count": "عدد الأحداث",
  "Risk signals": "إشارات الخطر",
  "Event day vs no news": "يوم حدث مقابل لا أخبار",
  "Event day vs other news days": "يوم حدث مقابل أيام الأخبار الأخرى",
  "Risk-signal day vs other event days": "يوم إشارة خطر مقابل أيام الأحداث الأخرى",
  "Ridge, next 20 sessions (the risk ranker)": "نموذج موزون بسيط، أيام التداول الـ20 التالية (نموذج ترتيب التذبذب)",
  "LambdaMART, next 20 sessions": "نموذج ترتيب متعلّم (LambdaMART)، أيام التداول الـ20 التالية",
  "Ridge, next 2 sessions": "نموذج موزون بسيط، يوما التداول التاليان",
  "Ridge, next session": "نموذج موزون بسيط، يوم التداول التالي",
  "Net tone": "صافي النبرة",
  "Adopt a sentiment version only if its 95% interval of the daily NDCG@3 gain over M0 is above 0 and the gain is positive in both halves of development; fewest features wins.":
    "تُعتمد نسخة نبرة الأخبار فقط إذا كان النطاق المرجّح (95%) لمكسبها اليومي في دقة ترتيب أول 3 (NDCG@3) على M0 فوق 0، وكان المكسب موجبًا في نصفي فترة التطوير؛ وعند التساوي تفوز النسخة ذات المدخلات الأقل.",
  "Negative probability": "احتمال السلبية",
  "Number of articles": "عدد المقالات",
  "Disagreement between articles": "الاختلاف بين المقالات",
  "Tone against the last 5 sessions": "النبرة مقارنة بآخر 5 أيام تداول",
  "Tone surprise (20 sessions)": "مفاجأة النبرة (20 يوم تداول)",
  "Only: Number of articles, News on calm companies": "فقط: عدد المقالات، والأخبار عن الشركات الهادئة",
  "Only: Number of articles, News on calm companies, Sentiment shock on calm companies": "فقط: عدد المقالات، والأخبار عن الشركات الهادئة، ومفاجأة النبرة لدى الشركات الهادئة",
};
let apiTextAr: Record<string, string> | null = null;
/** A research label in Arabic (raw or reworded key), or the English text when there is no entry. */
export function apiTextIn(en: string, locale: string): string {
  if (locale !== "ar") return en;
  apiTextAr ??= Object.fromEntries(Object.entries(API_TEXT_AR_RAW).flatMap(([k, v]) => [[k, v], [plain(k), v]]));
  return apiTextAr[en] ?? en;
}

/** Arabic names and meanings for the quality-check findings, keyed by the run's finding code (English comes from the API). */
export const FINDING_AR: Record<string, { label: string; meaning: string }> = {
  generation_status_unverified: { label: "لا حدث، والتوليد غير مؤكَّد", meaning: "لم يُرجع نموذج الأحداث أي حدث، ولا تؤكد بيانات التشغيل أن التوليد انتهى بشكل صحيح، فلا يمكن الوثوق بعبارة «لا حدث» بعد." },
  missing_affected_companies: { label: "حدث لا يذكر أي شركة", meaning: "حدث مستخرج لا يذكر أي شركة متأثرة." },
  invalid_category: { label: "فئة حدث غير معروفة", meaning: "فئة الحدث ليست من الفئات المعتمدة." },
  company_not_named_in_evidence: { label: "الشركة غير مذكورة في الاقتباس", meaning: "الشركة مذكورة في المقال لكن ليس داخل الجملة المقتبسة." },
  evidence_target_unverified: { label: "لم يثبت أن الاقتباس يخص الشركة", meaning: "الشركة مذكورة في المقال، لكن لا يمكن ربط الاقتباس بها." },
  company_not_mentioned: { label: "الشركة غير مذكورة", meaning: "الشركة التي يخصها الحدث غير مذكورة بوضوح في المقال." },
  evidence_names_other_company: { label: "الاقتباس يخص شركة أخرى", meaning: "الاقتباس يذكر شركة غير الشركة التي يخصها الحدث." },
  company_reference_ambiguous: { label: "اسم الشركة ملتبس", meaning: "المقال يستخدم اسمًا قد يعني أكثر من شركة." },
  evidence_from_headline: { label: "الاقتباس من العنوان", meaning: "الاقتباس مأخوذ من العنوان لا من نص المقال." },
  event_label_unsupported: { label: "الاقتباس لا يدعم التصنيف", meaning: "لا يحتوي الاقتباس على كلمة تناسب تصنيف الحدث (مثل «رأس المال» لزيادة رأس المال)." },
  evidence_not_verbatim: { label: "الاقتباس غير موجود في المقال", meaning: "الاقتباس لا يظهر في المقال حرفيًا." },
  cross_scope_disagreement_warning: { label: "نبرة المقال تختلف عن نبرة الحدث", meaning: "نبرة المقال كاملًا تختلف عن نبرة حدث فيه." },
  laya_llm_neutral_vs_directional: { label: "نموذج النبرة ونموذج الأحداث مختلفان: محايد مقابل اتجاه", meaning: "أحدهما رأى المقال محايدًا، والآخر إيجابيًا أو سلبيًا." },
  laya_aggregation_methods_disagree: { label: "طرق جمع نموذج النبرة مختلفة", meaning: "المقالات الطويلة تُقسَّم إلى أجزاء، ولم تعطِ الطرق الثلاث لجمع درجات الأجزاء التصنيف نفسه." },
  laya_llm_opposite_direction: { label: "نموذج النبرة ونموذج الأحداث في اتجاهين متعاكسين", meaning: "أحدهما رأى المقال إيجابيًا، والآخر سلبيًا." },
  inconsistent_event_sentiment: { label: "الأرقام تناقض النبرة", meaning: "الأرقام المقتبسة تشير إلى اتجاه، ونبرة الحدث إلى الاتجاه الآخر (مثل تراجع الربح مع نبرة إيجابية)." },
  low_confidence: { label: "ثقة منخفضة لنموذج الأحداث", meaning: "ثقة نموذج الأحداث نفسه في المقال أقل من 0.5." },
  same_story_other_article: { label: "الخبر نفسه في مقال آخر", meaning: "مقال آخر يروي الخبر نفسه؛ يُحتسب مرة واحدة." },
  effective_date_after_close: { label: "رُبط بجلسة مغلقة", meaning: "نُشر بعد إغلاق جلسته (13:30 في رمضان) لكنه رُبط بتلك الجلسة: أي نظر إلى المستقبل. صُحّح في قاعدة البيانات بالترحيل V26، بعد هذا التشغيل." },
  calendar_uncertain: { label: "يوم الجلسة غير مؤكَّد", meaning: "يقع في يوم عمل بلا جلسة مرصودة، وليس عطلة مؤكَّدة." },
  published_after_session_close: { label: "بعد الإغلاق", meaning: "نُشر بعد إغلاق جلسة ذلك اليوم، وقبل موعد 14:30." },
  effective_date_later_than_calendar: { label: "نُقل إلى الجلسة التالية", meaning: "نُشر بعد الإغلاق المبكر لذلك اليوم (13:30 في رمضان)، فيُحتسب للجلسة التالية. التأخير آمن: لا نظر إلى المستقبل." },
};

/** Arabic names and descriptions for the quality checks G1–G8 (English comes from the API). */
export const GUARDRAIL_AR: Record<string, { name: string; checks: string }> = {
  G1: { name: "الصيغة والنطاق", checks: "كل حقل مطلوب موجود وصحيح: احتمالات نموذج النبرة الثلاثة مجموعها 1 وتصنيفها هو الأرجح؛ ولكل حدث من نموذج الأحداث فئة صحيحة وشركة واحدة على الأقل؛ ويؤكد تشغيل نموذج الأحداث أن التوليد انتهى، فيكون المقال الخالي من الأحداث خاليًا منها فعلًا." },
  G2: { name: "الشركة الصحيحة", checks: "الشركة التي يخصها الحدث من شركات التجربة الخمس عشرة، ومذكورة في المقال، والاقتباس يخصها فعلًا: لا يُحتسب اقتباس يذكرها فقط في ترتيب أسعار أو تقرير مؤشر، أو للمقارنة." },
  G3: { name: "الاقتباس حقيقي", checks: "جملة الدليل التي يقتبسها نموذج الأحداث موجودة حرفيًا في المقال، وفيها كلمة تناسب تصنيف الحدث (مثل «رأس المال» لزيادة رأس المال)." },
  G4: { name: "رأي ثانٍ", checks: "يقارن إشارات مستقلة: طرق نموذج النبرة الثلاث لجمع أجزاء المقال، ونبرة نموذج الأحداث مقابل نبرة نموذج النبرة. الاختلاف مجرد ملاحظة تُمرَّر للمرحلة التالية؛ أما الحدث الذي تناقض أرقامه المقتبسة نبرته (تراجع الربح مع نبرة إيجابية) فيُعلَّق." },
  G5: { name: "المنطق المالي", checks: "هل اتجاه النبرة وقوتها منطقيان ماليًا. مُعطَّل في هذه التجربة (مؤجَّل)." },
  G6: { name: "الثقة", checks: "ثقة نموذج الأحداث نفسه في المقال 0.5 على الأقل (مؤقت، غير معايَر)." },
  G7: { name: "التوقيت والتكرار", checks: "وقت النشر صحيح، والمقال مربوط بأول جلسة للبورصة يمكن أن يؤثر فيها (الموعد 14:30 بتوقيت القاهرة) بلا نظر إلى المستقبل، ولم يُنشر بعد إغلاق تلك الجلسة (13:30 في رمضان)، ولا يُحتسب أي مقال أو حدث مرتين." },
  G8: { name: "سجل التدقيق", checks: "كل نتيجة تُكتب في سجل التدقيق مع رقم التشغيل." },
};

/** The news sources' own Arabic names. */
export const SOURCE_AR: Record<string, string> = { "Amwal Al Ghad": "أموال الغد", "Al Mal": "المال", Alborsa: "البورصة" };
export const sourceIn = (source: string, locale: string) => (locale === "ar" ? SOURCE_AR[source] ?? source : source);
