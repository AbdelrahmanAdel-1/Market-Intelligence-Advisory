"""The fixed glossary: terms used in the app, explained in the app's own words. Nothing here is generated."""
from __future__ import annotations

# key: (English name, Arabic name, English meaning, Arabic meaning, page that uses it)
TERMS: dict[str, tuple[str, str, str, str, str]] = {
    "volatility_ranking": (
        "Volatility ranking", "ترتيب التذبذب",
        "Each model places the 15 companies by how much their prices are expected to move, up or down, over the next 20 sessions. Place 1 is the largest expected move. It is not a forecast of gains or losses.",
        "يرتب كل نموذج الشركات الخمس عشرة حسب حجم التحرك المتوقع في أسعارها، صعودًا أو هبوطًا، خلال الجلسات العشرين التالية. المركز 1 هو أكبر تحرك متوقع. وهو ليس توقعًا للربح أو الخسارة.",
        "/risk-ranking"),
    "volatility_group": (
        "Volatility group", "مجموعة التذبذب",
        "The ranking split into three groups of five: High (places 1 to 5), Medium (6 to 10) and Low (11 to 15).",
        "تقسيم الترتيب إلى ثلاث مجموعات من خمس شركات: مرتفع (المراكز 1 إلى 5)، ومتوسط (6 إلى 10)، ومنخفض (11 إلى 15).",
        "/risk-ranking"),
    "prediction_day": (
        "Prediction day", "يوم التنبؤ",
        "A session after whose close a model ranked the companies. Model A has 183 prediction days; models B, C and D have 141.",
        "جلسة رتّب النموذج الشركات بعد إغلاقها. للنموذج A 183 يوم تنبؤ، وللنماذج B وC وD 141 يومًا.",
        "/risk-ranking"),
    "actual_rank": (
        "Actual rank (what happened next)", "الترتيب الفعلي (ما حدث بعد ذلك)",
        "The company's place by the volatility it really had over the 20 sessions after the prediction day. It was known only 20 sessions later; the model never saw it.",
        "مركز الشركة حسب التذبذب الذي حدث فعلًا خلال الجلسات العشرين التالية ليوم التنبؤ. لم يُعرف إلا بعد 20 جلسة، ولم يره النموذج.",
        "/risk-ranking"),
    "rank_error": (
        "Rank error", "خطأ الترتيب",
        "How many places the predicted rank was from the actual rank.",
        "عدد المراكز بين الترتيب المتوقع والترتيب الفعلي.",
        "/risk-ranking/heatmap"),
    "ndcg3": (
        "Top-3 ranking score", "درجة ترتيب أول ثلاث شركات",
        "How well the 3 companies ranked most volatile match the 3 that really moved most, in the right order. 1.00 is perfect; random order scores about 0.35.",
        "مدى تطابق الشركات الثلاث الأعلى ترتيبًا في التذبذب مع الشركات الثلاث التي تحركت فعلًا أكثر، وبالترتيب الصحيح. القيمة 1.00 مثالية، والترتيب العشوائي يحقق نحو 0.35.",
        "/model-comparison"),
    "naive_baseline": (
        "Simple rule (recent volatility)", "القاعدة البسيطة (التذبذب الأخير)",
        "A reference, not a model: it ranks the companies by their volatility over the last 20 trading days. A model is only useful if it beats it.",
        "مرجع وليس نموذجًا: يرتب الشركات حسب تذبذبها خلال الجلسات العشرين الأخيرة. ولا يكون النموذج مفيدًا إلا إذا تفوق عليه.",
        "/model-comparison"),
    "random_order": (
        "Random order", "الترتيب العشوائي",
        "The score a ranking would get on average by chance, shown as the lowest reference.",
        "الدرجة التي يحققها ترتيب عشوائي في المتوسط، وتُعرض كأدنى مرجع.",
        "/model-comparison"),
    "unseen_test": (
        "Unseen test period", "فترة الاختبار غير المرئية",
        "17 Apr 2022 to 22 Jun 2022, 42 prediction days the models were never tuned on. 42 days contain only about 2 independent 20-session windows, so treat results as approximate.",
        "من 17 أبريل 2022 إلى 22 يونيو 2022، أي 42 يوم تنبؤ لم تُضبط عليها النماذج. تحتوي الأيام الاثنان والأربعون على نافذتين مستقلتين تقريبًا من 20 جلسة، لذا تُعامل النتائج كتقديرية.",
        "/model-comparison"),
    "development_period": (
        "Development period", "فترة التطوير",
        "27 Oct 2021 to 16 Mar 2022, 99 prediction days used while building the models.",
        "من 27 أكتوبر 2021 إلى 16 مارس 2022، أي 99 يوم تنبؤ استُخدمت أثناء بناء النماذج.",
        "/model-comparison"),
    "walk_forward": (
        "Trained only on the past", "يتدرّب على الماضي فقط",
        "Each model is refitted only on data before the day it ranks, with a gap so no future price leaks in.",
        "يُعاد ضبط كل نموذج على البيانات السابقة لليوم الذي يرتبه فقط، مع فاصل زمني حتى لا تتسرب أي أسعار مستقبلية.",
        "/model-comparison"),
    "ridge": (
        "Ridge model", "نموذج Ridge",
        "The four models are linear (Ridge), so each score is exactly the sum of its inputs' contributions.",
        "النماذج الأربعة خطية (Ridge)، لذا فإن كل درجة تساوي تمامًا مجموع مساهمات مدخلاتها.",
        "/explainability"),
    "contribution_points": (
        "Contribution (points)", "المساهمة (بالنقاط)",
        "How much one input added to or took off a company's volatility score, compared with the day's average company. Points are the score times 100.",
        "مقدار ما أضافه مدخل واحد إلى درجة تذبذب الشركة أو خصمه منها، مقارنة بمتوسط الشركات في ذلك اليوم. النقاط هي الدرجة مضروبة في 100.",
        "/explainability"),
    "refit": (
        "Refit", "إعادة الضبط",
        "The model was fitted again between two dates, so its weights can change. Dalil and the Explainability page separate changed inputs from changed weights.",
        "أُعيد ضبط النموذج بين تاريخين، لذا قد تتغير أوزانه. يفصل دليل وصفحة التفسير بين تغير المدخلات وتغير الأوزان.",
        "/explainability"),
    "early_research": (
        "Early research", "بحث مبكر",
        "Models B, C and D use news inputs and are early research: tested on one period only.",
        "النماذج B وC وD تستخدم مدخلات الأخبار وهي بحث مبكر: اختُبرت على فترة واحدة فقط.",
        "/model-comparison"),
    "laya_sentiment": (
        "News tone", "نبرة الأخبار",
        "An AI model reads each Arabic article and gives the probability that it sounds positive, neutral or negative. AI can make mistakes.",
        "يقرأ نموذج ذكاء اصطناعي كل مقال عربي ويعطي احتمال أن تكون نبرته إيجابية أو محايدة أو سلبية. قد يخطئ الذكاء الاصطناعي.",
        "/news-analysis"),
    "net_tone": (
        "Net tone", "صافي النبرة",
        "The positive probability minus the negative probability, from -1 to +1. A dash means no news, not neutral.",
        "احتمال الإيجابية ناقص احتمال السلبية، من -1 إلى +1. الشرطة تعني عدم وجود أخبار، لا الحياد.",
        "/news-analysis"),
    "jais_events": (
        "News events", "أحداث الأخبار",
        "Business events an AI language model found in articles that passed the quality checks, such as an announced deal.",
        "أحداث أعمال وجدها نموذج لغوي للذكاء الاصطناعي في المقالات التي اجتازت فحوص الجودة، مثل صفقة معلنة.",
        "/news-analysis"),
    "guardrails": (
        "Quality checks", "فحوص الجودة",
        "Eight automatic checks on every article's news tone and events. Approved articles feed the models; articles that need review are held and never used.",
        "ثمانية فحوص تلقائية على نبرة كل مقال وأحداثه. السجلات المقبولة تغذي النماذج، وسجلات المراجعة تُحجز ولا تُستخدم.",
        "/nlp-quality"),
    "models": (
        "Models A, B, C and D", "النماذج A وB وC وD",
        "A: price; B: price + news tone; C: price + news events; D: news only. B, C and D are early research.",
        "A: السعر؛ B: السعر + نبرة الأخبار؛ C: السعر + أحداث الأخبار؛ D: الأخبار فقط. النماذج B وC وD بحث مبكر.",
        "/model-comparison"),
}
