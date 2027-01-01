# Glossary: one name per idea

Every page, chart, tooltip, error, the guided demo, Dalil and screen-reader labels use the **App name** (English) and
**Arabic name** below. The **Technical name** is kept only inside collapsed "Technical details" sections, on the Data
page and in research documents, so the research can still be traced. The app never hides that an AI reads the news
or that it can make mistakes.

A test (`dashboard/e2e/plain-language.spec.ts`) fails if "Laya", "JAIS" or "LLM" shows outside a technical section.

## The product

| App name | Arabic name | Technical name | Meaning |
|---|---|---|---|
| Prototype | النموذج الأولي | proof of concept, POC | This version of the app: 15 companies, one study year (Aug 2021 to Jul 2022). |
| 15 companies in this prototype | 15 شركة في هذا النموذج الأولي | POC universe | The companies every model and news page uses. |
| Volatility | التذبذب | volatility, standard deviation of returns | How much a price moves up and down. Not a loss forecast. |
| Expected volatility ranking | ترتيب التذبذب المتوقع | risk ranking | The 15 companies ordered by how much each model expects their price to move over the next 20 trading days. Place 1 = largest expected moves. |
| Typical daily move | التحرك اليومي المعتاد | daily volatility (20-session standard deviation) | How far the price usually moves in one day, over the last 20 trading days. |
| Trading days | أيام التداول | sessions | EGX trading days, Sunday to Thursday. |
| Model (A to D) | النموذج (A إلى D) | ranker, Ridge regression | One of the four ways of ranking the companies. |

## The four models

| Letter | App name | Arabic name | Technical name | Learns from |
|---|---|---|---|---|
| A | Price | السعر | price model, M0 | Past prices and trading only. The reference. |
| B | Price + news tone | السعر + نبرة الأخبار | price + sentiment (Laya) | Prices plus how positive or negative the news sounds. |
| C | Price + news events | السعر + أحداث الأخبار | price + news analysis (Laya + JAIS LLM events) | Prices plus news tone and the business events found in the news. |
| D | News only | الأخبار فقط | news-only model | News tone and events, no prices. |

## Reading the news

| App name | Arabic name | Technical name | Meaning |
|---|---|---|---|
| News tone | نبرة الأخبار | sentiment, Laya | Whether an article sounds positive, negative or neutral about a company, scored by an AI model. |
| Net tone | صافي النبرة | net sentiment | Share of positive articles minus share of negative ones. |
| News events | أحداث الأخبار | LLM events, JAIS event extraction | Business events (results, deals, fines, …) that an AI language model found in approved articles. |
| AI reading of the news | قراءة الذكاء الاصطناعي للأخبار | NLP layer | Both AI steps together. AI can make mistakes; that is why quality checks exist. |
| Quality checks | فحوصات الجودة | guardrails G1–G8 | Automatic checks on every AI reading before it is used. |
| Approved / Needs review / Rejected | مقبول / يحتاج مراجعة / مرفوض | PASS / REVIEW / REJECT | The result of the quality checks. Only approved readings feed the models. |
| No news | لا أخبار | missing news | Shown as "—". Never counted as neutral. |

## Measuring the models

| App name | Arabic name | Technical name | Meaning |
|---|---|---|---|
| Top-3 ranking score | دقة ترتيب أول 3 | NDCG@3 | How well a model's top 3 match the 3 companies that really moved most, in order. 1.00 is perfect. |
| Simple rule (recent volatility) | القاعدة البسيطة (التذبذب الأخير) | naive baseline | Ranks companies by how much they moved recently. A model must beat it to be useful. |
| Random order | ترتيب عشوائي | random baseline | What a shuffled ranking would score on average. |
| Likely range (95%) | النطاق المرجّح (95%) | 95% confidence interval, block bootstrap interval | The range the true value most likely falls in. A range entirely below zero means "worse". |
| Repeated resampling | إعادة المعاينة المتكررة | bootstrap (circular block, 20-day blocks) | How the likely range is worked out: the test days are re-drawn many times. |
| Final test (unseen days) | الاختبار النهائي (أيام لم يرها النموذج) | unseen test, lockbox, final_test | 42 trading days (17 Apr to 22 Jun 2022) the models never saw while being built. |
| Development period | فترة التطوير | development / validation period | The days used to build and tune the models (27 Oct 2021 to 16 Mar 2022). |
| Trained only on the past | يتدرّب على الماضي فقط | walk-forward (purged, expanding) training | Each day the model learns only from earlier days, so it never sees the future. |
| Simple weighted model | نموذج موزون بسيط | Ridge regression (alpha 10) | Each input gets a fixed weight, so every ranking can be explained exactly. |
| Contribution points | نقاط المساهمة | Ridge contributions ×100 | How much each input raised or lowered a company's score. |
| Test against the price model's mistakes | اختبار أخطاء نموذج السعر | residual test | Do news days line up with where the price model was wrong? |
| Correction for many tests | تصحيح تعدد الاختبارات | Holm correction | Makes a result stricter when many things are tested at once, so chance finds are not reported. |
| Add-one-at-a-time test | اختبار الإضافة خطوة بخطوة | ablation | Adding inputs one by one to see which ones help. |
| Steps 0 to 6 | الخطوات 0 إلى 6 | M0 to M6 | Step 0 is prices only; steps 1 to 6 each add one more news-tone input. |
| Correlation | الارتباط | Pearson / Spearman correlation | How much two things rise and fall together, from −1 to +1. |

## Writing rules

- Say what a number means before naming the method. Put the method's real name in "Technical details".
- Keep every warning as strong as the research note: "early research", "not advice", "associations, not proof",
  "no evidence of improvement in this test period".
- Missing news is "—" or "no news", never "neutral" or 0.
