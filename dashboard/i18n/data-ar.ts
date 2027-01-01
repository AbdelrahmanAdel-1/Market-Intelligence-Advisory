/**
 * Arabic for the data tables in lib/models.ts (model names, inputs, periods). These tables are read synchronously
 * by server and client components alike, so they live here instead of messages/ar.json; TypeScript checks that
 * every English entry has an Arabic one. Terms follow docs/glossary.md.
 */
import type { ModelInfo, ModelInput, ModelKey, ModelStatus } from "@/lib/models";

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
  unseen: "أيام الاختبار الـ42 لا تحتوي إلا على نحو نافذتين مستقلتين من 20 يوم تداول، لذا تعامل مع هذه النطاقات على أنها تقريبية.",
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
