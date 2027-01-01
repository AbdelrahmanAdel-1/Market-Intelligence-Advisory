MASTER TASK: finish our app in one run. First fixes, plain language, a natural Dalil, working evidence links, full English/Arabic, polished design, then a strict bug hunt. I am away and cannot answer questions.

=== STATUS ===
- Dalil redesign Steps 1 and 2 are finished and approved on feat/dalil-redesign (7d8a83d). Do not rebuild them.
- Page fitting is already done. Verify it and fix only what is left.
- This prompt replaces all earlier plans. If anything conflicts, follow this prompt.

=== HOW TO WORK ===
1. Save this full prompt to docs/master-task.md. Keep docs/master-progress.md updated after every step. After any interruption or context loss, reread both and continue.
2. Check for secrets, then push feat/dalil-redesign to GitHub as a backup. Create one new branch, feat/app-final, from it.
3. Work in order. Commit after each part and push feat/app-final as a backup. Never merge, force-push or open a PR.
4. Never start a part on a broken build.
5. Do not wait for me. Make sensible decisions and record them. If something is blocked, record it and continue with the rest.
6. Never: delete data, spend money, change the DB schema, retrain models, weaken security, or weaken/skip/delete tests. If something needs one of these, leave it and report it.
7. Do not change data, predictions or research results. If a bug affects a result, do not fix it: save the evidence, mark it URGENT in the report and continue.
8. Main rule: no AI-written text reaches the user. Every Dalil reply is a fixed text or template we wrote.
9. Keep our brand, fonts, mascot, themes and research notes. Never print or commit secrets. No Claude attribution in commits.
10. Use the fake provider for automated tests. Maximum 200 real Gemini requests in total.
11. Finish each part properly. If time or usage runs short, finish the current part, leave the app working and report honestly.

=== PART 0: FIX THESE FIRST, each with a test ===
1. Never drop part of a question silently. "Compare ABUK, COMI and EFIH" must compare ABUK and COMI and clearly say that EFIH is not available. Fixed messages:
- "EFIH is not one of the 15 companies in this prototype." / "‏EFIH ليست ضمن الشركات الـ15 في هذا النموذج الأولي."
- "EFIH and SWDY are not among the 15 companies in this prototype." / "‏EFIH وSWDY ليستا ضمن الشركات الـ15 في هذا النموذج الأولي."
Names are examples: first check that the company is really missing. Add a button "See the 15 companies" / "عرض الشركات الـ15". Take the number from the data. Apply this to every question type, both languages, and unknown models and dates. If only one valid company is left, ask for another.
2. Wherever the app describes its scope, say "15 companies in this prototype" / "15 شركة في هذا النموذج الأولي": Overview, Companies, Data and "What can Dalil do?".
3. Restore privacy information in Dalil's full notice: "Some questions are processed by Google Gemini to understand them. Do not enter personal information." Add the Arabic version. Keep the short line under the input.
4. Charts with positive and negative values keep negative on the left and positive on the right in both languages, including the "why" card. Mirror only text and layout. Time always runs left to right.
5. Old option buttons stay visible but inactive, with the chosen one marked.
6. With Dalil open at 1280 px, collapse the sidebar first. Use a single column only if space is still too small.
7. Find out why the report test failed once and passed on rerun. Fix the cause, do not just rerun it.

=== PART 1: PLAIN LANGUAGE ===
1. Find every visible technical term in pages, charts, tooltips, errors, guided demo, Dalil and screen-reader labels.
2. Create docs/glossary.md with one approved English name, Arabic name and meaning per term:
- Volatility / "التذبذب"
- Prototype / "النموذج الأولي"; model (A-D) / "النموذج"
- Laya > "News tone" / "نبرة الأخبار"
- LLM, JAIS > "News events" / "أحداث الأخبار"
- Model A > "Price" / "السعر"
- Model B > "Price + news tone" / "السعر + نبرة الأخبار"
- Model C > "Price + news events" / "السعر + أحداث الأخبار"
- Model D > "News only" / "الأخبار فقط"
- Guardrails > "Quality checks" / "فحوصات الجودة"
- NDCG@3 > "Top-3 ranking score" / "دقة ترتيب أول 3"
- Naive baseline > "Simple rule (recent volatility)" / "القاعدة البسيطة (التذبذب الأخير)"
- 95% confidence interval > "Likely range (95%)" / "النطاق المرجّح (95%)"
- Simplify Ridge, residual test, Holm, bootstrap, walk-forward, ablation and M0-M6 too.
3. Rewrite full sentences so a non-technical person understands them. Keep them true.
4. Keep real names in collapsed "Technical details" and on the Data page. Do not hide that AI reads the news or can make mistakes.
5. Add a test that fails if "Laya", "JAIS" or "LLM" appears outside technical sections.

=== PART 2: NATURAL DALIL ===
1. The local reader answers small talk without Gemini: greetings, how are you, thanks, goodbye, who are you, name meaning, who made you, are you human/ChatGPT, how do you work, compliments, laughter, ok, complaints or insults, help. Support English, Arabic, Egyptian, Arabic in English letters ("ezayak", "shokran"), repeated letters and emojis.
2. Write 3-4 short, friendly fixed replies for each in both languages. Never repeat one twice in a row. "السلام عليكم" > "وعليكم السلام". Use the first name at most once per conversation and never send it to Gemini. Say honestly that Dalil is a digital assistant and Gemini may help understand questions. Never pretend to have feelings.
   Example: "Hi Abdelrahman! I'm Dalil. Want to see which companies are expected to move the most?" / "أهلًا! أنا دليل. تحب تعرف أكتر الشركات المتوقع تذبذبها؟"
3. Greeting + question: short greeting AND the real answer. Small talk never hides a buy/sell or unsupported request.
4. Follow-ups ("why?", "and model B?", "طب والتاني؟") use the last confirmed answer when clear. Otherwise ask one specific question.
5. Unclear messages: be specific ("Which company do you mean?") or offer "a ranking, a company, or a model comparison?". After 2 in a row, show a short guide. Never repeat the same reply.
6. Small talk uses a bubble that fits its text, with no question icon, understood chips or source link, and max 3 suggestions. Typing bubble 400-600 ms. Mascot: wave for greetings, happy for thanks, confused only when unclear.
7. Dalil uses the new names but understands the old ones.
8. Test 40 small-talk messages (20 English, 20 Arabic) and 10 greeting + question messages.

=== PART 3: EVIDENCE LINKS ===
Bug: in full screen, clicking evidence opens the page behind Dalil.
1. Desktop: Dalil smoothly shrinks to the side panel (about 300 ms) while the evidence page appears beside it, with no blank flash. If already a side panel, keep it open.
2. Mobile: Dalil slides down, the page appears in full, and a small bar shows "Back to conversation" / "العودة إلى المحادثة". It covers nothing important.
3. Open the same model, date, company and language. Scroll to the exact evidence and highlight it softly for about 2 seconds. If it is missing, say so. Never highlight the wrong item.
4. "Back to conversation", browser Back and the phone back gesture restore Dalil's previous size, answer and scroll position. Keep messages, typed text, context and loading answers.
5. Links say where they go ("Open in Explainability"). Ctrl/Cmd-click opens a new tab. External news opens in a new tab. Show progress and ignore repeated clicks.
6. Move focus to the evidence and back. Respect reduced motion and Arabic direction.
7. Permanent browser tests: every evidence type, from every Dalil size, plus Back/Forward, refresh, slow and failed pages.

=== PART 4: ENGLISH AND ARABIC ===
1. English / العربية in Settings, the top bar and sign-in pages. Switching keeps the page, model, date, company, filters, sign-in and conversation. Remember it without a DB change. Keep URLs. No flash of the wrong language. First visit: Arabic if the browser is Arabic, otherwise English.
2. Use a maintained Next.js translation library. Move ALL visible text into translation files, including charts, calendar, errors, guided demo, page titles, screen-reader labels, Dalil and API text (translated by stable code). Full sentences with variables; correct Arabic plurals and gender.
3. Simple Modern Standard Arabic; Dalil can be friendlier with the same terms. Translate meaning. Keep warnings and results exactly as strong. Use official Arabic company names from our data; list uncertain ones, never invent.
4. Do not translate news headlines, excerpts, source names, tickers, emails or real technical model names. Show an "Arabic source" label in English mode.
5. 0-9 digits, same values, rounding and units. "26 May 2022" / "26 مايو 2022". Correct order for signs, percentages, ranges and arrows.
6. Real RTL with lang, dir and CSS logical properties. Mirror the sidebar, menus, tables, cards, arrows and Dalil. Do not mirror the logo, mascot, play button, number axes or time charts.
7. Dalil's header chips, side column and other interface text follow the app language. Replies, answer chips, buttons and suggestions follow the message language.
8. Tests: no missing keys, same variables, no hardcoded text, no unexpected English in Arabic mode, consistent terms, same numbers in both languages.
9. Second pass: translate each Arabic text back to English, compare with the original and fix differences. Create docs/arabic-review.md and mark uncertain or sensitive texts.

=== PART 5: DESIGN AUDIT, FIT AND POLISH ===
Use the production build, signed in, with real data.
1. Audit first. Cover every route, sign-in, settings, loading, empty and error states, and demo steps. Record problems in docs/design-audit.md with severity.
2. Widths: 360, 390, 768, 1024, 1280, 1366, 1440, 1920, 2560 px; also 1366 x 768 and zoom 125, 150, 200%. Dalil closed, side panel at min/default/max, full screen; sidebar open and collapsed.
3. Full matrix in English dark. English light at 390 and 1440. Arabic dark at 390, 1280 and 1440. Key pages in Arabic light. Dalil closed and open.
4. Automated checks: sideways scrolling, clipped or overlapping content, anything hidden behind Dalil/header/footer/launcher, double scrollbars, unequal cards, touch targets under 44 px, layout shift. Also LOOK at the screenshots yourself.
5. Pages respond to the space they really have. With Dalil open, reduce columns, redraw charts and scroll wide tables inside their area. If the page would be under 720 px, collapse the sidebar, then use an overlay. Closing Dalil restores everything.
6. One shared system for text, 4/8 px spacing, corners, borders, icons, buttons, inputs, charts, number formats, tables and states, in both directions.
7. Each page's main message is clear in 5 seconds, with one main action. Remove repetition and clutter without losing information. Consistent filters, links and errors. Keyboard use, visible focus, WCAG AA, reduced motion.
8. Fix critical, major, then minor problems in shared components first. Look again after each round, up to 3 rounds.
9. Score each page 1-10 in both languages for clarity, hierarchy, consistency, layout, responsiveness, accessibility and polish. Be strict. Target: nothing under 9, 0 critical, 0 major.

=== PART 6: BUG HUNT ===
Now act as a strict QA engineer who did not write this code. Use a fresh reviewer agent if available. Try to break the app. Run destructive, load and DB-failure tests only on a separate test copy.
1. List every page, control, endpoint, Dalil intent and journey in docs/bug-hunt.md: not tested / passed / failed.
2. Hunt:
- Every button, link, filter and form in both languages and themes, desktop and mobile
- Numbers: recalculate a broad sample from the DB and stored predictions with separate code; compare with API, pages, charts, tooltips and Dalil
- Research logic: future data, wrong model/date, mixed periods, missing days shown as zero
- State: fast switching, refresh, Back/Forward, two tabs, old or invalid URLs, expired session
- Dalil: long chats, repeated messages, mixed languages, typos, silently dropped parts, buy/sell tricks, injection, limits, Gemini unavailable
- Input: empty, very long, HTML, emojis, unknown companies, dates outside the study
- Failures: API, DB or network down, slow or incomplete responses, wrong environment values
- Security: endpoints without sign-in, other users' data, secrets in browser/logs/git history, unsafe HTML, vulnerable packages
- Console errors, memory growth, slow pages, accessibility
- Setup: follow the README in a clean copy
- Code: unhandled errors, race conditions, stale cache, dead code
- Random-click test for 15 minutes
3. Reproduce each bug and record steps, expected, actual, severity and cause.
4. Fix critical, major, then minor. For each: failing test, real fix, passing test. Look for the same mistake elsewhere.
5. Hunt again until a complete round finds no new critical or major bug, max 4 rounds.

=== PART 7: FINAL CHECK ===
1. Run typecheck, lint, production build, all tests and Dalil's evaluation. Run browser tests 3 times to find unstable ones.
2. Run the guided demo in both languages, with Dalil closed and open.
3. Confirm no research result or displayed value changed unexpectedly.
4. Update the README and docs. Create docs/next-steps.md: remaining work before the demo, and ideas for semester 2 (longer test on later years, more companies, daily updates, saved chat history).
5. Push feat/app-final. Leave the DB, API and production app running.

=== FINAL REPORT (save to docs/master-report.md, and print a version under 50 lines) ===
- URGENT items first
- Status of parts 0-7: done / partial / blocked
- Dalil conversation and evidence results, with every failure
- Translation count and uncertain terms
- Design scores before/after, in both languages
- Bugs found / fixed / remaining, and the 10 most important
- What was NOT tested, and why
- Decisions I should review, test results, commits, and how to run the app
- Screenshot folder outside git: main pages in both languages, Dalil in all sizes, evidence flow, and sample chats
Be honest. Do not claim the app is perfect or bug-free. State only what you checked.
