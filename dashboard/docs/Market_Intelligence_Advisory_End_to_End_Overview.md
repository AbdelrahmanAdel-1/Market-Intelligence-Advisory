Market Intelligence & Advisory

P R O J E C T O V E R V I E W · E N D - T O - E N D S Y S T E M

## From Arabic News to a Ranked EGX Portfolio

The whole Market Intelligence & Advisory project in one place: the idea, the system architecture, the rules we build by, how the components work together, and what the final results will look like.

P R O J E C T

25 November 2026

Market Intelligence & Advisory

F I N A N C I A L DATA L AY E R

Built · validation pending

DAT E

S CO P E

Whole project, end to end

N L P L AY E R

COMB I N E S

Project Summary (19 Nov) NLP Layer Report (24 Nov)

Designed · evaluation pending

## R E S E A R C H Q U E S T I ON

Can Arabic financial-news sentiment improve EGX stock selection and outperform the EGX30 benchmark?


## What We Are Building and Why

S TAT U S

We are testing one idea: what Arabic financial news says about a specific Egyptian company may carry information that prices alone do not, and that information may help pick EGX stocks that beat the EGX30 index. The project builds everything needed to test that idea honestly.

## DATA LAYER BU I LT

## NLP LAYER DES I GNED

## RESULTS PEND I NG

## WH Y A R A B I C N EWS

Egyptian companies are covered mainly by Arabic-language financial journalism. Earnings, contracts and regulatory actions are often reported before or while prices react.

## WH Y H I S TOR I CA L DATA

A fair test uses only the stocks that were actually investable at each date, with clean daily prices. Today’s index members would flatter any backtest.

## WH Y COMPANY- L E V E L N L P

One article can be good news for one company and bad news for another. Sentiment must be read per company and stamped with the trading session it can affect.

## The system in one sentence

For every rebalance date, the system reads the Arabic news about each EGX100 company, turns it into checked, company-specific signals, combines them with price-based indicators, ranks the stocks that were actually in the index on that date, and measures whether the top-ranked portfolio beats both the EGX30 and the same model built without news.

## Three components, one experiment

| COMPONENT | WHAT I T DOE S | MA I N OUT PUT | STATUS |
| --- | --- | --- | --- |
| A · Financial data engineering | Rebuilds EGX30 and EGX100 membership at | Point-in-time universe, Security | BUI LT |
|   | each review, gives every security one identity, | Master (155 securities), 128,097 price |   |
|   | and collects daily prices. | rows, 1,289 EGX30 index days |   |
| B · Arabic NLP layer | Reads each article for each affected company, | Article–company records routed | DES IGNED |
|   | extracts sentiment and event meaning, and | PASS, REVIEW or REJECT |   |
|   | checks every record before use. |   |   |
| C · Research application | Builds company features over time, ranks | Ranked lists, portfolio returns, | PROPOSED |
|   | stocks at each rebalance date, and backtests | comparison with EGX30 and quant- |   |
|   | them. | only |   |

## Three questions, measured separately

| L E V E L 1 · COR R E CT N E S S | L E V E L 2 · COV E R AGE | L E V E L 3 · U S E F U L N E S S |
| --- | --- | --- |
| Are the extracted labels right? | Is there enough news? | Does news improve ranking? |
| Measured against a locked, human- labelled gold sample of 500 article– company pairs. | Enough articles per company to build | News features must beat a quantitative-only baseline on unseen periods, and the portfolio is compared with the EGX30. |
|   | stable features over time; “no news” is |   |
|   | kept distinct from neutral news. |   |

## S U C C E S S C R I T E R I ON

News-derived features add meaningful value beyond a quantitative-only baseline on unseen data. Correct labels alone do not prove this, so usefulness is tested separately, and a clear “no” is also a valid research result.


## 0 2 · S Y S T E M A R C H I T E C T U R E

## System Architecture

Two input streams are prepared by two separate components. They meet at one point only, a shared company × trading-session key, and from there flow into ranking and backtesting. Offline evaluation sits beside the NLP layer and sets its rules once.

Figure 1. End-to-end architecture. The data layer exists; everything dashed is designed but not yet run. The two components meet only at Level 2, where news and prices share one security identity and one trading-session calendar.

## What each layer answers

| LAY E R QUE ST I ON I T ANSWE RS | OUT PUT |   | JUDGED BY |   |
| --- | --- | --- | --- | --- |
| Financial data Which stocks were investable, and at |   | Point-in-time universe and clean daily |   | Membership, gap and |
| what prices? | prices |   | price-adjustment |   |
|   |   | checks |   |   |
| Level 1 · Article What does one article say about one |   | Structured article–company record | Correctness against |   |
| company? | with route |   | human gold |   |
| Level 2 · Company What does the news flow say over |   | Company × session feature table |   | Coverage and stability |
| time? |   |   |   |   |
| Level 3 · Ranking Does news improve stock selection? |   | Ranked lists and backtested portfolios |   | Usefulness vs quant- |
|   |   |   | only and EGX30 |   |


## 0 3 · C R I T E R I A A N D LO G I C

## The Rules We Build By

Each design choice protects the final comparison from one specific way it could go wrong. The rules come from our own data work and from the research we reviewed.

## 01

Test on the past as it was

Each rebalance uses the EGX30 and EGX100 members of that review date, never today’s list.

Protects against: survivorship bias

## 03

## No look-ahead, anywhere

Each article goes to the first EGX session after publication. LLM jurors see masked company names; results are split at each model’s training cutoff.

Protects against: using information not yet available

## 05

## Tone and events are separate signals

Laya measures sentiment; Qwen extracts event, scope, direction, horizon and evidence. In Paper 1 the two readings disagreed 53.5% of the time.

Protects against: sentiment-only blind spots

## 07

## Humans anchor, LLMs scale

An LLM jury labels the corpus; a locked human gold sample measures it. No model is scored on labels it helped produce.

Protects against: grading models with their own errors

## Why these components

## 02

## One identity per security

Every price row and article is resolved to an ISIN in the Security Master; tickers and names alone are never trusted.

Protects against: joining data to the wrong company

## 04

## Sentiment belongs to a company

Every label is for an article–company pair. A rise in iron-ore prices can help a miner and hurt a steel producer in the same article.

Protects against: one label for mixed news

## 06

Dynamics are computed, not predicted

Sentiment average, trend and shock (Paper 2) are built at Level 2 from records over time; windows are tested on EGX data.

Protects against: borrowed US settings

## 08

## Gaps stay gaps

Missing prices are not filled, doubtful records are withheld rather than set to Neutral, and no news is not neutral news.

Protects against: fake data that looks real

| DEC I S I ON | WHAT WE CHOS E | WHY |
| --- | --- | --- |
| Historical universe | Reverse and forward replay of | No archive of past constituent lists exists; counts are reported as found, |
|   | official index reviews | not forced. |
| Sentiment model | Laya Multilingual (322M) | Gives class probabilities directly, so scores can be calibrated and |
|   |   | averaged over time. Challenger: an Arabic BERT. |
| Event extraction | Qwen3-8B | Reads mixed results, transactions and financing news that tone misses. |
|   |   | SILMA-9B is the main challenger (more compute); Gemma |
|   |   | underperformed. |
| Labelling method | Three-family LLM jury + 500-pair | No labelled Arabic financial news exists; research supports LLM labels |
|   | human gold sample | only when checked against humans. |
| Ranking model | Learning-to-rank (LambdaMART, | The task is ordering stocks at each date, not predicting one stock’s |
|   | ListNet) | move. |
| Benchmarks | EGX30 index and a quant-only | Separates “does it beat the market?” from “is it the news that helps?” |
|   | model |   |


## 0 4 · E N D - T O - E N D WO R K F LOW

## How the Components Work Together

The system runs in two modes. Some work happens once, offline, to build and certify the parts; the rest runs the same way every rebalance period, so every result traces back to its inputs.

## B U I LT ONC E · O F F L I N E

Rebuild the universe, identities and prices; write the Arabic codebook; label the 500-pair gold sample; run the LLM jury; audit it; confirm Laya and Qwen against challengers; calibrate the confidence threshold τ and the guardrail rules.

## R UN S E V E RY P E R I OD

New articles → target identification → Laya + Qwen → guardrails G1–G8 → Level 2 features from PASS records → learning-to- rank → rebalance the top-K portfolio → log returns against the EGX30 and the quant-only model.

## Following one article through the system

| E XAMP L E A R T I C L E · I NV E N T E D “Al-Ofoq Industries’ profits rose 20% in Q3, while sales ،ثلاثلا عبرلا يف ٪٢٠ ةبسنب تاعانصلل قفألا ةكرش حابرأ تعفترا at its competitor Delta fell.” Fictional companies; .اتلدلا ةكرش اهتسفانم تاعيبم تعجارت امنيب published Wed 4 Nov 2026, 16:10 Cairo time. |
| --- |
| # STAGE WHAT HAPP ENS EXAMP L E R E SULT |
| 1 Ingest and time-stamp Store the article, its source and a time-zone-aware Published after the close → next session, Thu 5 Nov. publication time. 2 Identify targets Find each affected company and resolve it in the Two pairs: Al-Ofoq (target) and Delta (competitor). Security Master. 3 Level 1 · Laya Score sentiment toward each target company. 0.71 / 0.22 / 0.07 → Positive for Al-Ofoq; Negative for Delta. 4 Level 1 · Qwen Extract event, affected subject, direction, horizon earnings · firm · positive · short term · verbatim and evidence. evidence. 5 Guardrail G1–G8 Check schema, target, evidence, model conflict, All gates passed; calibrated confidence 0.88 ≥ τ → financial logic, confidence, timing and duplicates. PASS 6 Level 2 · Features Add the PASS record to the company’s history; join Al-Ofoq’s average, trend, shock and event count it with same-session price features. update for 5 Nov. 7 Level 3 · Rank At the next rebalance, score every EGX100 member Al-Ofoq rises only if the news features carry of that date. weight. 8 Backtest Hold the top-K stocks until the next rebalance and Compared with the EGX30 and the quant-only record the return. portfolio. Laya scores are positive / neutral / negative. All values in this example are illustrative and were not produced by any model. Build sequence P HA S E 1 · NOW P HA S E 2 · NOW P HA S E 3 P HA S E 4 P HA S E 5 Validate data NLP inputs Certify Level 1 Guard, aggregate Answer Unverified Collect news corpus 500-pair gold sample Calibrate τ, G1–G8 Learning-to-rank memberships Schema and LLM jury and audit Level 2 features Backtest vs EGX30 Missing, invalid prices codebook and quant-only Confirm Laya, Qwen Corporate actions Mapping, timestamps |

Phases 2–4 are about eight weeks of focused NLP work once the corpus is available. The gold sample must be drawn from the final corpus so that it represents it.


## What the Final Results Look Like

S TAT U S

NO RESULTS YET

Every level produces something we can inspect, and every quality claim has a pass condition fixed before the test data are read. Values here are placeholders showing the shape of each output.

## TEMPLATES ONLY

| L E V E L 2 OU T P U T · COMPANY × S E S S I ON F E AT U R E S |   |   |   |   |   |
| --- | --- | --- | --- | --- | --- |
| S ECUR I TY | S E S S I ON | NEWS | AVG | TR END | SHOCK |
| Company A | 5 Nov | 3 | +0.41 | +0.12 | +1.8 |
| Company B | 5 Nov | 1 | −0.35 | −0.08 | −1.1 |
| Company C | 5 Nov | 0 | — | — | — |
|   |   | News = PASS articles. Plus event counts and price features. No news |   |   |   |
| stays empty, never 0. |   |   |   |   |   |

## Final results table · filled in by the backtest

| L E V E L 3 OU T P U T · R ANK E D L I S T AT A R E BA L ANC E |   |   |   |
| --- | --- | --- | --- |
| RANK | S ECUR I TY | SCOR E WI THOUT NEWS |   |
| 1 | Company A | 0.87 | 4 |
| 2 | Company D | 0.84 | 1 |
| 3 | Company E | 0.80 | 2 |

Every EGX100 member of that date is ranked; the top K form the portfolio.

| STRAT EGY ( SAME UNS E EN P E R I ODS ) ANNUAL I S ED R E TURN SHARP E RAT I O RANK I C NDCG@30 EGX30 index (benchmark) — — n/a n/a Learning-to-rank, price features only — — — — Learning-to-rank, price + news features — — — — News contribution (difference) — with CI — with CI — with CI — with CI |
| --- |

## How the NLP layer is certified before it is used

| OUT PUT | R E PORT ED ON GOLD T E ST (95% C I ) | PAS S COND I T I ON ( PROPOS ED) |
| --- | --- | --- |
| Laya sentiment | Macro-F1, Cohen’s κ, severe-flip rate | κ vs gold ≥ κ between annotators; flips ≤ 3% |
| Qwen fields | Macro-F1 or κ per field; evidence grounding | Human parity; ≥ 98% of evidence found verbatim |
| Confidence | ECE, Brier score, risk–coverage curve | ECE ≤ 0.10 after calibration |
| PASS records | Precision and coverage at τ; monthly 30-record audit | PASS precision ≥ 0.90 |

## I F N EWS ADD S VA LU E

Price + news beats price-only on unseen periods and the portfolio beats the EGX30: Arabic news improves EGX stock selection, and we can show which features drive it.

## WH AT WE H A N D OV E R AT T H E E N D

A validated point-in-time EGX dataset · a certified Arabic NLP layer with frozen model versions, codebook and guardrails · 500 gold-labelled pairs and a silver-labelled corpus · a company-level news feature set · and a backtest report that answers the research question with confidence intervals.

## I F I T DOE S NOT

A documented negative result: with a certified NLP layer and a clean universe, news as measured adds no value beyond prices. Both answers are research findings.
