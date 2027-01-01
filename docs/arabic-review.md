# Arabic review (Part 4, item 9)

How this was checked: each Arabic text was translated back into English, word for word, and compared with the
English source for meaning, strength and numbers. Differences were fixed in `dashboard/messages/ar.json`,
`dashboard/i18n/data-ar.ts` or Dalil's interface table (`components/dalil/dalil.tsx`, `context-chips.tsx`,
`suggestions.ts`). Automated checks (`e2e/i18n.spec.ts`) cover what a machine can check: same keys, same
variables, same numbers, 0-9 digits, one Arabic term per idea.

Scope: 389 message keys, the model / period / industry tables, and Dalil's interface strings. Page body text that is
still English (see docs/master-progress.md, 4.2) was not reviewed because it is not translated yet.

Status: reviewed by the developer (an AI assistant), **not by a native Arabic-speaking reviewer**. A native reader
should check the texts marked ⚠ before the demo.

## Fixed after back-translation

| Key | Arabic before | Back-translation | Problem | Fix |
|---|---|---|---|---|
| meta.title, shell.home, footer.product | ذكاء السوق والاستشارات | "Market intelligence and consulting" | brand name translated, and "Advisory" drifted to "consulting" | brand kept in Latin letters: Market Intelligence & Advisory |
| palette.remove | احذف {ticker} من {list} | "Delete X from list" | "delete" is stronger than "remove" (nothing is deleted from data) | أزل {ticker} من {list} |
| table.daily | التحرك اليومي المعتاد | "typical daily move" | the English header says "Daily volatility" | التذبذب اليومي |
| nav.quality | فحوص الجودة | "quality checks" | a second spelling of the glossary term فحوصات الجودة | فحوصات الجودة everywhere (test) |

## Sensitive texts (warnings and results): strength compared

| Key | English | Arabic | Back-translation | Same strength? |
|---|---|---|---|---|
| tour.steps.1.text | … it is not a buy or sell signal. | … وهي ليست إشارة شراء أو بيع. | "… and it is not a buy or sell signal." | yes |
| tour.steps.5.text | The verdict: no evidence of improvement in this test period. | النتيجة: لا دليل على تحسّن في فترة الاختبار هذه. | "The result: no evidence of improvement in this test period." | yes ("verdict" → "result"; same claim) |
| tour.steps.6.text | enough to demonstrate the method, not to prove a result | يكفي ذلك لعرض المنهج، لا لإثبات نتيجة | "enough to show the method, not to prove a result" | yes |
| pages.rankings.description | … not a forecast of losses. | … وليست توقعًا للخسارة. | "… and it is not a forecast of loss." | yes |
| pages.quality.description | Can the AI reading of the news be trusted? … | هل يمكن الوثوق بقراءة الذكاء الاصطناعي للأخبار؟ … | same | yes; the AI is still named |
| TEXT_AR.noEvidence | no evidence of improvement in this test period | لا دليل على تحسّن في فترة الاختبار هذه | same | yes |
| TEXT_AR.unseen | … treat these intervals as approximate. | … تعامل مع هذه النطاقات على أنها تقريبية. | "… treat these ranges as approximate." | yes |
| provenance.illustrative | Illustrative — pending backtest | توضيحي — بانتظار الاختبار التاريخي | "Illustrative — awaiting the historical test" | yes |
| provenance.mixed | Real, partly illustrative | حقيقية، وجزء منها توضيحي | "Real, and part of it illustrative" | yes |
| context.early / STATUS_LABEL_AR.tested | Early research | بحث مبكر | "early research" | yes |
| auth.err.wrong | Wrong email or password. | البريد الإلكتروني أو كلمة المرور غير صحيحة. | "The email or password is incorrect." | yes; still does not say which |
| auth.down | Sign-in is unavailable: the database is not reachable … | تسجيل الدخول غير متاح: تعذّر الوصول إلى قاعدة البيانات … | same, commands unchanged | yes |

## Meaning translated, not word for word (intended)

| Key | English | Arabic | Note |
|---|---|---|---|
| pages.data.title | Data & universe | البيانات والشركات المشمولة | "universe" would not be understood; "the companies included" says what it is |
| auth.hero1/2 | Which stocks were expected to move most / and why. | أيّ الأسهم كان متوقعًا أن تتحرك أكثر / ولماذا. | same two-line split |
| tour.steps.4.text | … all scored on the same 42 unseen days. | … على أيام الاختبار الـ42 نفسها التي لم يرها أي نموذج. | "unseen" spelled out as "that no model saw" |
| pages.value.description | … that past prices do not already? | … لا تخبرنا به الأسعار السابقة أصلًا؟ | "already" → أصلًا |
| locale.hint | — | تتغير كلمات التطبيق؛ وتبقى البيانات والأرقام وعناوين الأخبار ورموز الشركات كما هي. | explains what does not change |

## Plurals and gender

- Counts use ICU plurals with all six Arabic forms (zero, one, two, few, many, other): `context.modelDays`,
  `context.period`, `context.onlyDays`, `newsCell.articles`, `overview.aboveSome`. Every form keeps the digit
  («1 مقال», «2 مقال», «3 مقالات», «11 مقالًا») instead of number words (مقال واحد، مقالان), so the same numbers show in
  both languages (a test checks this). ⚠ A native reader may prefer number words for 1 and 2 in running text.
- Dalil's month count in code: 3-10 → «n أيام», otherwise «n يوم».
- "15 companies" is written الشركات الـ15 (definite, avoids the number-noun agreement problem with a variable).
- Imperatives address the user in the masculine singular (اختر، أدخل، سجّل), the usual neutral form in Arabic interfaces. ⚠
  A native reviewer may prefer a neutral plural or a noun form.

## Company names

Arabic names come only from our data (`/v1/poc-companies`, `name_ar`); none were invented. Shown in Arabic mode on the
company page header, Dalil's company list and the search.

| Ticker | English | Arabic in our data | Note |
|---|---|---|---|
| ABUK | Abu Qir Fertilizers | ابوقير للاسمدة والصناعات الكيماوية | |
| ASCM | ASCOM for Mining | اسيك للتعدين - اسكوم | |
| COMI | Commercial International Bank | البنك التجاري الدولي -مصر (سى اى بى ) | ⚠ spacing and brackets as stored |
| EAST | Eastern Company | الشرقية - ايسترن كومباني | |
| EGAL | Egypt Aluminium | مصر للالومنيوم | |
| ETEL | Telecom Egypt | المصرية للاتصالات | |
| GBCO | GB Auto | جى بى كوربوريشن | ⚠ Arabic is "GB Corporation", English is "GB Auto" (company renamed) |
| HRHO | EFG Hermes | مجموعة اي اف جي القابضة | ⚠ Arabic is "EFG Holding", English is "EFG Hermes" |
| ISPH | Ibn Sina Pharma | ابن سينا فارما | |
| MASR | Madinet Masr | مدينة مصر للاسكان والتعمير | |
| PHAR | EIPICO | المصرية الدولية للصناعات الدوائية - ايبيكو | |
| PHDC | Palm Hills Developments | بالم هيلز للتعمير | |
| SKPC | Sidi Kerir Petrochemicals | سيدى كرير للبتروكيماويات - سيدبك | |
| SUGR | Delta Sugar | — (none stored) | ⚠ Arabic mode shows the English name; not invented |
| SWDY | Elsewedy Electric | السويدى اليكتريك | |

The stored names use ى for ي and omit hamzas (ابوقير، للاسمدة). They were left as stored; correcting them would change data.

## Industries

Translated by stable value in `i18n/data-ar.ts` (Fertilizers → الأسمدة, Investment banking → بنوك الاستثمار, …).
Unknown values stay as the API sends them. ⚠ "Food (sugar)" → الأغذية (السكر).

## Uncertain or left for a native reviewer ⚠

- Dalil welcome card "Why is X ranked first?" → لماذا جاءت X في المركز الأول؟ (feminine verb for a company; correct for
  شركة, reads oddly for a ticker alone).
- Week-day short forms in Dalil's calendar (أحد، إثن، ثلا، أرب، خمي، جمع، سبت) are abbreviations chosen for width.
- tour.stepSr / tour.header use "الخطوة {n} من {total}"; fine for 1-10.
- Terms still in Latin letters by design: model letters A-D, tickers, EGX30/EGX100, ISIN, Ctrl K, Google.
