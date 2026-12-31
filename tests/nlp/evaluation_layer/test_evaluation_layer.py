"""Evaluation & Guardrail Layer (Direct-only PoC): the consolidated test suite.

Sections (one class each): G1-G8, Decision Engine, Record Integration, Level 2 Eligibility, Production Safety and
Isolation. Inputs are synthetic and built here or in el_helpers.py; the G2 alias reference used by file runs is the
TEST fixture fixtures/g2_mention_reference_TEST.csv. Nothing here depends on a research workspace or a database.
"""

import csv
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from el_helpers import (
    ALIAS_CSV,
    ALIASES,
    CID,
    EVIDENCE,
    JAIS,
    NO_EVENT,
    TE,
    TEXT,
    ScriptedProvider,
    jais_envelope,
    make_article,
    make_company,
    make_event,
    make_laya,
    packets_for,
    run_loop,
    with_universe,
    without_evidence_attribution,
    without_mention_check,
)

from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.audit import AuditLogger, redact
from egx_mi.nlp.evaluation_layer.company_identifiers import AliasRow, CompanyResolver
from egx_mi.nlp.evaluation_layer.company_mentions import (
    MentionAlias,
    MentionMatcher,
    fold,
)
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config, validate_config
from egx_mi.nlp.evaluation_layer.contracts import SCHEMA_VERSION, Decision
from egx_mi.nlp.evaluation_layer.correction import (
    CorrectionResponse,
    CrossModelCorrection,
    ExternalQueueCorrectionProvider,
    ProviderRegistry,
    UnsupportedCorrectionProvider,
)
from egx_mi.nlp.evaluation_layer.error_analysis import (
    analyze_article,
    analyze_report,
    correction_failure_patterns,
    detect_patterns,
)
from egx_mi.nlp.evaluation_layer.evidence import match_evidence
from egx_mi.nlp.evaluation_layer.feedback import validate_feedback_packet
from egx_mi.nlp.evaluation_layer.feedback_repository import (
    InMemoryFeedbackRepository,
    JsonlFeedbackRepository,
    SyntheticRecordRefused,
)
from egx_mi.nlp.evaluation_layer.financial_logic import (
    AMBIGUOUS,
    CONSISTENT,
    CONTRADICTION,
    NOT_APPLICABLE,
    RULES,
)
from egx_mi.nlp.evaluation_layer.financial_logic import evaluate_financial_logic as fl
from egx_mi.nlp.evaluation_layer.metrics import (
    classification_report,
    expected_calibration_error,
    label_based_metrics,
    label_free_metrics,
    ratio,
)
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.reliability import (
    entropy,
    jensen_shannon,
    laya_diagnostics,
    normalized_entropy,
    top2_margin,
    validate_laya_record,
)
from egx_mi.nlp.evaluation_layer.reporting import write_reports
from egx_mi.nlp.evaluation_layer.routing import route_article, route_batch, route_unit
from egx_mi.nlp.evaluation_layer.run import (
    RUN_OUTPUT_FILES,
    OutputDirectoryInUse,
    evaluate_files,
    load_aliases,
    main,
)
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

# -------------------------------------------------------------------------------------------------------------------
# Shared helpers and fixtures
# -------------------------------------------------------------------------------------------------------------------

GB = "EGXCO_EGS673T1C012"
NEWCO = "EGXCO_EGS11111A011"
GAP = date(2022, 7, 12)            # weekday without an observed session: unverified, never a holiday


def codes(rep, g=None):
    return {e.code for e in rep.errors if g is None or e.guardrail == g}


def res(rep, g):
    return next(r for r in rep.results if r.guardrail == g)


def run(cfg, ctx, packets, **extra):
    return evaluate_packets(packets, cfg, {**ctx, **extra})


def _sessions(start, end, skip=()):
    """Sunday-Thursday sessions between two dates, minus the given closed days."""
    d, out = start, []
    while d <= end:
        if d.weekday() in (6, 0, 1, 2, 3) and d not in skip:
            out.append(d)
        d += timedelta(days=1)
    return out


@pytest.fixture
def resolver():
    """Company Master resolver: current and historical tickers, names, and one alias shared by two companies."""
    rows = [AliasRow(CID, "ticker", "ABUK"), AliasRow(CID, "reuters_ticker", "ABUK.CA"),
            AliasRow(CID, "name_en", "Abu Qir Fertilizers"), AliasRow(CID, "name_ar", "ابوقير للاسمدة"),
            AliasRow(GB, "ticker", "AUTO", None, date(2022, 9, 30)),      # historical ticker
            AliasRow(GB, "ticker", "GBCO", date(2022, 10, 1), None),
            AliasRow(NEWCO, "ticker", "NEWC", date(2023, 1, 1), None),
            AliasRow("EGXCO_EGS00000X001", "news_alias", "الشركة القابضة"),
            AliasRow("EGXCO_EGS00000Y002", "news_alias", "الشركة القابضة"),   # same alias, two companies
            AliasRow("EGXCO_EGS00000X001", "ticker", "HOLD", None, None),
            AliasRow("EGXCO_EGS00000Y002", "ticker", "HOLD", None, None)]
    return CompanyResolver({CID, GB, NEWCO, "EGXCO_EGS00000X001", "EGXCO_EGS00000Y002"}, rows, source="test")

def status(rep, g):
    return next(r.status.value for r in rep.results if r.guardrail == g)

def make_dt(s):
    from datetime import datetime
    return datetime.fromisoformat(s)

def _rep(cfg, ctx, resolver, company_id, candidates):
    art = make_article(company_ids=candidates)
    return evaluate_packets(packets_for(company=make_company(company_id=company_id), article=art), cfg,
                            {**ctx, "company_resolver": resolver})[0]

EVIDENCE2 = "عن العام المالي 2020-2021 بواقع كوبون 1.2 جنيه للسهم"

def g2_rep(cfg, ctx, resolver, cid, cands, **extra):
    art = make_article(company_ids=cands)
    return run(cfg, ctx, packets_for(company=make_company(company_id=cid), article=art),
               company_resolver=resolver, **extra)[0]

def agreeing_laya(label="positive"):
    p = {"positive": (0.7, 0.1, 0.2), "negative": (0.1, 0.7, 0.2), "neutral": (0.1, 0.2, 0.7)}[label]
    probs = dict(zip(("sentiment_positive_probability", "sentiment_negative_probability",
                      "sentiment_neutral_probability"), p))
    m = lambda name: {**probs, "predicted_sentiment": label, "aggregation_method": name}
    votes = {"positive": 0, "negative": 0, "neutral": 0}
    votes[label] = 1
    return make_laya(*p, predicted_sentiment=label, aggregation_method="token_count_weighted_mean", chunk_count=1,
                     methods_agree=True, aggregation_results={
                         "equal_weighted_mean": m("equal_weighted_mean"),
                         "token_count_weighted_mean": m("token_count_weighted_mean"),
                         "majority_vote": {**{k: float(v) for k, v in zip(probs, [votes["positive"], votes["negative"],
                                                                                 votes["neutral"]])},
                                           "predicted_sentiment": label, "aggregation_method": "majority_vote",
                                           "vote_counts": votes}})

def disagreeing_laya():
    return full_laya()

def sub(rep):
    return res(rep, "G4").details["subchecks"]

HOLIDAY = date(2023, 1, 26)        # verified (supplied) official holiday

@pytest.fixture
def cal_holiday():
    s = _sessions(date(2022, 6, 1), date(2023, 8, 31), skip={GAP, HOLIDAY})
    return TradingCalendar(s, holidays=[HOLIDAY], source="synthetic")

def g7(cfg, ctx, cal_holiday, published_at, etd, cutoff="2023-08-31T14:30:00+02:00", **art):
    a = make_article(published_at=published_at, effective_trade_date=etd, **art)
    extra = {"trading_calendar": cal_holiday}
    if cutoff:
        extra["decision_cutoff"] = datetime.fromisoformat(cutoff)
    rep = run(cfg, ctx, packets_for(article=a), **extra)[0]
    return rep, res(rep, "G7")

A2 = {"model_name": "qwen3.5:9b-q4_K_M", "architecture_id": "qwen_independent_p7", "prompt_version": "P7"}

H3 = {"model_name": "qwen3.5:9b-q4_K_M", "architecture_id": "h3_hybrid_gemma_review", "architecture_version": "1"}

OTHER_VERSIONS = {"model_name": "other-llm", "architecture_id": "any_future_extractor", "architecture_version": "9.9"}

FIX = Path(__file__).parent / "fixtures" / "g2_mention_reference_TEST.csv"

T = {"EAST": "EGXCO_EGS37091C013", "ABUK": "EGXCO_EGS38191C010", "SWDY": "EGXCO_EGS3G0Z1C014",
     "GBCO": "EGXCO_EGS673T1C012", "ASCM": "EGXCO_EGS10001C013", "MASR": "EGXCO_EGS65571C019",
     "HRHO": "EGXCO_EGS69101C011", "COMI": "EGXCO_EGS60121C018", "EGAL": "EGXCO_EGS3E181C010",
     "ISPH": "EGXCO_EGS512O1C012", "SKPC": "EGXCO_EGS380S1C017", "PHAR": "EGXCO_EGS38081C013",
     "ETEL": "EGXCO_EGS48031C016", "PHDC": "EGXCO_EGS655L1C012"}

D22 = date(2022, 1, 10)

@pytest.fixture(scope="module")
def ref():
    return MentionMatcher.from_csv(FIX)

SCENARIOS = [   # id, ticker, text, date, expected grounded   (controlled G2 scenarios)
    ("N1", "EAST", "تعد الشركة من أكبر المصدرين في Middle East وأفريقيا.", D22, False),
    ("N1b", "EAST", "مؤتمر MIDDLE EAST للطاقة يبدأ غدا في القاهرة.", D22, False),
    ("T03", "EAST", "ارتفع سهم EAST بنسبة 2% في البورصة اليوم.", D22, True),
    ("T06", "EAST", "ارتفعت أرباح مصر للألومنيوم خلال الربع الأول.", D22, False),
    ("T07", "ABUK", "بدء تحويل قطار أبو قير إلى مترو في الإسكندرية.", D22, False),
    ("T08", "SWDY", "السويدي كابيتال تطلق شركة للتمويل الاستهلاكي.", D22, False),
    ("T09b", "GBCO", "افتتاح معرض AUTO SHOW للسيارات الشهر المقبل.", D22, False),
    ("T10", "ASCM", "ارتفع سهم أوراسكوم للتنمية مصر بنسبة 3%.", D22, False),
    ("T11", "MASR", "أعلنت مدينة مصر للإسكان والتعمير عن مشروع جديد.", D22, False),      # validity overlay
    ("T12", "MASR", "أعلنت مدينة نصر للإسكان والتعمير عن مشروع جديد.", D22, True),
    ("T12b", "MASR", "أعلنت مدينة نصر للإسكان والتعمير عن مشروع جديد.", date(2024, 1, 10), False),
    ("T13b", "MASR", "افتتاح مستشفى جديد في حي مدينة نصر.", D22, False),
    ("T14", "HRHO", "المجموعة المالية هيرميس للحلول التمويلية توقع عقد تأجير.", D22, False),
    ("T14b", "COMI", "تصدرت التجاري الدولي للسمسرة تعاملات البورصة.", D22, False),
    ("T16", "EGAL", "ارتفع سهم الألومنيوم العربية بنسبة 4%.", D22, False),
    ("T17", "EAST", "حققت الشرقية – ايسترن كومباني أرباحا قياسية.", D22, True),
    ("T18", "SKPC", "سيدبك تتعاون مع ران جاس.", D22, True),
    ("T18c", "COMI", "أعلن CIB عن نتائج الربع الثالث.", D22, True),
    ("T19", "ETEL", "قدمت الحكومة دعما للمصرية للاتصالات.", D22, True),
    ("T20", "PHAR", "تعاقد مع شركة pharmdule morimatsu لبناء المصنع.", D22, False),
    ("T21", "ISPH", "افتتاح مستشفى ابن سينا التخصصي.", D22, False),
    # post-evaluation refinements R1-R4
    ("R1", "HRHO", "واصلت شهادة إيداع شركة هيرميس ارتفاعها في لندن.", D22, True),
    ("R1n", "HRHO", "قال رئيس قطاع البحوث في هيرميس إن السوق سيتراجع.", D22, False),
    ("R2", "MASR", "تراجع سهم حق اكتتاب شركة مدينة نصر بنسبة 6%.", D22, True),
    ("R2n", "MASR", "افتتاح فرع جديد في مدينة نصر.", D22, False),
    ("R3", "GBCO", "قالت شركة جي بي غبور وكلاء هيونداي إنها ستورد 280 سيارة.", D22, True),
    ("R3n", "GBCO", "قالت عائلة غبور إنها ستستثمر في قطاع جديد.", D22, False),
    ("R4", "COMI", "تصدرت التجاري الدولي للسمسرة السوق. واحتلت شركة التجاري الدولي المركز الأول.", D22, False),
    ("R4ok", "COMI", "ارتفع سهم البنك التجاري الدولي. وتصدرت التجاري الدولي للسمسرة السوق.", D22, True),
]

def _no_alias_col(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("company_id,name\nX,abc\n", encoding="utf-8")
    return p

def _decisions(reps):
    return [(r.company_id, r.decision.value, sorted(codes(r))) for r in reps]

GAP_JUN30 = date(2022, 6, 30)            # Thursday without an observed session (not a declared holiday)

@pytest.fixture
def cal_jun():
    d, s = date(2022, 6, 1), []
    while d <= date(2022, 7, 31):
        if d.weekday() in (6, 0, 1, 2, 3) and d != GAP_JUN30:
            s.append(d)
        d += timedelta(days=1)
    return TradingCalendar(s, source="synthetic")

def _inputs(tmp_path):
    a, e = tmp_path / "a.jsonl", tmp_path / "e.jsonl"
    a.write_text(json.dumps(make_article(), ensure_ascii=False) + "\n", encoding="utf-8")
    e.write_text(json.dumps({"article_id": "17407", "output": {"events": [make_event()]}}, ensure_ascii=False) + "\n",
                 encoding="utf-8")
    return a, e

UNCOVERED_CID = "EGXCO_EGS3E181C010"          # a real-format ID that the in-memory reference does not cover

def wj(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return path

def inputs(tmp_path, articles=None, events=None):
    a = wj(tmp_path / "a.jsonl", articles or [make_article()])
    e = wj(tmp_path / "e.jsonl", [{"article_id": "17407", "output": {"events": events or [make_event()]}}])
    return a, e

EID = [date(2022, 5, d) for d in range(1, 6)]           # Labour Day + Eid al-Fitr 2022 (verified EGX holiday)

RAMADAN = [{"from": "2022-04-03", "to": "2022-04-28", "open": "10:00", "close": "13:30", "provisional": False},
           {"from": None, "to": None, "open": "10:00", "close": "14:30", "provisional": True}]

ART = ("أعلنت الشركة القابضة عن نتائج أعمالها السنوية. وقالت الإدارة إن صافي الربح ارتفع إلى 120 مليون جنيه "
       "خلال العام المالي. كما وافق مجلس الإدارة على توزيع كوبون نقدي بقيمة 0.5 جنيه للسهم.")

P1 = "وقالت الإدارة إن صافي الربح ارتفع إلى 120 مليون جنيه خلال العام المالي."

P2 = "كما وافق مجلس الإدارة على توزيع كوبون نقدي بقيمة 0.5 جنيه للسهم."

P0 = "أعلنت الشركة القابضة عن نتائج أعمالها السنوية"           # not adjacent to P2

NEAR = "وذكرت الإدارة إن صافي الربح ارتفع إلى 120 مليون جنيه خلال العام المالي."   # one lead-in verb changed

def full_laya(**kw):
    tok = {"sentiment_positive_probability": 0.6, "sentiment_negative_probability": 0.3,
           "sentiment_neutral_probability": 0.1, "predicted_sentiment": "positive",
           "aggregation_method": "token_count_weighted_mean"}
    r = make_laya(0.6, 0.3, 0.1, aggregation_method="token_count_weighted_mean", chunk_count=2, methods_agree=False,
                  aggregation_results={
                      "equal_weighted_mean": {**tok, "sentiment_positive_probability": 0.5,
                                              "sentiment_negative_probability": 0.4,
                                              "aggregation_method": "equal_weighted_mean"},
                      "token_count_weighted_mean": tok,
                      "majority_vote": {"sentiment_positive_probability": 0.5, "sentiment_negative_probability": 0.5,
                                        "sentiment_neutral_probability": 0.0, "predicted_sentiment": "negative",
                                        "aggregation_method": "majority_vote",
                                        "vote_counts": {"positive": 1, "negative": 1, "neutral": 0}}})
    r.update(kw)
    return r

PROFIT_UP = "ارتفع صافي أرباح الشركة بنسبة 20% خلال الربع الأول"

PROFIT_DOWN = "تراجعت أرباح الشركة بنسبة 15% خلال الربع الأول"

LOSS_UP = "ارتفاع خسائر الشركة خلال العام المالي"

LOSS_DOWN = "تراجع خسائر الشركة خلال العام المالي"

BASES = [PROFIT_UP, PROFIT_DOWN, LOSS_UP, LOSS_DOWN, "ارتفعت إيرادات الشركة", "ارتفاع تكاليف الإنتاج"]

RESEARCH_G5 = {"enabled": True, "mandatory": True, "status": "research", "affects_decision": True}

def _run(cfg, ctx, text, pol, relation="direct"):
    cfg["guardrails"]["G5_financial_logic"].update(RESEARCH_G5)    # official Direct contract
    art = make_article(article_text="خبر\n" + text)
    comp = {"company_id": "EGXCO_EGS38191C010", "relation": relation, "sentiment_polarity": pol,
            "sentiment_intensity": {"neutral": 0.0, "negative": -0.6}.get(pol, 0.6)}      # signed input convention
    ev = make_event(event_type="earnings", evidence_text=text, event_description="results",
                    event_status="announced", affected_companies=[comp])
    # the research engine uses target aliases to scope a contradiction to the company; these unit texts name no
    # company, so they run without an alias reference (G2 mention check switched off by the tests below)
    ctx = {k: v for k, v in ctx.items() if k != "company_aliases"}
    return evaluate_packets(packets_for(ev, article=art), cfg, ctx)[0]

CAIRO = ZoneInfo("Africa/Cairo")

GAP_DAYS = {date(2022, 7, 10), date(2022, 7, 11), date(2022, 7, 12)}   # weekdays with no observed session

def sun_to_thu(start, end, skip=()):
    d, out = start, set()
    while d <= end:
        if d.weekday() not in (4, 5) and d not in skip:
            out.add(d)
        d += timedelta(days=1)
    return out

@pytest.fixture
def cal_dst():
    s = sun_to_thu(date(2022, 6, 1), date(2022, 7, 31), GAP_DAYS) | sun_to_thu(date(2023, 6, 1), date(2023, 7, 31))
    return TradingCalendar(s, coverage_start=date(2022, 6, 1), coverage_end=date(2023, 7, 31), source="synthetic")

def cairo(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=CAIRO)

def _g7(cfg, ctx, cal_dst, **art):
    art.setdefault("collected_at", None)
    rep = evaluate_packets(packets_for(article=make_article(**art)), cfg, {**ctx, "trading_calendar": cal_dst})[0]
    return rep, next(r for r in rep.results if r.guardrail == "G7")

@pytest.fixture
def cal_gap():
    d, s = date(2022, 6, 1), []
    while d <= date(2022, 8, 31):
        if d.weekday() in (6, 0, 1, 2, 3) and d != GAP:
            s.append(d)
        d += timedelta(days=1)
    return TradingCalendar(s, source="synthetic")

def g7_run(cfg, ctx, cal_gap, pub, etd):
    a = make_article(published_at=pub, effective_trade_date=etd)
    rep = evaluate_packets(packets_for(article=a), cfg, {**ctx, "trading_calendar": cal_gap,
                                                         "decision_cutoff": datetime.fromisoformat(
                                                             "2022-08-31T14:30:00+02:00")})[0]
    return rep, res(rep, "G7")

def _reports(cfg):
    ctx = {"now": __import__("datetime").datetime(2026, 12, 22, tzinfo=__import__("datetime").timezone.utc),
           "company_aliases": ALIASES}
    reps = evaluate_packets(packets_for(), cfg, ctx)
    return reps, {"label_free": label_free_metrics(reps, 1), "label_based": label_based_metrics(reps, None)}

SCHEMAS = Path(__file__).resolve().parents[3] / "docs" / "nlp" / "evaluation_layer" / "schemas"

def _schema(name):
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))

def write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

def fixture_files(tmp_path):
    arts = [
        {"article_id": "A1", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]},
        {"article_id": "A2", "article_text": TEXT, "published_at": "2021-09-01T16:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]},          # look-ahead -> REJECT
        {"article_id": "A3", "article_text": TEXT, "published_at": "2021-09-02T10:00:00+02:00",
         "effective_trade_date": "2021-09-02", "company_ids": [CID]},          # bad JSON -> REVIEW
        {"article_id": "A4", "article_text": "خبر عام بلا شركات", "published_at": "2021-09-02T10:00:00+02:00",
         "effective_trade_date": "2021-09-02", "company_ids": []},             # no event, Laya only
    ]
    ok = {"events": [make_event()]}
    exts = [
        {"article_id": "A1", "output": json.dumps(ok, ensure_ascii=False), "model_name": "qwen", "latency_s": 2.0},
        {"article_id": "A2", "output": ok, "model_name": "qwen", "latency_s": 4.0},
        {"article_id": "A3", "output": '{"events": [', "model_name": "qwen"},
        {"article_id": "A4", "output": {"events": []}, "model_name": "qwen", **NO_EVENT},
    ]
    laya = [make_laya(article_id=a) for a in ("A1", "A2", "A3", "A4")]
    write_jsonl(tmp_path / "articles.jsonl", arts)
    write_jsonl(tmp_path / "ext.jsonl", exts)
    write_jsonl(tmp_path / "laya.jsonl", laya)
    with (tmp_path / "aliases.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "alias"])
        w.writerow([CID, "ابوقير للاسمدة"])
    return tmp_path

CBE = "قرر البنك المركزي المصري رفع سعر الفائدة بواقع 200 نقطة أساس في اجتماع لجنة السياسة النقدية"

def out_of_scope(rep):
    return any(e.code == "unsupported_news_scope" and e.guardrail == "G1" for e in rep.errors)

CTX = {"company_aliases": ALIASES}

def direct_event(**kw):
    e = {"event_type": "dividends", "event_status": "proposed", "evidence_text": EVIDENCE, "time_horizon": "short",
         "confidence": 0.9,
         "affected_companies": [{"company_id": CID, "sentiment_polarity": "positive", "sentiment_intensity": 0.6}]}
    e.update(kw)
    return e

def g1_codes(rep, g="G1"):
    return {e.code for e in rep.errors if e.guardrail == g}


# ===================================================================================================================
class TestG1SchemaAndDataIntegrity:
    """G1: Direct output contract, Laya contract, field types, truncation, and data-integrity duplicates
    (duplicate_article is reported under G7)."""

    @pytest.mark.parametrize("bad", [-1, 6, 2.5, True, float("nan"), float("inf"), "0.7"])
    def test_invalid_confidence_is_schema_failure(self, cfg, ctx, bad):
        [rep] = run(cfg, ctx, packets_for(make_event(confidence=bad)))
        assert status(rep, "G1") == "fail" and "invalid_range" in codes(rep)
        assert status(rep, "G6") == "not_evaluated"          # never silently passed
        assert rep.decision == Decision.REVIEW and not rep.enters_level2
        assert rep.vector_9d["D6_confidence"] is None

    @pytest.mark.parametrize("field,value", [("time_horizon", "forever"), ("event_status", "maybe"),
                                             ("event_type", "lottery"), ("time_horizon", "Unclear")])
    def test_invalid_category(self, cfg, ctx, field, value):
        [rep] = run(cfg, ctx, packets_for(make_event(**{field: value})))
        assert "invalid_category" in codes(rep) and rep.decision == Decision.REVIEW

    # ---- v0.8 contract alignment: unclear time horizon, article-level confidence, signed -> unsigned intensity ----
    def test_unclear_time_horizon_is_a_supported_value_and_is_preserved(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(make_event(time_horizon="unclear")))
        assert codes(rep) == set() and rep.decision == Decision.PASS
        assert rep.event["time_horizon"] == "unclear" and rep.vector_9d["D5_time_horizon"] == "unclear"

    def test_article_confidence_field_is_used_directly_and_is_not_an_extra_field(self, cfg, ctx):
        ev = {k: v for k, v in make_event().items() if k != "confidence"}
        [rep] = run(cfg, ctx, packets_for(output={"article_id": "17407", "events": [ev], "confidence": 0.875}))
        assert rep.decision == Decision.PASS and rep.raw_confidence == 0.875
        assert rep.confidence_scope == "article" and rep.confidence_source == "article_field"
        assert not any(f.startswith("output_extra_top_level_fields") for f in rep.conflict_flags)

    def test_article_confidence_wins_over_event_values_which_are_flagged(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(output={"events": [make_event(confidence=0.2)], "confidence": 0.8}))
        assert rep.raw_confidence == 0.8 and rep.decision == Decision.PASS
        assert "event_confidence_ignored:article_confidence_used" in rep.conflict_flags

    def test_event_confidence_mean_is_over_distinct_events_not_company_units(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name every target company
        two = make_event(confidence=0.9, affected_companies=[make_company(), make_company(company_id=GB)])
        one = make_event(event_type="earnings", event_status="announced", evidence_text=EVIDENCE, confidence=0.3)
        reps = run(cfg, ctx, packets_for(output={"events": [two, one]}, article=make_article(company_ids=[CID, GB])))
        assert len(reps) == 3
        assert all(r.raw_confidence == pytest.approx(0.6) for r in reps)     # (0.9 + 0.3) / 2, not 2.1 / 3
        assert {r.confidence_source for r in reps} == {"event_mean"}

    def test_exact_duplicate_event_counts_once_in_the_mean(self, cfg, ctx):
        ev, other = make_event(confidence=0.9), make_event(event_type="earnings", confidence=0.5)
        reps = run(cfg, ctx, packets_for(output={"events": [ev, dict(ev), other]}))
        assert all(r.raw_confidence == pytest.approx(0.7) for r in reps)

    def test_incomplete_event_confidence_is_never_averaged(self, cfg, ctx):
        ev2 = {k: v for k, v in make_event(event_type="earnings").items() if k != "confidence"}
        reps = run(cfg, ctx, packets_for(output={"events": [make_event(confidence=0.9), ev2]}))
        for r in reps:
            assert "missing_required_field" in codes(r, "G1") and "confidence" in r.affected_fields
            assert r.raw_confidence is None and r.confidence_source is None
            assert status(r, "G6") == "not_evaluated" and r.vector_9d["D6_confidence"] is None
            assert r.decision == Decision.REVIEW

    def test_one_invalid_event_confidence_blocks_the_mean(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for(output={"events": [make_event(confidence=0.9),
                                                            make_event(event_type="earnings", confidence=1.4)]}))
        assert all("invalid_range" in codes(r, "G1") and r.raw_confidence is None for r in reps)

    @pytest.mark.parametrize("bad", [1.5, -0.1, float("nan"), float("inf"), "0.7", True])
    def test_invalid_article_confidence_never_falls_back_to_event_values(self, cfg, ctx, bad):
        [rep] = run(cfg, ctx, packets_for(output={"events": [make_event(confidence=0.9)], "confidence": bad}))
        assert "invalid_range" in codes(rep, "G1") and rep.raw_confidence is None and rep.decision == Decision.REVIEW

    def test_missing_confidence_is_not_fabricated(self, cfg, ctx):
        ev = {k: v for k, v in make_event().items() if k != "confidence"}
        [rep] = run(cfg, ctx, packets_for(ev))
        assert "missing_required_field" in codes(rep, "G1") and rep.raw_confidence is None
        assert status(rep, "G6") == "not_evaluated" and rep.decision == Decision.REVIEW

    def test_empty_events_need_no_llm_confidence(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(output={"events": []}, envelope=NO_EVENT))
        assert rep.record_kind == "article_sentiment" and rep.decision == Decision.PASS
        [rep] = run(cfg, ctx, packets_for(output={"events": [], "confidence": 3}, envelope=NO_EVENT))
        assert rep.decision == Decision.PASS and "article_confidence_invalid_without_events" in rep.conflict_flags

    def test_signed_negative_intensity_is_normalized_and_polarity_kept(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity="negative", sentiment_intensity=-0.6)))
        assert codes(rep, "G1") == set() and rep.vector_9d["D2_sentiment_intensity"] == 0.6
        assert rep.vector_9d["D1_sentiment_polarity"] == "negative"
        t = rep.intensity_transform
        assert t["original_intensity"] == -0.6 and t["normalized_intensity"] == 0.6 and t["status"] == "normalized"
        assert t["input_convention"] == "signed" and t["method"] == "abs"

    @pytest.mark.parametrize("pol,inten", [("positive", 0.6), ("neutral", 0.0), ("neutral", -0.0)])
    def test_consistent_unsigned_values_are_unchanged(self, cfg, ctx, pol, inten):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity=pol, sentiment_intensity=inten)))
        assert codes(rep, "G1") == set() and rep.intensity_transform["status"] == "unchanged"

    @pytest.mark.parametrize("pol,inten", [("positive", -0.6), ("negative", 0.6)])
    def test_polarity_sign_contradiction_is_not_hidden_by_abs(self, cfg, ctx, pol, inten):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity=pol, sentiment_intensity=inten)))
        assert codes(rep, "G1") == {"polarity_sign_mismatch"} and rep.decision == Decision.REVIEW
        assert rep.intensity_transform["status"] == "not_normalized:sign_contradiction"
        assert not rep.enters_level2 and rep.intensity_transform["normalized_intensity"] == inten   # never repaired

    @pytest.mark.parametrize("inten", [0.3, -0.3])
    def test_nonzero_neutral_intensity_is_not_normalized(self, cfg, ctx, inten):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity="neutral", sentiment_intensity=inten)))
        assert "polarity_intensity_mismatch" in codes(rep, "G1") and "invalid_range" not in codes(rep, "G1")
        assert rep.intensity_transform["status"] == "not_normalized:nonzero_neutral"

    @pytest.mark.parametrize("inten,st", [(-1.5, "out_of_range"), (float("nan"), "invalid_value"),
                                          (float("-inf"), "invalid_value"), ("-0.6", "invalid_value"),
                                          (True, "invalid_value")])
    def test_invalid_signed_values_are_never_normalized(self, cfg, ctx, inten, st):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity="negative", sentiment_intensity=inten)))
        assert "invalid_range" in codes(rep, "G1") and rep.intensity_transform["status"] == f"not_normalized:{st}"
        assert rep.vector_9d["D2_sentiment_intensity"] is None and rep.decision == Decision.REVIEW

    def test_missing_intensity_is_reported_not_normalized(self, cfg, ctx):
        comp = {k: v for k, v in make_company(sentiment_polarity="negative").items() if k != "sentiment_intensity"}
        [rep] = run(cfg, ctx, packets_for(company=comp))
        assert "missing_required_field" in codes(rep, "G1")
        assert rep.intensity_transform["status"] == "not_normalized:missing"

    def test_unsigned_input_convention_applies_no_transformation(self, cfg, ctx):
        ev = make_event(affected_companies=[make_company(sentiment_polarity="negative", sentiment_intensity=0.6)])
        [p] = build_packets(make_article(), {"events": [ev]}, make_laya(), {}, intensity_convention="unsigned")
        [rep] = run(cfg, ctx, [p])
        assert codes(rep, "G1") == set() and rep.intensity_transform["status"] == "not_applicable"
        ev = make_event(affected_companies=[make_company(sentiment_polarity="negative", sentiment_intensity=-0.6)])
        [p] = build_packets(make_article(), {"events": [ev]}, make_laya(), {}, intensity_convention="unsigned")
        assert "invalid_range" in codes(run(cfg, ctx, [p])[0], "G1")

    def test_normalized_record_and_extra_metadata_are_accepted_but_recorded(self, cfg, ctx):
        # normalized record {article_id, events[impact_scope firm_level]}; a legacy news_type "direct" is not part
        # of the schema: recorded, never trusted. Unknown top-level fields are flagged.
        out = {"article_id": "17407", "news_type": "direct", "note": "x", "events": [make_event(impact_scope="firm_level")]}
        [rep] = run(cfg, ctx, packets_for(output=out))
        assert rep.decision == Decision.PASS and rep.event["impact_scope"] == "firm_level"
        assert "legacy_news_type_field_ignored:model output" in rep.conflict_flags
        assert any(f.startswith("output_extra_top_level_fields:note") for f in rep.conflict_flags)

    def test_python_normalization_sets_firm_level_without_a_news_origin(self, cfg, ctx):
        from egx_mi.nlp.evaluation_layer.adapters import normalized_record
        [p] = packets_for()
        assert p.normalized_event["impact_scope"] == "firm_level" and "impact_scope" not in p.event
        rec = normalized_record("17407", {"events": [make_event()]})
        assert set(rec) == {"article_id", "events"} and rec["events"][0]["impact_scope"] == "firm_level"

    def test_invalid_model_json_is_recoverable(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(output='{"events": [ {"event_type": '))
        assert "invalid_model_json" in codes(rep) and rep.decision == Decision.REVIEW

    def test_missing_article_id_is_rejected_as_invalid_data(self, cfg, ctx):
        art = make_article()
        del art["article_id"]
        [rep] = run(cfg, ctx, packets_for(article=art))
        assert rep.decision == Decision.REJECT and rep.reason_type == "invalid_data"

    @pytest.mark.parametrize("pol,inten", [("neutral", 0.4), ("positive", 0.0), ("negative", 0)])
    def test_polarity_intensity_contradiction(self, cfg, ctx, pol, inten):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity=pol, sentiment_intensity=inten)))
        assert "polarity_intensity_mismatch" in codes(rep)

    @pytest.mark.parametrize("inten", [1.2, -1.2, "strong", float("nan"), float("-inf"), True])
    def test_intensity_range_official_contract(self, cfg, ctx, inten):
        [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_intensity=inten)))
        assert "invalid_range" in codes(rep) and rep.decision == Decision.REVIEW

    def test_numeric_intensity_profile(self, cfg, ctx):
        cfg["active_schema_profile"] = "llm_poc_numeric"
        ev = {"event_type": "dividends", "event_status": "proposed", "evidence_text": EVIDENCE, "time_horizon": "short",
              "confidence": 0.7, "affected_companies": [{"company_id": CID, "sentiment_polarity": "neutral",
                                                         "sentiment_intensity": 0.0}]}
        [ok] = run(cfg, ctx, packets_for(ev, laya=None))
        assert ok.decision == Decision.PASS
        [bad] = run(cfg, ctx, packets_for(dict(ev, affected_companies=[{"company_id": CID, "sentiment_polarity": "positive",
                                                                        "sentiment_intensity": 0.0}]), laya=None))
        assert "polarity_intensity_mismatch" in codes(bad)

    def test_nan_is_not_finite(self):
        from egx_mi.nlp.evaluation_layer.guardrails import (
            in_unit_interval,
            is_finite_number,
        )
        assert not is_finite_number(math.nan) and not is_finite_number(True)
        assert in_unit_interval(0) and in_unit_interval(1.0)

    def test_truncated_generation_is_a_g1_error_even_if_json_parses(self, cfg, ctx):
        from egx_mi.nlp.evaluation_layer.adapters import build_packets
        out = {"article_id": "17407", "news_type": "direct", "events": [make_event()]}
        [p] = build_packets(make_article(), out, make_laya(), generation={"done_reason": "length", "eval_count": 900,
                                                                           "num_predict": 900})
        [rep] = run(cfg, ctx, [p])
        assert "model_output_truncated" in codes(rep) and rep.decision == Decision.REVIEW
        [p] = build_packets(make_article(), '{"events": [', make_laya(), generation={"done_reason": "length"})
        assert {"model_output_truncated", "invalid_model_json"} <= {e.code for e in p.input_errors}
        ps = build_packets(make_article(), out, make_laya(), generation={"done_reason": "stop"})
        assert all(not p.input_errors for p in ps)

    def test_two_identical_article_records_first_evaluated_second_rejected(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for() + packets_for())
        assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT]
        assert codes(reps[1]) == {"duplicate_article"} and res(reps[1], "G7").status.value == "fail"
        assert res(reps[1], "G7").details["duplicate_article"]["occurrence"] == 2
        assert reps[1].enters_level2 is False and reps[0].enters_level2 is True

    def test_three_identical_article_records(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for() + packets_for() + packets_for())
        assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT, Decision.REJECT]
        assert [res(r, "G7").details.get("duplicate_article", {}).get("occurrence") for r in reps] == [None, 2, 3]

    def test_same_article_id_with_conflicting_content(self, cfg, ctx):
        other = make_article(article_text=TEXT + " نص مختلف تماما", published_at="2021-09-01T11:00:00+02:00")
        reps = run(cfg, ctx, packets_for() + packets_for(article=other))
        assert reps[0].decision == Decision.PASS and "article_id_reused_with_different_content" in reps[0].conflict_flags
        assert reps[1].decision == Decision.REJECT and "duplicate_article" in codes(reps[1], "G7")
        assert "duplicate_article_content_conflict" in reps[1].conflict_flags
        assert res(reps[1], "G7").details["duplicate_article"]["content_conflict"] is True

    def test_multiple_distinct_events_of_one_article_are_not_duplicates(self, cfg, ctx):
        without_evidence_attribution(cfg)
        out = {"events": [make_event(), make_event(evidence_text=EVIDENCE2, event_type="earnings")]}
        reps = run(cfg, ctx, packets_for(output=out))
        assert [r.decision for r in reps] == [Decision.PASS, Decision.PASS]
        assert not any(c in codes(r) for r in reps for c in ("duplicate_article", "duplicate_event", "duplicate_packet"))

    def test_one_event_with_several_companies_is_not_a_duplicate(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name every target company
        ev = make_event(affected_companies=[make_company(), make_company(company_id=GB)])
        reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, GB])))
        assert [r.decision for r in reps] == [Decision.PASS, Decision.PASS]

    def test_duplicate_event_inside_one_article_is_rejected_other_events_kept(self, cfg, ctx):
        without_evidence_attribution(cfg)
        out = {"events": [make_event(), make_event(), make_event(evidence_text=EVIDENCE2, event_type="earnings")]}
        reps = run(cfg, ctx, packets_for(output=out))
        assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT, Decision.PASS]
        assert reps[0].enters_level2 and reps[2].enters_level2           # a terminal REJECT holds nothing
        assert codes(reps[1]) == {"duplicate_event"} and not reps[1].enters_level2

    def test_same_evidence_split_by_company_is_not_a_duplicate_event(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name every target company
        out = {"events": [make_event(), make_event(affected_companies=[make_company(company_id=GB)])]}
        reps = run(cfg, ctx, packets_for(output=out, article=make_article(company_ids=[CID, GB])))
        assert "duplicate_event" not in codes(reps[1]) and reps[1].decision == Decision.PASS

    def test_same_article_in_independent_runs_is_not_a_duplicate(self, cfg, ctx):
        first = run(cfg, ctx, packets_for())
        second = run(cfg, ctx, packets_for())
        assert first[0].decision == second[0].decision == Decision.PASS

    @pytest.mark.parametrize("event,code", [
        (make_event(confidence=1.5), "invalid_range"),
        (make_event(confidence="0.9"), "invalid_range"),
        (make_event(confidence=True), "invalid_range"),
        (make_event(event_type="dividend"), "invalid_category"),
        (make_event(event_status="planned"), "invalid_category"),
        (make_event(time_horizon="soon"), "invalid_category"),
        ({k: v for k, v in make_event().items() if k != "event_status"}, "missing_required_field"),
        (make_event(affected_companies=[make_company(sentiment_polarity="up")]), "invalid_category"),
    ])
    def test_direct_contract_is_validated_whatever_the_model(self, cfg, ctx, event, code):
        rep = run(cfg, ctx, packets_for(event, versions=dict(H3)))[0]
        assert code in codes(rep, "G1") and rep.decision == Decision.REVIEW

    def test_identical_duplicates_first_kept_rest_rejected(self, cfg, ctx):
        ev = make_event(affected_companies=[make_company(), make_company(), make_company()])
        reps = run(cfg, ctx, packets_for(ev))
        assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT, Decision.REJECT]
        assert not codes(reps[0])
        assert all(codes(r) == {"duplicate_company_record"} for r in reps[1:])
        assert len({r.packet_id for r in reps}) == 3 and sum(r.enters_level2 for r in reps) == 1

    def test_conflicting_duplicates_all_review_other_companies_unaffected(self, cfg, ctx):
        other = make_company(company_id="EGXCO_EGS3E181C010")
        ev = make_event(affected_companies=[make_company(), other, make_company(sentiment_polarity="negative")])
        reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, other["company_id"]])))
        by = [(r.company_id, r.decision) for r in reps]
        assert by[0] == (CID, Decision.REVIEW) and by[2] == (CID, Decision.REVIEW)
        assert "conflicting_company_records" in codes(reps[0]) and "conflicting_company_records" in codes(reps[2])
        assert "conflicting_company_records" not in codes(reps[1]) and "duplicate_company_record" not in codes(reps[1])
        assert not reps[0].enters_level2 and not reps[2].enters_level2

    def test_conflict_plus_identical_copy(self, cfg, ctx):
        ev = make_event(affected_companies=[make_company(sentiment_intensity=0.3), make_company(),
                                            make_company(sentiment_intensity=0.3)])
        reps = run(cfg, ctx, packets_for(ev))
        assert [r.decision for r in reps] == [Decision.REVIEW, Decision.REVIEW, Decision.REJECT]
        assert codes(reps[2]) >= {"duplicate_company_record"}
        assert not any(r.enters_level2 for r in reps)

    def test_duplicate_in_later_position_and_separate_events(self, cfg, ctx):
        other = make_company(company_id="EGXCO_EGS3E181C010")
        e1 = make_event(affected_companies=[other, make_company()])
        e2 = make_event(event_type="earnings", affected_companies=[make_company()])  # same company, another event: fine
        art = make_article(company_ids=[CID, other["company_id"]])
        reps = run(cfg, ctx, packets_for(output={"events": [e1, e2]}, article=art))
        assert not any("duplicate_company_record" in codes(r) or "conflicting_company_records" in codes(r) for r in reps)

    def test_article_id_mismatch_stays_reject_and_out_of_level2(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for(output={"article_id": "999999", "events": [make_event()]}))
        assert all(r.decision == Decision.REJECT and "article_id_mismatch" in codes(r) and not r.enters_level2
                   for r in reps)


# ===================================================================================================================
class TestG2CompanyGrounding:
    """G2: company ID validation, Company Master resolution with validity windows, the fixed PoC company universe, and the
    Option D company-mention matcher."""

    @pytest.mark.parametrize("tags", [[], [TE], [CID], ["EGXCO_EGS00000X001"]])
    def test_source_company_tags_never_change_the_result(self, cfg, ctx, tags):
        """v1.8: the dataset's company_ids are historical metadata, not a list of allowed companies."""
        [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=tags)))
        assert rep.decision == Decision.PASS and codes(rep) == set()
        assert res(rep, "G2").details["checks"]["poc_universe"] == "pass"

    def test_company_outside_the_poc_universe_is_an_error_even_when_the_source_tags_it(self, cfg, ctx):
        out = "EGXCO_EGS00000X001"
        [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=out), article=make_article(company_ids=[out])),
                    company_aliases={out: ["ابوقير للاسمدة"]})
        assert codes(rep, "G2") == {"company_outside_poc_universe"} and rep.decision == Decision.REVIEW

    def test_the_universe_is_the_fixed_list_of_15(self, cfg):
        from egx_mi.config import SETTINGS
        from egx_mi.nlp.evaluation_layer.config import poc_company_ids
        ids = poc_company_ids(cfg)
        assert len(ids) == len(set(ids)) == 15
        assert set(ids) == set(CompanyResolver.from_settings(SETTINGS).company_ids)

    @pytest.mark.parametrize("bad", [None, [], [{"company_id": "ABUK"}], [{"company_id": CID}, {"company_id": CID}]])
    def test_a_missing_or_malformed_universe_is_a_configuration_error(self, cfg, bad):
        cfg["guardrails"]["G2_target_grounding"]["poc_company_universe"] = bad
        with pytest.raises(ValueError, match="poc_company_universe"):
            validate_config(cfg)

    def test_g2_direct_valid_company(self, cfg, ctx, resolver):
        [rep] = run(cfg, ctx, packets_for(), company_resolver=resolver)
        d = res(rep, "G2").details
        assert res(rep, "G2").status.value == "pass" and d["path"] == "company"
        assert d["checks"]["company_id_format"] == "pass" and d["checks"]["poc_universe"] == "pass"
        assert rep.canonical_company_id == CID and rep.decision == Decision.PASS

    def test_g2_direct_missing_company_id(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=None)))
        assert "missing_required_field" in codes(rep) and rep.decision == Decision.REVIEW
        assert res(rep, "G2").status.value == "not_evaluated"

    @pytest.mark.parametrize("cid", ["EGXCO_INVENTED", "ABUK", "egxco_egs38191c010"])
    def test_g2_direct_invalid_company_id(self, cfg, ctx, cid):
        [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=cid)))
        assert "company_id_not_canonical" in codes(rep) and rep.decision == Decision.REVIEW

    def test_g2_direct_entity_grounded_and_not_grounded(self, cfg, ctx):
        [ok] = run(cfg, ctx, packets_for(), company_aliases={CID: ["ابوقير للاسمده"]})
        assert res(ok, "G2").details["checks"]["entity_mention"] == "pass" and ok.decision == Decision.PASS
        [bad] = run(cfg, ctx, packets_for(), company_aliases={CID: ["شركه غير مذكوره"]})
        assert "company_not_mentioned" in codes(bad) and bad.decision == Decision.REVIEW

    @pytest.mark.parametrize("ident,code", [("XXXX", "company_id_unknown"), ("الشركة القابضة", "company_id_ambiguous")])
    def test_g2_unknown_and_ambiguous_are_never_guessed(self, cfg, ctx, resolver, ident, code):
        [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=ident)), company_resolver=resolver)
        assert code in codes(rep) and rep.canonical_company_id is None and rep.decision == Decision.REVIEW

    def test_g2_grounding_information_unavailable_is_not_a_pass(self, cfg, ctx):
        # no resolver/database, no master, no aliases: format alone is not grounding.
        # The missing alias reference is an explicit G2 error (REVIEW), never a silent pass.
        [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=[])), company_aliases=None)
        assert res(rep, "G2").status.value == "fail" and rep.decision == Decision.REVIEW
        assert "company_mention_not_verifiable" in codes(rep)
        assert any(s.get("check") == "entity_mention" for s in rep.skipped_checks)

    def test_entity_grounding_is_reported_separately_from_id_validation(self, cfg, ctx, resolver):
        # ticker instead of canonical ID: G2 fails on the ID rule, but the company IS named in the article
        reps = run(cfg, ctx, packets_for(company=make_company(company_id="ABUK")), company_resolver=resolver,
                   company_aliases={CID: ["ابوقير للاسمده"]})
        m = label_free_metrics(reps, n_input_articles=1)
        assert m["company_target_validation"]["failed"] == 1
        assert m["entity_grounding"]["entity_mention"]["passed"] == 1
        assert m["entity_grounding"]["company_id_format"]["failed"] == 1

    @pytest.mark.parametrize("ident,expected,by", [
        (CID, CID, "company_id"), ("abuk", CID, "ticker"), ("ABUK.CA", CID, "reuters_ticker"),
        ("EGS38191C010", CID, "isin"), ("Abu Qir  Fertilizers", CID, "name_en"),
    ])
    def test_resolved(self, resolver, ident, expected, by):
        r = resolver.resolve(ident)
        assert (r.status, r.canonical_id, r.matched_by, r.original) == ("resolved", expected, by, ident)

    def test_validity_dates(self, resolver):
        assert resolver.resolve("AUTO", date(2022, 1, 5)).canonical_id == GB
        r = resolver.resolve("AUTO", date(2023, 1, 5))       # alias known, not valid then: reported, no guess
        assert r.status == "not_valid_as_of" and r.canonical_id is None and r.candidates == [GB]
        assert resolver.resolve("GBCO", date(2022, 1, 5)).status == "not_valid_as_of"   # GBCO valid from 2022-10
        assert resolver.resolve("NOSUCH", date(2022, 1, 5)).status == "unknown"
        assert resolver.resolve("GBCO").canonical_id == GB                       # no date -> all periods

    def test_unknown_ambiguous_invalid(self, resolver):
        r = resolver.resolve("XXXX")
        assert r.status == "unknown" and r.canonical_id is None
        r = resolver.resolve("الشركة القابضة")
        assert r.status == "ambiguous" and r.canonical_id is None and len(r.candidates) == 2
        assert resolver.resolve("").status == "invalid" and resolver.resolve(None).status == "invalid"

    def test_from_settings_uses_repo_poc_universe(self):
        from egx_mi.config import SETTINGS
        r = CompanyResolver.from_settings(SETTINGS)
        assert r.resolve("GBCO").canonical_id == GB and r.resolve("COMI").canonical_id == "EGXCO_EGS60121C018"
        assert len(r.company_ids) == 15

    def test_from_csv(self, tmp_path, resolver):
        a = tmp_path / "aliases.csv"
        a.write_text("company_id,alias_type,alias,valid_from,valid_to\n"
                     f"{GB},ticker,AUTO,,2022-09-30\n{GB},ticker,GBCO,2022-10-01,\n", encoding="utf-8")
        c = tmp_path / "companies.csv"
        c.write_text(f"company_id,isin\n{GB},EGS673T1C012\n", encoding="utf-8")
        r = CompanyResolver.from_csv(a, c)
        assert r.resolve("AUTO", date(2021, 9, 1)).canonical_id == GB and r.resolve("EGS673T1C012").canonical_id == GB

    def test_g2_compares_canonical_ids(self, cfg, ctx, resolver):
        rep = _rep(cfg, ctx, resolver, "ABUK", [CID])                 # ticker from the model, canonical ID resolved
        g2 = next(r for r in rep.results if r.guardrail == "G2")
        # The official contract requires the canonical company_id chosen from the PoC universe, so a
        # ticker substituted for the ID is a recoverable G2 error. It is resolved, never rewritten.
        assert g2.status.value == "fail" and "company_id_not_canonical" in {e.code for e in rep.errors}
        assert rep.canonical_company_id == CID and rep.company_id == "ABUK"   # original kept
        assert g2.details["checks"]["poc_universe"] == "pass"
        assert rep.decision == Decision.REVIEW

    def test_g2_uses_publication_date_for_validity(self, cfg, ctx, resolver):
        rep = _rep(cfg, ctx, resolver, "GBCO", [GB])                  # article published 2021-09-01, GBCO from 2022-10
        # the alias exists today but cannot be verified historically -> reported with its windows, REVIEW,
        # never resolved with today's mapping; the universe check cannot be decided without the target.
        assert {e.code for e in rep.errors} == {"company_id_not_valid_as_of"}
        g2 = next(r for r in rep.results if r.guardrail == "G2")
        assert g2.details["historical_uncertainty"]["current_candidates"] == [GB]
        assert g2.details["historical_uncertainty"]["validity_windows"][0]["valid_from"] == "2022-10-01"
        assert g2.details["checks"]["poc_universe"].startswith("not_evaluated")
        assert rep.decision == Decision.REVIEW and rep.canonical_company_id is None

    def test_no_resolver_means_no_certified_canonical_id(self, cfg, ctx):
        rep = evaluate_packets(packets_for(), cfg, ctx)[0]
        assert rep.canonical_company_id is None and rep.decision == Decision.PASS

    def test_valid_canonical_id_needs_no_ticker_resolution(self, cfg, ctx, resolver):
        rep = g2_rep(cfg, ctx, resolver, CID, [CID])
        assert rep.decision == Decision.PASS and rep.canonical_company_id == CID
        assert res(rep, "G2").details["checks"]["historical_alias_resolution"].startswith("not_applicable")

    def test_canonical_id_is_not_subject_to_ticker_validity_windows(self, cfg, ctx, resolver):
        with_universe(without_mention_check(cfg), NEWCO)     # fixture text does not name every target company
        # NEWCO's only ticker is valid from 2023; the article is from 2021 and supplies the canonical ID.
        rep = g2_rep(cfg, ctx, resolver, NEWCO, [NEWCO])
        assert rep.decision == Decision.PASS and codes(rep, "G2") == set()

    def test_unknown_canonical_id(self, cfg, ctx, resolver):
        rep = g2_rep(cfg, ctx, resolver, "EGXCO_EGS99999Z999", [CID])
        assert "company_id_unknown" in codes(rep, "G2") and rep.decision == Decision.REVIEW

    def test_valid_historical_ticker_resolves_but_contract_requires_canonical(self, cfg, ctx, resolver):
        rep = g2_rep(cfg, ctx, resolver, "AUTO", [GB])            # AUTO valid until 2022-09-30; article 2021-09-01
        g2 = res(rep, "G2")
        assert g2.details["checks"]["historical_alias_resolution"] == "pass" and rep.canonical_company_id == GB
        assert codes(rep, "G2") == {"company_id_not_canonical"} and rep.decision == Decision.REVIEW

    def test_ambiguous_historical_ticker(self, cfg, ctx, resolver):
        rep = g2_rep(cfg, ctx, resolver, "HOLD", [CID])
        assert "company_id_ambiguous" in codes(rep, "G2") and rep.decision == Decision.REVIEW

    def test_company_id_unrelated_to_the_article(self, cfg, ctx, resolver):
        rep = g2_rep(cfg, ctx, resolver, GB, [CID], company_aliases={GB: ["جي بي اوتو"], CID: ["ابوقير للاسمدة"]})
        assert codes(rep, "G2") == {"company_not_mentioned"}
        assert res(rep, "G2").errors[0].finding_type == "error"
        assert rep.decision == Decision.REVIEW

    @pytest.mark.parametrize("sid,tk,text,d,exp", SCENARIOS, ids=[s[0] for s in SCENARIOS])
    def test_controlled_mention_scenarios(self, ref, sid, tk, text, d, exp):
        assert ref.match(T[tk], "", text, d)["grounded"] is exp

    def test_headline_location_and_audit_fields(self, ref):
        m = ref.match(T["ABUK"], "أبوقير للأسمدة تعلن نتائج أعمالها", "ارتفعت المبيعات بنسبة 20%.", D22)
        assert m["grounded"] and m["location"] == "headline" and m["alias_status"] == "verified_safe"
        assert m["matched_alias"] and m["alias_source"] and m["rule"] and m["historical_validity"] in ("valid", "no_window")

    def test_unverified_and_rejected_never_ground(self):
        a = [MentionAlias("X", "شركة اختبار", "unverified_candidate"), MentionAlias("X", "اختبار ثان", "rejected"),
             MentionAlias("X", "اسم مؤكد")]
        m = MentionMatcher(a)
        assert not m.match("X", "", "شركة اختبار و اختبار ثان", D22)["grounded"]
        assert m.match("X", "", "قال اسم مؤكد", D22)["grounded"]

    def test_shared_alias_is_ambiguous_and_never_grounds(self):
        m = MentionMatcher([MentionAlias("X", "البورصه"), MentionAlias("Y", "البورصه")])
        r = m.match("X", "", "ارتفعت مؤشرات البورصة", D22)
        assert not r["grounded"] and r["status"] == "ambiguous_only" and r["ambiguous"]

    def test_no_substring_or_partial_matching(self):
        m = MentionMatcher([MentionAlias("X", "شرك"), MentionAlias("Y", "اسكوم")])
        assert not m.match("X", "", "أعلنت الشركة نتائجها", D22)["grounded"]
        assert not m.match("Y", "", "أوراسكوم للتنمية", D22)["grounded"]
        assert m.match("Y", "", "وأسكوم تعلن", D22)["grounded"]                     # one clitic is allowed

    def test_reference_loader_legacy_and_overlay(self, tmp_path):
        p1 = tmp_path / "reg.csv"
        p1.write_text("company_id,alias\nX,ABCD\nX,شركة إكس للتجارة\n", encoding="utf-8")
        p2 = tmp_path / "corr.csv"
        p2.write_text("company_id,alias,verification_status,valid_from\nX,شركة إكس للتجارة,verified_safe,2023-01-01\n",
                      encoding="utf-8")
        m = load_aliases([p1, p2])
        assert not m.match("X", "", "قالت شركة إكس للتجارة", D22)["grounded"]          # overlay: valid from 2023
        assert m.match("X", "", "ارتفع سهم ABCD", D22)["grounded"]                    # legacy ticker: cue + upper case
        assert not m.match("X", "", "abcd و ABCD فقط", D22)["grounded"]               # ticker without a market cue
        bad = tmp_path / "bad.csv"
        bad.write_text("company_id,alias,verification_status\nX,اسم,maybe\n", encoding="utf-8")
        with pytest.raises(ValueError):
            load_aliases(bad)
        with pytest.raises(ValueError):
            MentionMatcher.from_csv(_no_alias_col(tmp_path))

    def test_fold_unifies_punctuation_and_letter_variants(self):
        assert fold("الشرقية – ايسترن كومباني") == fold("الشرقيه - ايسترن  كومباني")

    def test_g2_mention_details_and_codes(self, cfg, ctx, ref):
        [ok] = run(cfg, ctx, packets_for(), company_aliases=ref)
        g2 = res(ok, "G2")
        assert ok.decision == Decision.PASS and g2.details["checks"]["entity_mention"] == "pass"
        assert {"matched_alias", "alias_source", "location", "rule", "historical_validity", "ambiguous"} <= set(
            g2.details["mention"])
        art = make_article(article_text="قطار أبو قير " + TEXT.split("\n\n")[1].replace("ابوقير للاسمدة والصناعات الكيماوية", "الشركة"))
        [bad] = run(cfg, ctx, packets_for(article=art, event=make_event(evidence_text="قطار أبو قير")),
                    company_aliases=ref)
        assert "company_not_mentioned" in codes(bad, "G2") and bad.decision == Decision.REVIEW and not bad.enters_level2

    def test_g2_matcher_built_once_per_run(self, cfg, ctx):
        ctx2 = {**ctx, "company_aliases": {CID: ["ابوقير للاسمده"]}}
        reps = evaluate_packets(packets_for() + packets_for(article=make_article(article_id="2")), cfg, ctx2)
        assert all(r.decision == Decision.PASS for r in reps)
        assert isinstance(ctx2["company_aliases"], dict)               # the caller's context is not modified

    def test_g2_other_checks_preserved(self, cfg, ctx, ref):
        [rep] = run(cfg, ctx, packets_for(company=make_company(company_id="ABUK")), company_aliases=ref)
        assert "company_id_not_canonical" in codes(rep, "G2")
        [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=[T["EAST"]])), company_aliases=ref)
        assert codes(rep, "G2") == set()

    def test_missing_alias_reference_is_review_not_a_silent_pass(self, cfg, ctx):
        [rep] = evaluate_packets(packets_for(), cfg, {**ctx, "company_aliases": None})
        assert "company_mention_not_verifiable" in codes(rep, "G2") and rep.decision == Decision.REVIEW
        assert res(rep, "G2").details["checks"]["entity_mention"].startswith("not_evaluated: no alias reference")
        assert not rep.enters_level2

    def test_company_absent_from_the_reference_is_review(self, cfg, ctx):
        ev = make_event(affected_companies=[{"company_id": UNCOVERED_CID, "sentiment_polarity": "positive",
                                             "sentiment_intensity": 0.5}])
        [rep] = evaluate_packets(packets_for(ev, article=make_article(company_ids=[UNCOVERED_CID])), cfg, ctx)
        assert codes(rep, "G2") == {"company_mention_not_verifiable"} and rep.decision == Decision.REVIEW

    def test_only_unverified_or_rejected_aliases_do_not_count_as_a_reference(self, cfg, ctx):
        m = MentionMatcher.from_rows([{"company_id": CID, "alias": "ابوقير للاسمدة", "verification_status": "rejected"},
                                      {"company_id": CID, "alias": "ابوقير", "verification_status": "unverified_candidate"}])
        [rep] = evaluate_packets(packets_for(), cfg, {**ctx, "company_aliases": m})
        assert "company_mention_not_verifiable" in codes(rep, "G2") and rep.decision == Decision.REVIEW

    def test_failed_target_id_gets_no_second_mention_error(self, cfg, ctx):
        [rep] = evaluate_packets(packets_for(company={"company_id": "ABUK", "sentiment_polarity": "positive",
                                                      "sentiment_intensity": 0.5}), cfg, {**ctx, "company_aliases": {}})
        assert "company_id_not_canonical" in codes(rep, "G2")
        assert "company_mention_not_verifiable" not in codes(rep, "G2")

    def test_disabled_mention_check_is_explicitly_not_applicable(self, cfg, ctx):
        cfg["guardrails"]["G2_target_grounding"]["require_alias_in_text"] = False
        [rep] = evaluate_packets(packets_for(), cfg, {**ctx, "company_aliases": None})
        assert res(rep, "G2").details["checks"]["entity_mention"] == "not_applicable"
        assert "company_mention_not_verifiable" not in codes(rep)

    def test_empty_alias_file_is_refused(self, tmp_path):
        p = tmp_path / "empty.csv"
        p.write_text("company_id,alias\n", encoding="utf-8")
        with pytest.raises(ValueError, match="no usable aliases"):
            load_aliases([p])
        a, e = inputs(tmp_path)
        assert main(["--articles", str(a), "--extractions", str(e), "--aliases", str(p), "--out",
                     str(tmp_path / "out")]) == 2

    def test_missing_alias_file_is_an_error(self, tmp_path):
        a, e = inputs(tmp_path)
        assert main(["--articles", str(a), "--extractions", str(e), "--aliases", str(tmp_path / "nope.csv"),
                     "--out", str(tmp_path / "out")]) == 2

    def test_file_run_without_aliases_records_the_missing_dependency(self, tmp_path):
        a, e = inputs(tmp_path)
        r = evaluate_files(a, e, tmp_path / "out")
        assert r["reports"][0].decision == Decision.REVIEW
        assert "company_alias_reference" in r["run_meta"]["missing_reference_data"]
        assert (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8") == ""

    def test_alias_reference_summary_and_defaulted_status(self, tmp_path):
        r = evaluate_files(*inputs(tmp_path), tmp_path / "out", aliases_path=[ALIAS_CSV])
        s = r["run_meta"]["company_alias_reference"]
        assert s["source"] == ALIAS_CSV.name and s["usable_aliases"] > 0 and s["status_defaulted"] > 0
        assert "company_alias_reference" not in r["run_meta"]["missing_reference_data"]
        m = res(r["reports"][0], "G2").details["mention"]
        assert m["status"] == "grounded" and m["alias_status_defaulted"] is False     # curated verified_safe row
        reg = MentionMatcher.from_rows([{"company_id": CID, "alias": "ابوقير للاسمدة"}])       # registry row, no status
        hit = reg.match(CID, "", "ابوقير للاسمدة", None)
        assert hit["alias_status"] == "verified_safe" and hit["alias_status_defaulted"] is True
        m2 = MentionMatcher.from_rows([{"company_id": CID, "alias": "ابوقير للاسمدة", "verification_status": "verified_safe"}])
        assert reg.summary()["status_defaulted"] == 1 and m2.summary()["status_defaulted"] == 0


# ===================================================================================================================
class TestG3EvidenceGrounding:
    """G3: evidence matching levels (exact / normalized pass; loose, approximate, fabricated do not)."""

    def test_evidence_not_in_article(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(make_event(evidence_text="هذه الجملة غير موجودة في نص الخبر الأصلي")))
        assert "evidence_not_in_article" in codes(rep) and rep.decision == Decision.REVIEW

    def test_exact(self):
        assert match_evidence(P1, ART).level == "exact"

    @pytest.mark.parametrize("variant", [
        P1.replace(" ", "  "),                                  # whitespace
        P1.replace("الربح", "الرّبح"),                          # diacritic (shadda)
        P1.replace("الربح", "الربـــح"),                        # tatweel
        P1.replace("120", "١٢٠"),                               # Arabic-Indic digits
        "\u200f" + P1,                                          # bidi control
    ])
    def test_normalized_is_still_verbatim(self, variant):
        assert match_evidence(variant, ART).level == "normalized"

    def test_loose_letter_variants_and_punctuation(self):
        v = P1.replace("إن", "ان").replace("إلى", "الي").replace(".", "")
        assert match_evidence(v, ART).level == "loose"

    def test_adjacent_pieces_joined_by_ellipsis_are_only_loose(self):
        assert match_evidence(P1 + "... " + P2, ART).level == "loose"      # punctuation-only difference

    def test_segmented_ellipsis_join_of_verbatim_pieces(self):
        m = match_evidence(P0 + "... " + P2, ART)
        assert m.level == "segmented" and m.segments == 2

    def test_approximate_near_edit_is_not_verbatim(self):
        m = match_evidence(NEAR, ART)
        assert m.level == "approximate" and m.kind == "near" and 0.8 <= m.coverage < 1
        # a larger rewrite of the lead-in falls below the coverage threshold -> not found, never approximate
        assert match_evidence("أشارت الإدارة إلى أن صافي الربح ارتفع إلى 120 مليون جنيه خلال العام المالي.",
                              ART).level == "not_found"

    def test_fabricated_quote_is_not_found(self):
        m = match_evidence("انخفضت إيرادات الشركة بنسبة 40% بسبب تراجع الطلب على منتجاتها في السوق المحلي", ART)
        assert m.level == "not_found"

    def test_cannot_evaluate_without_text(self):
        assert match_evidence(P1, "").level == "cannot_evaluate" and match_evidence("", ART).level == "cannot_evaluate"

    def test_headline_location(self):
        m = match_evidence("نتائج قوية للشركة القابضة", "نتائج قوية للشركة القابضة\n\n" + ART, "نتائج قوية للشركة القابضة")
        assert m.location == "headline"

    @pytest.mark.parametrize("variant,level,code,decision", [
        (P1, "exact", None, Decision.PASS),
        (P1.replace("الربح", "الرّبح"), "normalized", None, Decision.PASS),
        (P0 + "... " + P2, "segmented", "evidence_not_verbatim", Decision.REVIEW),
        (NEAR, "approximate", "evidence_not_verbatim", Decision.REVIEW),
        ("انخفضت إيرادات الشركة بنسبة 40% بسبب تراجع الطلب على منتجاتها في السوق المحلي", "not_found",
         "evidence_not_in_article", Decision.REVIEW),
    ])
    def test_g3_policy_regression(self, cfg, ctx, variant, level, code, decision):
        without_mention_check(cfg)              # fixture text does not name the target company
        art = make_article(article_text=ART, company_ids=["EGXCO_EGS38191C010"])
        [rep] = evaluate_packets(packets_for(make_event(evidence_text=variant), article=art), cfg, ctx)
        g3 = next(r for r in rep.results if r.guardrail == "G3")
        assert g3.details["match_level"] == level and rep.decision == decision
        assert (code in {e.code for e in rep.errors}) if code else not g3.errors
        assert rep.evidence == [variant]                       # original evidence kept, never rewritten


# ===================================================================================================================
class TestG4SentimentAgreement:
    """G4: Laya validation, LLM-Laya agreement sub-checks, and the laya_required policy switch."""

    def test_laya_probability_errors(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(laya=make_laya(0.7, 0.3, 0.2)))
        assert "probabilities_do_not_sum_to_one" in codes(rep)
        [rep] = run(cfg, ctx, packets_for(laya=make_laya(0.1, 0.8, 0.1)))      # label says positive
        assert "label_probability_mismatch" in codes(rep)
        [rep] = run(cfg, ctx, packets_for(laya=make_laya(float("nan"), 0.5, 0.5)))
        assert "invalid_probability" in codes(rep)
        [rep] = run(cfg, ctx, packets_for(laya=make_laya(pos=1.4)))
        assert "invalid_probability" in codes(rep, "G1") and rep.decision == Decision.REVIEW

    def test_laya_qwen_conflict_is_flag_not_rejection(self, cfg, ctx):
        lay = make_laya(0.1, 0.8, 0.1, predicted_sentiment="negative")
        [rep] = run(cfg, ctx, packets_for(laya=lay))
        assert status(rep, "G4") == "flag" and "laya_llm_opposite_direction" in rep.conflict_flags
        assert rep.decision == Decision.PASS and not codes(rep)         # v1.6: NLP Level 2 processes it
        assert sub(rep)["cross_model_agreement"] == "flag"
        assert rep.vector_9d["D1_sentiment_polarity"] == "positive"     # no cross-model correction

    def test_missing_laya_means_g4_not_evaluated(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(laya=None))
        assert status(rep, "G4") == "not_evaluated" and rep.decision == Decision.PASS
        assert all(v.startswith("not_evaluated") for v in sub(rep).values())
        assert rep.vector_9d["D7_positive_probability"] is None

    def test_mixed_polarities_are_not_compared_with_one_article_label(self, cfg, ctx):
        cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "context"
        without_mention_check(cfg)                      # the fixture text names only the first company
        ev = make_event(affected_companies=[make_company(), make_company(company_id=TE,
                                                                         sentiment_polarity="negative",
                                                                         sentiment_intensity=-0.4)])
        reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, TE]),
                                         laya=agreeing_laya()))
        assert all(r.diagnostics["llm_laya_comparison"].startswith("not_comparable") for r in reps)
        assert all(r.decision == Decision.PASS for r in reps)

    def test_direct_comparable_agreement_passes(self, cfg, ctx):
        rep = run(cfg, ctx, packets_for(laya=agreeing_laya()))[0]
        assert codes(rep) == set() and sub(rep) == {"cross_model_agreement": "pass", "laya_aggregation_agreement": "pass"}
        assert res(rep, "G4").status.value == "pass"

    def test_article_level_laya_record_has_no_cross_model_comparison(self, cfg, ctx):
        # an article without extracted events: no company-level LLM sentiment to compare, aggregation still runs
        rep = run(cfg, ctx, packets_for(output={"events": []}, laya=agreeing_laya(), envelope=NO_EVENT))[0]
        assert rep.record_kind == "article_sentiment"
        assert sub(rep)["cross_model_agreement"].startswith("not_applicable")
        assert sub(rep)["laya_aggregation_agreement"] == "pass" and rep.decision == Decision.PASS

    def test_missing_extraction_sentiment_is_not_evaluated(self, cfg, ctx):
        rep = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity=None), laya=agreeing_laya()))[0]
        assert sub(rep)["cross_model_agreement"].startswith("not_evaluated")
        assert "missing_required_field" in codes(rep, "G1")

    def test_multiple_events_are_compared_per_unit(self, cfg, ctx):
        ev2 = make_event(event_type="earnings", event_status="announced", evidence_text=EVIDENCE2,
                         affected_companies=[make_company(sentiment_polarity="positive", sentiment_intensity=0.4)])
        reps = run(cfg, ctx, packets_for(output={"events": [make_event(), ev2]}, laya=agreeing_laya()))
        assert [sub(r)["cross_model_agreement"] for r in reps] == ["pass", "pass"]

    def test_mixed_target_article_is_not_comparable(self, cfg, ctx):
        cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "context"
        without_mention_check(cfg)              # fixture text does not name every target company
        ev = make_event(affected_companies=[make_company(), make_company(company_id=GB, sentiment_polarity="negative",
                                                                         sentiment_intensity=-0.5)])
        reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, GB]), laya=agreeing_laya()))
        assert all(sub(r)["cross_model_agreement"].startswith("not_applicable") for r in reps)
        assert all(r.decision == Decision.PASS for r in reps)

    def test_laya_aggregation_disagreement_flags_without_affecting_the_decision(self, cfg, ctx):
        rep = run(cfg, ctx, packets_for(laya=disagreeing_laya()))[0]
        assert sub(rep)["laya_aggregation_agreement"] == "flag" and rep.decision == Decision.PASS

    def test_g4_subcheck_metrics_never_count_not_applicable_as_agreement(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for(laya=agreeing_laya()) +
                   packets_for(output={"events": []}, article=make_article(article_id="X9"),
                               laya=dict(agreeing_laya(), article_id="X9")))
        m = label_free_metrics(reps)["g4_subchecks"]
        assert m["cross_model_agreement"] == {"executed": 1, "pass": 1, "flag": 0, "not_applicable": 1,
                                              "not_evaluated": 0, "absent": 0, "agreement_rate": 1.0}
        assert m["laya_aggregation_agreement"]["executed"] == 2

    def test_laya_optional_by_default(self, base_cfg):
        assert base_cfg["guardrails"]["G1_schema"]["laya_required"] is False

    def test_laya_required_makes_a_missing_record_review(self, cfg, ctx):
        cfg["guardrails"]["G1_schema"]["laya_required"] = True
        [rep] = evaluate_packets(packets_for(laya=None), cfg, ctx)
        assert "missing_laya_record" in codes(rep, "G1") and rep.decision == Decision.REVIEW
        [ok] = evaluate_packets(packets_for(), cfg, ctx)
        assert ok.decision == Decision.PASS

    def test_laya_file_supplied_but_record_missing_is_flagged(self, tmp_path):
        a, e = inputs(tmp_path)
        lay = wj(tmp_path / "l.jsonl", [dict(make_laya(), article_id="OTHER")])
        r = evaluate_files(a, e, tmp_path / "out", laya_path=lay, aliases_path=[ALIAS_CSV])
        rep = r["reports"][0]
        assert "laya_record_missing" in rep.conflict_flags and rep.decision == Decision.REVIEW            # v1.4
        assert codes(rep) == {"missing_laya_record"} and rep.reason_type == "missing_information"
        assert rep.vector_9d["D7_positive_probability"] is None          # never fabricated
        r2 = evaluate_files(a, e, tmp_path / "out2", aliases_path=[ALIAS_CSV])
        assert "laya_record_missing" not in r2["reports"][0].conflict_flags   # no Laya file: nothing expected

    def test_laya_required_must_be_boolean(self):
        with pytest.raises(ConfigError, match="laya_required"):
            load_config(overrides={"guardrails": {"G1_schema": {"laya_required": "yes"}}})

    def test_valid_laya_record_has_no_issues_and_tie_break_is_respected(self):
        assert validate_laya_record(full_laya()) == []            # 1-1 tie -> negative (neutral > negative > positive)
        d = laya_diagnostics(full_laya())
        assert d["methods_agree_recomputed"] is False and d["methods_agree_reported"] is False
        assert d["jensen_shannon_max"] is not None and d["chunk_count"] == 2

    @pytest.mark.parametrize("mutate,code", [
        (lambda r: r.update(methods_agree=True), "methods_agree_incorrect"),
        (lambda r: r.update(chunk_count=3), "vote_count_mismatch"),
        (lambda r: r["aggregation_results"]["majority_vote"].update(predicted_sentiment="positive"),
         "majority_vote_label_mismatch"),
        (lambda r: r.update(sentiment_positive_probability=0.59, sentiment_neutral_probability=0.11),
         "selected_method_mismatch"),
        (lambda r: r.update(aggregation_method="median"), "unknown_aggregation_method"),      # G1-25
        (lambda r: (r.update(aggregation_method="majority_vote"), r["aggregation_results"].pop("majority_vote")),
         "selected_method_missing"),
        (lambda r: r.update(chunk_count=0), "invalid_chunk_count"),
        (lambda r: r.update(processing_status="failed"), "laya_not_successful"),
        (lambda r: r.update(sentiment_positive_probability=0.7), "probabilities_do_not_sum_to_one"),
    ])
    def test_incorrect_laya_aggregation_metadata(self, mutate, code):
        r = full_laya()
        mutate(r)
        assert code in {c for c, _, _ in validate_laya_record(r)}

    def test_laya_errors_go_through_g1_and_disagreement_only_flags(self, cfg, ctx):
        [rep] = evaluate_packets(packets_for(laya=full_laya(methods_agree=True)), cfg, ctx)
        assert "methods_agree_incorrect" in {e.code for e in rep.errors} and rep.decision == Decision.REVIEW
        [rep] = evaluate_packets(packets_for(laya=full_laya()), cfg, ctx)
        assert "laya_aggregation_methods_disagree" in rep.conflict_flags and rep.decision == Decision.PASS
        g6 = next(r for r in rep.results if r.guardrail == "G6")
        assert g6.details["laya"]["top2_margin"] == pytest.approx(0.3) and g6.details["threshold_provisional"]
        assert g6.details["calibration_status"].startswith("deferred")

    def test_invalid_polarity_does_not_make_the_article_mixed_for_g4(self, cfg, ctx):
        bad = make_event(affected_companies=[make_company(sentiment_polarity="bullish")])
        good = make_event(event_type="earnings", evidence_text=make_event()["evidence_text"][:60])
        reps = evaluate_packets(packets_for(output={"events": [bad, good]}), cfg, ctx)
        assert reps[0].decision == Decision.REVIEW and "invalid_category" in codes(reps[0], "G1")
        sub = res(reps[1], "G4").details["subchecks"]
        assert sub["cross_model_agreement"] == "pass"


# ===================================================================================================================
class TestG5FinancialLogicDisabled:
    """G5: disabled in production (never affects a decision); the deferred research engine is still unit-tested because
    its code ships with the layer."""

    def test_g5_contradiction_case_does_not_affect_the_decision(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        # "profit fell" + positive polarity would be a hard G5 contradiction. G5 is deferred:
        # the engine is not executed and cannot influence the decision; G1/G3 stay active.
        cfg["guardrails"]["G4_independent_signals"]["quote_contradicts_sentiment"] = "off"      # v1.6 rule of G4
        ev_text = "تراجع صافي أرباح الشركة خلال الربع الأول"
        art = make_article(article_text="خبر\n" + ev_text + " مقارنة بالعام الماضي")
        [rep] = run(cfg, ctx, packets_for(make_event(evidence_text=ev_text, event_type="earnings",
                                                     event_status="completed"), article=art))
        assert status(rep, "G5") == "disabled" and rep.decision == Decision.PASS
        assert "financial_direction_contradiction" not in codes(rep)
        g5 = next(r for r in rep.results if r.guardrail == "G5")
        assert g5.details["executed"] is False and g5.details["affects_decision"] is False and not g5.mandatory

    def test_g5_ambiguity_case_is_not_flagged(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        ev_text = "لم ترتفع خسائر الشركة خلال الربع الأول من العام"
        art = make_article(article_text="خبر\n" + ev_text)
        [rep] = run(cfg, ctx, packets_for(make_event(evidence_text=ev_text), article=art))
        assert "financial_logic_ambiguous" not in rep.conflict_flags and rep.decision == Decision.PASS

    def test_disabling_g5_does_not_disable_other_guardrails(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(make_event(confidence=0.2, evidence_text="نص غير موجود في المقال إطلاقا"),
                                          company=make_company(sentiment_polarity="neutral", sentiment_intensity=0.3)))
        assert {"low_confidence", "evidence_not_in_article", "polarity_intensity_mismatch"} <= codes(rep)
        assert status(rep, "G5") == "disabled" and rep.decision == Decision.REVIEW

    @pytest.mark.parametrize("text,pol,outcome,sev", [
        (PROFIT_UP, "positive", CONSISTENT, None),
        (PROFIT_UP, "negative", CONTRADICTION, "hard"),
        (PROFIT_DOWN, "negative", CONSISTENT, None),
        (PROFIT_DOWN, "positive", CONTRADICTION, "hard"),
        (LOSS_UP, "negative", CONSISTENT, None),
        (LOSS_UP, "positive", CONTRADICTION, "hard"),
        (LOSS_DOWN, "positive", CONSISTENT, None),               # losses narrowing is positive
        (LOSS_DOWN, "negative", CONTRADICTION, "hard"),
        ("الشركة تحولت إلى الربحية في الربع الثاني", "positive", CONSISTENT, None),
        ("الشركة تحولت إلى الربحية في الربع الثاني", "negative", CONTRADICTION, "hard"),
    ])
    def test_profit_and_loss_rules(self, text, pol, outcome, sev):
        r = fl(text, pol)
        assert (r.outcome, r.severity) == (outcome, sev)

    def test_revenue_is_not_profit_soft_only(self):
        r = fl("ارتفعت إيرادات الشركة بنسبة 30%", "negative")
        assert r.outcome == CONTRADICTION and r.severity == "soft"
        assert fl("ارتفعت إيرادات الشركة بنسبة 30%", "positive").outcome == CONSISTENT

    def test_revenue_up_profit_down_follows_the_hard_rule(self):
        r = fl("ارتفعت الإيرادات بينما تراجع صافي الربح", "negative")
        assert r.outcome == CONSISTENT and "mixed_signals" in r.flags
        r = fl("ارتفعت الإيرادات بينما تراجع صافي الربح", "positive")
        assert r.outcome == CONTRADICTION and r.severity == "hard"

    def test_costs_up_is_soft_negative(self):
        r = fl("ارتفاع تكاليف الإنتاج خلال الفترة", "positive")
        assert r.outcome == CONTRADICTION and r.severity == "soft"
        assert fl("انخفاض تكاليف التشغيل", "positive").outcome == CONSISTENT

    def test_debt_is_not_automatically_negative(self):
        assert fl("زيادة مديونية الشركة لتمويل التوسعات", "positive").outcome == AMBIGUOUS
        assert fl("زيادة مديونية الشركة لتمويل التوسعات", "negative").outcome == AMBIGUOUS
        r = fl("سداد الشركة لقروض بقيمة مليار جنيه", "negative")
        assert r.outcome == CONTRADICTION and r.severity == "soft"

    def test_dividends_are_soft(self):
        r = fl("قررت الشركة إلغاء توزيعات الأرباح", "positive")
        assert r.outcome == CONTRADICTION and r.severity == "soft"
        assert all(s["variable"] != "profit" for s in r.signals)   # "توزيعات الأرباح" is a dividend, not profit

    @pytest.mark.parametrize("pol", ["positive", "negative"])
    def test_negation_is_not_inversion(self, pol):
        r = fl("لم ترتفع أرباح الشركة خلال الربع", pol)
        assert r.outcome == AMBIGUOUS and "FL-11" in r.rules_fired

    def test_expected_is_not_confirmed(self):
        r = fl("تتوقع الشركة ارتفاع أرباحها خلال العام المقبل", "negative")
        assert r.outcome == CONTRADICTION and r.severity == "soft" and "expected_not_confirmed" in r.flags
        r = fl(PROFIT_UP, "negative", event_type="financial_guidance")
        assert r.severity == "soft"

    def test_conditional_is_ambiguous(self):
        assert fl("إذا ارتفعت أرباح الشركة فستوزع كوبون", "negative").outcome == AMBIGUOUS

    def test_interest_rate_needs_exposure(self):
        text = "رفع البنك المركزي سعر الفائدة بواقع 200 نقطة أساس"
        r = fl(text, "negative")
        assert r.outcome == AMBIGUOUS and "exposure_unknown" in r.flags
        assert fl(text, "negative", exposures={"interest_rate": "net_borrower"}).outcome == CONSISTENT
        r = fl(text, "positive", exposures={"interest_rate": "net_borrower"})
        assert r.outcome == CONTRADICTION and r.severity == "soft"
        assert fl(text, "positive", exposures={"interest_rate": "net_lender"}).outcome == CONSISTENT

    def test_fx_and_commodities_need_exposure(self):
        fx = "ارتفاع سعر الدولار أمام الجنيه"
        assert fl(fx, "positive").outcome == AMBIGUOUS
        assert fl(fx, "positive", exposures={"fx": "exporter"}).outcome == CONSISTENT
        assert fl(fx, "negative", exposures={"fx": "importer"}).outcome == CONSISTENT
        com = "ارتفاع أسعار الأسمدة عالميا"
        assert fl(com, "positive").outcome == AMBIGUOUS
        assert fl(com, "positive", exposures={"commodity": "producer"}).outcome == CONSISTENT
        assert fl(com, "positive", exposures={"commodity": "consumer"}).severity == "soft"

    def test_opposite_hard_signals_are_mixed(self):
        r = fl("ارتفاع أرباح الشركة وارتفاع خسائر الشركة التابعة", "positive")
        assert r.outcome == AMBIGUOUS and "mixed_signals" in r.flags

    def test_neutral_with_directional_evidence_is_recorded_not_rejected(self):
        r = fl(PROFIT_UP, "neutral")
        assert r.outcome == AMBIGUOUS and "neutral_despite_directional_evidence" in r.flags

    def test_company_impact_vs_article_sentiment(self):
        # A competitor's profit drop reported in the evidence: an indirect relation downgrades to soft.
        r = fl("تراجعت أرباح المنافس الرئيسي في السوق", "positive", relation="indirect")
        assert r.outcome == CONTRADICTION and r.severity == "soft"
        r = fl(PROFIT_DOWN, "positive", target_aliases=["ابوقير"])
        assert r.severity == "soft"                               # target not named in the evidence

    def test_no_financial_variable_is_not_applicable(self):
        assert fl("عقد مجلس الإدارة اجتماعه الدوري لمناقشة جدول الأعمال", "positive").outcome == NOT_APPLICABLE

    def test_rule_inventory_is_complete(self):
        ids = [r["id"] for r in RULES]
        assert ids == [f"FL-{i:02d}" for i in range(1, 17)]
        assert all({"principle", "variables", "severity", "exceptions", "ambiguity"} <= set(r) for r in RULES)

    @pytest.mark.parametrize("text", BASES)
    @pytest.mark.parametrize("pol", ["positive", "negative", "neutral"])
    def test_mr_irrelevant_context_and_numbers_do_not_change_outcome(self, text, pol):
        base = fl(text, pol).outcome
        assert fl("وفقا للبيان الصادر اليوم " + text, pol).outcome == base
        assert fl(text.replace("20", "35").replace("15", "40").replace("30", "12"), pol).outcome == base
        assert fl(text.replace("أ", "ا").replace("إ", "ا"), pol).outcome == base

    @pytest.mark.parametrize("up,down", [(PROFIT_UP, "تراجع صافي أرباح الشركة بنسبة 20% خلال الربع الأول"),
                                         (LOSS_UP, LOSS_DOWN)])
    def test_mr_flipping_direction_flips_hard_outcome(self, up, down):
        for pol in ("positive", "negative"):
            a, b = fl(up, pol).outcome, fl(down, pol).outcome
            assert {a, b} == {CONSISTENT, CONTRADICTION}

    def test_mr_swapping_profit_and_loss_flips_implication(self):
        assert fl("ارتفاع أرباح الشركة", "positive").outcome == CONSISTENT
        assert fl("ارتفاع خسائر الشركة", "positive").outcome == CONTRADICTION

    @pytest.mark.parametrize("text", BASES)
    @pytest.mark.parametrize("pol", ["positive", "negative"])
    def test_mr_negation_and_modality_never_create_a_hard_contradiction(self, text, pol):
        assert fl("لم " + text, pol).severity != "hard"
        assert fl("من المتوقع " + text, pol).severity != "hard"
        assert fl("في حال " + text, pol).outcome in (AMBIGUOUS, NOT_APPLICABLE)

    def test_production_config_never_executes_the_engine(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "flag"      # G5 only
        rep = evaluate_packets(packets_for(make_event(evidence_text=PROFIT_UP),
                                           article=make_article(article_text="خبر\n" + PROFIT_UP),
                                           company={"company_id": "EGXCO_EGS38191C010", "sentiment_polarity": "negative",
                                                    "sentiment_intensity": -0.5}), cfg, ctx)[0]
        g5 = next(r for r in rep.results if r.guardrail == "G5")
        assert g5.status.value == "disabled" and "logic_outcome" not in g5.details and rep.decision == Decision.PASS

    def test_config_refuses_enabling_g5_while_deferred(self):
        from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
        with pytest.raises(ConfigError):
            load_config(overrides={"guardrails": {"G5_financial_logic": {"enabled": True}}})

    def test_hard_contradiction_goes_to_review_and_prediction_is_unchanged(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        rep = _run(cfg, ctx, PROFIT_UP, "negative")
        assert rep.decision == Decision.REVIEW and "financial_direction_contradiction" in {e.code for e in rep.errors}
        assert rep.vector_9d["D1_sentiment_polarity"] == "negative"          # validated, not rewritten
        g5 = next(r for r in rep.results if r.guardrail == "G5")
        assert g5.details["logic_outcome"] == CONTRADICTION and "FL-01" in g5.details["rules_fired"]

    def test_soft_contradiction_and_ambiguity_do_not_block(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "flag"      # G5 only
        rep = _run(cfg, ctx, "ارتفعت إيرادات الشركة بنسبة 30%", "negative")
        assert rep.decision == Decision.PASS and "soft_financial_contradiction" in rep.conflict_flags
        rep = _run(cfg, ctx, "رفع البنك المركزي سعر الفائدة", "negative")
        assert rep.decision == Decision.PASS and "financial_logic_ambiguous" in rep.conflict_flags

    def test_exposure_context_is_used_when_supplied(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        rep = _run(cfg, {**ctx, "company_exposures": {"EGXCO_EGS38191C010": {"interest_rate": "net_borrower"}}},
                   "رفع البنك المركزي سعر الفائدة", "positive")
        assert "soft_financial_contradiction" in rep.conflict_flags and rep.decision == Decision.PASS


# ===================================================================================================================
class TestG6ConfidenceAndReliability:
    """G6: provisional, configurable confidence threshold; Laya diagnostics; no calibration claim."""

    def test_threshold_applies_to_the_article_confidence(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for(output={"events": [make_event(confidence=0.3),
                                                            make_event(event_type="earnings", confidence=0.6)]}))
        # mean 0.45 < 0.5: every unit of the article is REVIEW (one article-level value, threshold unchanged)
        assert all("low_confidence" in codes(r, "G6") and r.decision == Decision.REVIEW for r in reps)
        g6 = res(reps[0], "G6")
        assert g6.details["confidence_scope"] == "article" and g6.details["confidence_source"] == "event_mean"
        assert g6.details["threshold"] == 0.5 and g6.details["calibrated"] is False
        [rep] = run(cfg, ctx, packets_for(output={"events": [make_event(confidence=0.3)], "confidence": 0.5}))
        assert "low_confidence" not in codes(rep) and rep.decision == Decision.PASS

    def test_laya_only_record_has_no_llm_confidence(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(output={"events": [], "confidence": 0.9}))
        assert status(rep, "G6") == "not_applicable" and rep.raw_confidence is None
        assert rep.confidence_scope is None and rep.vector_9d["D6_confidence"] is None

    def test_low_confidence_never_overridden_and_high_confidence_does_not_rescue(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(make_event(confidence=0.2)))
        assert "low_confidence" in codes(rep) and rep.decision == Decision.REVIEW
        [rep] = run(cfg, ctx, packets_for(make_event(confidence=1.0, evidence_text="نص غير موجود في المقال إطلاقا")))
        assert rep.decision == Decision.REVIEW

    def test_g6_threshold_is_configurable_and_not_calibrated(self, ctx):
        cfg = load_config(overrides={"guardrails": {"G6_confidence": {"min_confidence": 0.95}}})
        [rep] = evaluate_packets(packets_for(make_event(confidence=0.9)), cfg, ctx)
        g6 = res(rep, "G6")
        assert g6.details["threshold"] == 0.95 and rep.decision == Decision.REVIEW
        assert rep.confidence_is_calibrated is False and "not calibrated" in g6.details["note"]

    def test_diagnostic_formulas_by_hand(self):
        p = (0.7, 0.2, 0.1)
        h = -(0.7 * math.log(0.7) + 0.2 * math.log(0.2) + 0.1 * math.log(0.1))
        assert entropy(p) == pytest.approx(h) and normalized_entropy(p) == pytest.approx(h / math.log(3))
        assert top2_margin(p) == pytest.approx(0.5)
        assert jensen_shannon(p, p) == pytest.approx(0) and jensen_shannon((1, 0, 0), (0, 1, 0)) == pytest.approx(1)
        assert normalized_entropy((1 / 3,) * 3) == pytest.approx(1) and entropy(None) is None

    def test_high_laya_confidence_does_not_rescue_structural_failure(self, cfg, ctx):
        [rep] = evaluate_packets(packets_for(make_event(event_type="lottery"), laya=make_laya(0.98, 0.01, 0.01)), cfg, ctx)
        assert rep.decision == Decision.REVIEW


# ===================================================================================================================
class TestG7TemporalValidation:
    """G7: trading calendar, decision cutoff, look-ahead, holidays, session hours and timezone handling."""

    def test_temporal_rules(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(article=make_article(published_at="2027-01-01T10:00:00+02:00",
                                                               effective_trade_date="2027-01-01")))
        assert "published_in_future" in codes(rep) and rep.decision == Decision.REJECT
        # 15:00 Cairo is after the 14:30 cutoff, so the same day is look-ahead
        [rep] = run(cfg, ctx, packets_for(article=make_article(published_at="2021-09-01T15:00:00+02:00")))
        assert "effective_date_lookahead" in codes(rep) and rep.reason_type == "invalid_data"
        [rep] = run(cfg, ctx, packets_for(article=make_article(published_at="not a date")))
        assert "invalid_published_at" in codes(rep)
        [rep] = run(cfg, ctx, packets_for(), decision_cutoff=make_dt("2021-08-31T00:00:00+02:00"))
        assert "after_decision_cutoff" in codes(rep)

    @pytest.mark.parametrize("pub,etd,decision,code,klass", [
        ("2022-06-07T10:00:00+02:00", "2022-06-07", "PASS", None, "same_session"),                  # before cutoff
        ("2022-06-07T14:30:00+02:00", "2022-06-08", "PASS", None, "next_session_after_cutoff"),     # at cutoff -> next
        ("2022-06-07T14:30:00+02:00", "2022-06-07", "REJECT", "effective_date_lookahead", "lookahead_assignment"),
        ("2022-06-07T16:00:00+02:00", "2022-06-08", "PASS", None, "next_session_after_cutoff"),     # valid routing
        ("2022-06-07T16:00:00+02:00", "2022-06-07", "REJECT", "effective_date_lookahead", "lookahead_assignment"),
        ("2022-06-10T11:00:00+02:00", "2022-06-12", "PASS", None, "next_session_after_non_trading_day"),  # Friday
        ("2023-01-25T15:00:00+02:00", "2023-01-29", "PASS", None, "next_session_after_cutoff"),     # skips holiday
        ("2023-01-25T15:00:00+02:00", "2023-01-26", "REJECT", "effective_date_not_a_session", None),
        ("2022-06-07", "2022-06-08", "PASS", None, "next_session_date_only"),                        # date-only
        ("2022-06-07", "2022-06-07", "REJECT", "date_only_same_day_lookahead", "lookahead_assignment"),
        ("2022-06-07", "2022-06-06", "REJECT", "effective_date_lookahead", "lookahead_assignment"),  # date-only look-ahead regression
        ("2022-06-07T10:00:00+02:00", "2022-06-06", "REJECT", "effective_date_lookahead", "lookahead_assignment"),
    ])
    def test_g7_routing_and_lookahead(self, cfg, ctx, cal_holiday, pub, etd, decision, code, klass):
        rep, r = g7(cfg, ctx, cal_holiday, pub, etd)
        assert rep.decision.value == decision
        if code:
            assert code in codes(rep, "G7")
        else:
            assert codes(rep, "G7") == set()
        if klass:
            assert r.details["temporal_classification"] == klass

    def test_unverified_weekday_gap_is_flagged_never_a_holiday(self, cfg, ctx, cal_holiday):
        rep, r = g7(cfg, ctx, cal_holiday, "2022-07-11T15:00:00+02:00", "2022-07-13")
        assert rep.decision == Decision.PASS and "calendar_uncertain" in r.flags
        assert r.details["calendar"]["skipped_unverified_days"] == ["2022-07-12"]
        assert r.details["temporal_classification"] == "unverified_calendar_gap"
        assert cal_holiday.day_status(GAP).status == "no_session_observed"

    def test_missing_publication_date(self, cfg, ctx, cal_holiday):
        rep, r = g7(cfg, ctx, cal_holiday, None, "2022-06-07")
        assert "invalid_published_at" in codes(rep, "G7") and rep.decision == Decision.REJECT
        assert r.details["temporal_classification"] == "missing_or_invalid_temporal_information"

    @pytest.mark.parametrize("decision_at,ok", [
        ("2022-06-06T14:30:00+02:00", False),     # decision before publication day
        ("2022-06-07T09:00:00+02:00", False),     # same day, before publication time
        ("2022-06-07T12:00:00+02:00", True),
        ("2022-12-15T14:30:00+02:00", True),
        ("2023-08-31T14:30:00+02:00", True),
    ])
    def test_publication_after_the_prediction_decision_at_several_historical_dates(self, cfg, ctx, cal_holiday, decision_at, ok):
        rep, r = g7(cfg, ctx, cal_holiday, "2022-06-07T10:00:00+02:00", "2022-06-07", cutoff=decision_at)
        assert (rep.decision == Decision.PASS) is ok
        if not ok:
            assert "after_decision_cutoff" in codes(rep, "G7")
            assert r.details["temporal_classification"] == "published_after_decision"

    @pytest.mark.parametrize("utc,etd", [
        ("2022-06-07T11:45:00+00:00", "2022-06-07"),   # 13:45 Cairo (UTC+2, no DST in 2022): before the cutoff
        ("2023-07-04T11:45:00+00:00", "2023-07-05"),   # 14:45 Cairo (UTC+3, DST reinstated in 2023): next session
    ])
    def test_historical_cairo_timezone_conversion(self, cfg, ctx, cal_holiday, utc, etd):
        rep, r = g7(cfg, ctx, cal_holiday, utc, etd)
        assert rep.decision == Decision.PASS and r.details["calendar"]["effective_trade_date"] == etd

    def test_collection_after_the_decision_is_recorded_not_rejected(self, cfg, ctx, cal_holiday):
        rep, r = g7(cfg, ctx, cal_holiday, "2022-06-07T10:00:00+02:00", "2022-06-07", cutoff="2022-06-07T12:00:00+02:00",
                    collected_at="2024-01-01T10:00:00+02:00")
        assert rep.decision == Decision.PASS and "collected_after_decision_cutoff" in r.flags

    def test_after_cutoff_on_unverified_day_is_not_uncertain(self, cal_jun):
        e = cal_jun.get_effective_trade_date(datetime(2022, 6, 30, 18, 11, tzinfo=timezone.utc))      # 20:11 Cairo
        assert e.effective_trade_date == date(2022, 7, 3) and not e.uncertain and e.status == "resolved"

    def test_before_cutoff_on_unverified_day_stays_uncertain(self, cal_jun):
        e = cal_jun.get_effective_trade_date(datetime(2022, 6, 30, 8, 0, tzinfo=timezone.utc))        # 10:00 Cairo
        assert e.uncertain and e.skipped_unverified_days == ["2022-06-30"]

    def test_g7_no_flag_after_cutoff_and_lookahead_still_caught(self, cfg, ctx, cal_jun):
        art = make_article(published_at="2022-06-30T20:11:38+02:00", effective_trade_date="2022-07-03")
        [rep] = run(cfg, ctx, packets_for(article=art), trading_calendar=cal_jun)
        assert "calendar_uncertain" not in res(rep, "G7").flags and rep.decision == Decision.PASS
        art = make_article(published_at="2022-06-30T20:11:38+02:00", effective_trade_date="2022-06-30")
        [rep] = run(cfg, ctx, packets_for(article=art), trading_calendar=cal_jun)
        assert "effective_date_lookahead" in codes(rep, "G7") and rep.decision == Decision.REJECT

    def test_verified_holidays_remove_uncertainty_without_changing_the_date(self):
        s = _sessions(date(2022, 4, 1), date(2022, 5, 31), EID)
        plain = TradingCalendar(s)
        hol = TradingCalendar(s, holidays=EID)
        t = datetime(2022, 5, 2, 11, 0, tzinfo=timezone.utc)
        a, b = plain.get_effective_trade_date(t), hol.get_effective_trade_date(t)
        assert a.effective_trade_date == b.effective_trade_date == date(2022, 5, 8)
        assert a.uncertain and not b.uncertain and hol.day_status(date(2022, 5, 3)).status == "official_holiday"

    def test_holiday_that_is_an_observed_session_is_refused(self):
        with pytest.raises(ValueError, match="both observed sessions and official holidays"):
            TradingCalendar(_sessions(date(2022, 4, 1), date(2022, 5, 31)), holidays=[date(2022, 5, 2)])

    def test_official_holidays_file_is_loaded_and_recorded(self, tmp_path):
        cal = tmp_path / "sessions.csv"
        with cal.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["trade_date"])
            w.writerows([[d.isoformat()] for d in _sessions(date(2022, 4, 1), date(2022, 5, 31), EID)])
        hol = tmp_path / "holidays.csv"
        hol.write_text("date\n" + "".join(d.isoformat() + "\n" for d in EID), encoding="utf-8")
        art = make_article(published_at="2022-05-02T11:00:00+02:00", effective_trade_date="2022-05-08")
        a, e = inputs(tmp_path, [art])
        r = evaluate_files(a, e, tmp_path / "out", aliases_path=[ALIAS_CSV], trading_calendar_path=cal,
                           official_holidays_path=hol)
        rep = r["reports"][0]
        assert "calendar_uncertain" not in rep.conflict_flags and rep.decision == Decision.PASS
        assert r["run_meta"]["official_holidays"] == str(hol)
        r2 = evaluate_files(a, e, tmp_path / "out2", aliases_path=[ALIAS_CSV], trading_calendar_path=cal)
        assert "calendar_uncertain" in r2["reports"][0].conflict_flags      # unverified without the holiday list
        assert main(["--articles", str(a), "--extractions", str(e), "--aliases", str(ALIAS_CSV), "--trading-calendar",
                     str(cal), "--official-holidays", str(hol), "--out", str(tmp_path / "out3")]) == 0

    @pytest.mark.parametrize("hm,flag,eff", [
        ((13, 29), False, date(2022, 4, 4)),       # before the Ramadan close
        ((13, 30), True, date(2022, 4, 4)),        # exactly at the verified close: same session by the cutoff rule
        ((14, 29), True, date(2022, 4, 4)),
        ((14, 30), False, date(2022, 4, 5)),       # exactly at the decision cutoff -> next session
    ])
    def test_ramadan_close_before_the_cutoff_is_flagged_not_rerouted(self, cfg, ctx, hm, flag, eff):
        cal = TradingCalendar(_sessions(date(2022, 3, 1), date(2022, 5, 31)), session_hours=RAMADAN)
        pub = f"2022-04-04T{hm[0]:02d}:{hm[1]:02d}:00+02:00"
        [rep] = evaluate_packets(packets_for(article=make_article(published_at=pub, effective_trade_date=eff.isoformat())),
                                 cfg, {**ctx, "trading_calendar": cal})
        assert ("published_after_session_close" in rep.conflict_flags) is flag
        # v1.5: held for a person (never a REJECT), the date is not rerouted
        assert rep.decision == (Decision.REVIEW if flag else Decision.PASS)
        assert {e.code for e in rep.errors} == ({"effective_date_after_close"} if flag else set())
        assert res(rep, "G7").details["calendar"]["effective_trade_date"] == eff.isoformat()

    def test_provisional_session_hours_never_raise_the_close_flag(self, cfg, ctx):
        cal = TradingCalendar(_sessions(date(2022, 3, 1), date(2022, 5, 31)))       # default hours are provisional
        art = make_article(published_at="2022-04-04T14:00:00+02:00", effective_trade_date="2022-04-04")
        [rep] = evaluate_packets(packets_for(article=art), cfg, {**ctx, "trading_calendar": cal})
        assert "published_after_session_close" not in rep.conflict_flags

    def test_shipped_config_session_hours_cover_ramadan_2022(self, base_cfg):
        cal = TradingCalendar([date(2022, 4, 4), date(2022, 6, 7)], session_hours=base_cfg["trading_calendar"]["session_hours"])
        assert cal.get_session_close(date(2022, 4, 4)).strftime("%H:%M") == "13:30"
        assert cal.get_session_close(date(2022, 6, 7)).strftime("%H:%M") == "14:30"
        assert not cal.session_hours_provisional(date(2022, 4, 4))

    def test_decision_cutoff_is_configurable_and_recorded(self, tmp_path):
        ov = {"guardrails": {"G7_temporal_and_duplicates": {"session_cutoff_local": "13:30"}},
              "trading_calendar": {"ranking_cutoff": "13:30"}}
        cfg = load_config(overrides=ov)
        assert cfg["guardrails"]["G7_temporal_and_duplicates"]["session_cutoff_local"] == "13:30"
        art = make_article(published_at="2021-09-01T13:45:00+02:00", effective_trade_date="2021-09-01")
        [rep] = evaluate_packets(packets_for(article=art), cfg, {"company_aliases": ALIASES})
        assert "effective_date_lookahead" in codes(rep, "G7")              # 13:45 is after a 13:30 cutoff
        r = evaluate_files(*inputs(tmp_path), tmp_path / "out", aliases_path=[ALIAS_CSV], overrides=ov,
                           decision_cutoff="2026-01-01T13:30:00+02:00")
        assert r["run_meta"]["session_cutoff_local"] == "13:30" and r["run_meta"]["market_timezone"] == "Africa/Cairo"
        assert r["run_meta"]["decision_cutoff"] == "2026-01-01T13:30:00+02:00"
        assert r["manifest"]["session_cutoff_local"] == "13:30"

    def test_mismatched_cutoffs_are_refused(self):
        with pytest.raises(ConfigError, match="one decision cutoff"):
            load_config(overrides={"guardrails": {"G7_temporal_and_duplicates": {"session_cutoff_local": "13:30"}}})

    def test_invalid_session_hours_are_refused(self):
        with pytest.raises(ConfigError, match="session_hours"):
            load_config(overrides={"trading_calendar": {"session_hours": [{"open": "10:00", "close": "2pm"}]}})

    @pytest.mark.parametrize("pub,eff", [
        ("2021-09-02T09:00:00+00:00", "2021-09-02"),     # 11:00 Cairo (UTC+2, no DST in 2021-2022): same session
        ("2021-09-02T12:30:00+00:00", "2021-09-05"),     # 14:30 Cairo exactly: next session (Thu -> Sun)
    ])
    def test_utc_timestamps_are_converted_to_cairo(self, cfg, ctx, pub, eff):
        cal = TradingCalendar(_sessions(date(2021, 8, 1), date(2021, 9, 30)))
        [rep] = evaluate_packets(packets_for(article=make_article(published_at=pub, effective_trade_date=eff)),
                                 cfg, {**ctx, "trading_calendar": cal})
        assert res(rep, "G7").details["calendar"]["effective_trade_date"] == eff and rep.decision == Decision.PASS

    def test_day_status(self, cal_dst):
        assert cal_dst.is_trading_day(date(2022, 6, 5)) is True                 # Sunday
        st = cal_dst.day_status(date(2022, 6, 3))                               # Friday
        assert st.status == "weekend" and st.is_trading_day is False and not st.uncertain
        st = cal_dst.day_status(date(2022, 7, 11))                              # weekday without data
        assert st.status == "no_session_observed" and st.uncertain           # not declared a holiday
        assert cal_dst.is_trading_day(date(2021, 1, 3)) is None                 # outside coverage

    def test_next_previous(self, cal_dst):
        assert cal_dst.next_trading_day(date(2022, 6, 2)) == date(2022, 6, 5)   # Thu -> Sun
        assert cal_dst.previous_trading_day(date(2022, 6, 5)) == date(2022, 6, 2)
        assert cal_dst.next_trading_day(date(2023, 7, 31)) is None              # beyond coverage: no invented date

    @pytest.mark.parametrize("ts,expected,basis", [
        (cairo(2022, 6, 5, 10, 0), date(2022, 6, 5), "timestamp_before_cutoff"),
        (cairo(2022, 6, 5, 14, 29), date(2022, 6, 5), "timestamp_before_cutoff"),
        (cairo(2022, 6, 5, 14, 30), date(2022, 6, 6), "timestamp_after_cutoff"),   # at the cutoff -> next session
        (cairo(2022, 6, 2, 15, 0), date(2022, 6, 5), "timestamp_after_cutoff"),    # Thu after cutoff -> Sun
        (cairo(2022, 6, 3, 9, 0), date(2022, 6, 5), "non_trading_day"),           # Friday -> Sun
        (cairo(2022, 6, 5, 7, 0), date(2022, 6, 5), "timestamp_before_cutoff"),    # before the open
    ])
    def test_effective_trade_date(self, cal_dst, ts, expected, basis):
        e = cal_dst.get_effective_trade_date(ts)
        assert (e.effective_trade_date, e.basis, e.status) == (expected, basis, "resolved")

    def test_consecutive_closures_are_uncertain(self, cal_dst):
        e = cal_dst.get_effective_trade_date(cairo(2022, 7, 7, 15, 0))           # Thu after cutoff, then Fri-Sat + gap
        assert e.effective_trade_date == date(2022, 7, 13) and e.status == "uncertain"
        assert e.skipped_unverified_days == ["2022-07-10", "2022-07-11", "2022-07-12"]

    def test_date_only_and_invalid_inputs(self, cal_dst):
        e = cal_dst.get_effective_trade_date(published_date=date(2022, 6, 6))
        assert e.effective_trade_date == date(2022, 6, 7) and e.basis == "date_only"   # conservative
        assert cal_dst.get_effective_trade_date(datetime(2022, 6, 5, 10, 0)).status == "invalid_input"   # naive
        assert cal_dst.get_effective_trade_date().status == "invalid_input"
        assert cal_dst.get_effective_trade_date(cairo(2020, 1, 5, 10, 0)).status == "outside_coverage"

    def test_historical_utc_offsets_are_used(self, cal_dst):
        # 2022: no DST in Egypt (UTC+2); 2023: DST reinstated (UTC+3). Same UTC clock, different sessions.
        assert cal_dst.get_effective_trade_date(datetime(2022, 7, 5, 11, 40, tzinfo=timezone.utc)).effective_trade_date \
            == date(2022, 7, 5)                                             # 13:40 local (UTC+2) -> same session
        assert cal_dst.get_effective_trade_date(datetime(2023, 7, 5, 11, 40, tzinfo=timezone.utc)).effective_trade_date \
            == date(2023, 7, 6)                                             # 14:40 local (UTC+3) -> next session
        assert datetime(2014, 7, 10, 12, tzinfo=CAIRO).utcoffset() == timedelta(hours=2)   # Ramadan DST break
        assert datetime(2014, 6, 1, 12, tzinfo=CAIRO).utcoffset() == timedelta(hours=3)

    def test_sessions_and_availability(self, cal_dst):
        assert cal_dst.get_session_open(date(2022, 6, 5)) == cairo(2022, 6, 5, 10, 0)
        assert cal_dst.get_session_close(date(2022, 6, 3)) is None              # weekend
        assert cal_dst.session_hours_provisional(date(2022, 6, 5))
        v = cal_dst.validate_information_availability(cairo(2022, 6, 5, 15, 0), date(2022, 6, 5))
        assert v["available"] is False and v["effective_trade_date"] == "2022-06-06"
        v = cal_dst.validate_information_availability(cairo(2020, 1, 5, 15, 0), date(2020, 1, 6))
        assert v["available"] is None and v["uncertain"]

    def test_constructors_and_guards(self, tmp_path):
        p = tmp_path / "egx.csv"
        p.write_text("date,Price\n2022-06-05,1\n2022-06-06,2\n", encoding="utf-8")
        c = TradingCalendar.from_csv(p)
        assert c.coverage_start == date(2022, 6, 5) and c.source == "csv:egx.csv"
        with pytest.raises(ValueError):
            TradingCalendar({date(2022, 6, 5)}, holidays={date(2022, 6, 5)})
        with pytest.raises(ValueError):
            TradingCalendar(set())
        assert TradingCalendar.from_config({"source": "none"}) is None

    def test_g7_rejects_weekend_effective_date(self, cfg, ctx, cal_dst):
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-06-02T15:00:00+02:00", effective_trade_date="2022-06-10")
        assert "effective_date_not_a_session" in {e.code for e in g7.errors}

    def test_g7_date_only_publication_is_conservative(self, cfg, ctx, cal_dst):
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-06-06", effective_trade_date="2022-06-06")
        assert "date_only_same_day_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-06-06", effective_trade_date="2022-06-07")
        assert rep.decision == Decision.PASS and "date_only_publication" in g7.flags

    def test_g7_date_only_effective_date_before_the_publication_day_is_definite_lookahead(self, cfg, ctx, cal_dst):
        # An effective date BEFORE a date-only publication is not the ambiguous same-day case
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-06-06", effective_trade_date="2022-06-05")
        assert "effective_date_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT
        cfg["guardrails"]["G7_temporal_and_duplicates"]["date_only_policy"] = "flag"
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-06-06", effective_trade_date="2022-06-05")
        assert "effective_date_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT

    def test_g7_date_only_flag_policy(self, cfg, ctx, cal_dst):
        cfg["guardrails"]["G7_temporal_and_duplicates"]["date_only_policy"] = "flag"
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-06-06", effective_trade_date="2022-06-06")
        assert "date_only_possible_lookahead" in g7.flags and not g7.errors

    def test_g7_uncertain_and_outside_coverage_are_flags(self, cfg, ctx, cal_dst):
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2022-07-07T15:00:00+02:00", effective_trade_date="2022-07-13")
        assert "calendar_uncertain" in g7.flags and rep.decision == Decision.PASS
        rep, g7 = _g7(cfg, ctx, cal_dst, published_at="2021-09-01T10:00:00+02:00", effective_trade_date="2021-09-01")
        assert "calendar_cannot_verify" in g7.flags and g7.details["calendar"]["status"] == "outside_coverage"
        assert rep.decision == Decision.PASS                                # falls back to the lower bound

    def test_g7_lower_bound_without_calendar_uses_at_or_after_cutoff(self, cfg, ctx):
        rep = evaluate_packets(packets_for(article=make_article(published_at="2021-09-01T14:30:00+02:00",
                                                                effective_trade_date="2021-09-01")), cfg, ctx)[0]
        assert "effective_date_lookahead" in {e.code for e in rep.errors}

    def test_effective_date_on_an_unverified_gap_day_is_flagged_not_rejected(self, cfg, ctx, cal_gap):
        rep, g = g7_run(cfg, ctx, cal_gap, "2022-07-11T16:00:00+02:00", GAP.isoformat())
        assert rep.decision == Decision.PASS
        assert "effective_date_lookahead" not in codes(rep, "G7")
        assert {"calendar_uncertain", "effective_date_session_unverified"} <= set(g.flags)
        assert g.details["temporal_classification"] == "unverified_calendar_gap"

    @pytest.mark.parametrize("pub,etd", [
        ("2022-07-11T16:00:00+02:00", "2022-07-11"),     # after the cutoff, assigned the same day: still look-ahead
        ("2022-07-12T16:00:00+02:00", "2022-07-11"),     # before the publication day: still look-ahead
    ])
    def test_lookahead_is_still_rejected_around_an_unverified_gap(self, cfg, ctx, cal_gap, pub, etd):
        rep, _ = g7_run(cfg, ctx, cal_gap, pub, etd)
        assert rep.decision == Decision.REJECT and "effective_date_lookahead" in codes(rep, "G7")

    def test_calendar_next_session_after_a_gap_still_passes(self, cfg, ctx, cal_gap):
        rep, g = g7_run(cfg, ctx, cal_gap, "2022-07-11T16:00:00+02:00", "2022-07-13")
        assert rep.decision == Decision.PASS and "calendar_uncertain" in g.flags


# ===================================================================================================================
class TestG8AuditAndTraceability:
    """G8: metrics, reports, audit log, evaluation_id, report schema."""

    def test_metrics_use_applicable_denominators(self, cfg, ctx, resolver):
        reps = run(cfg, ctx, packets_for() + packets_for(output={"events": []}, article=make_article(article_id="X2"),
                                                        laya=dict(make_laya(), article_id="X2")),
                   company_resolver=resolver)
        m = label_free_metrics(reps, n_input_articles=2)
        assert m["n_event_company_units"] == 1 and m["n_article_level_units"] == 1 and m["n_events"] == 1
        assert m["company_id_resolution"] == {"attempted": 1, "resolved": 1, "rate": 1.0}
        assert m["per_guardrail"]["G2"]["passed"] == 1 and m["per_guardrail"]["G2"]["not_applicable"] == 1
        assert m["llm_laya_agreement"]["comparable"] == 1           # the article-level record is not comparable
        assert m["per_guardrail"]["G5"]["disabled"] == 2 and m["per_guardrail"]["G5"]["passed"] == 0
        eg = m["entity_grounding"]
        assert eg["poc_universe"] == {"eligible": 1, "evaluated": 1, "passed": 1, "failed": 0,
                                      "not_evaluated": 0, "rate": 1.0}
        assert eg["entity_mention"]["evaluated"] == 1 and eg["entity_mention"]["passed"] == 1
        assert m["per_guardrail"]["G8"]["evaluated"] == 2          # logged counts as executed
        assert m["units_by_input_provenance"] == {"real": 2} and m["out_of_scope_units"] == 0
        assert set(m["breakdowns"]) >= {"by_company", "by_event_type", "by_event_status", "by_time_horizon",
                                        "by_model_version", "by_input_provenance", "by_error_class"}
        assert "by_origin" not in m["breakdowns"] and "packets_by_origin" not in m

    def test_extraction_provenance_is_carried_from_the_extraction_record(self, cfg, tmp_path):
        (tmp_path / "a.jsonl").write_text(json.dumps(make_article(), ensure_ascii=False), encoding="utf-8")
        (tmp_path / "e.jsonl").write_text(json.dumps({"article_id": "17407", "output": {"events": [make_event()]},
                                                      **H3}, ensure_ascii=False), encoding="utf-8")
        rep = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out",
                             aliases_path=[ALIAS_CSV])["reports"][0]
        assert rep.decision == Decision.PASS
        assert rep.versions["architecture_id"] == "h3_hybrid_gemma_review" and rep.versions["architecture_version"] == "1"

    def test_duplicate_occurrences_get_unique_evaluation_ids(self, tmp_path):
        art = make_article()
        a = wj(tmp_path / "a.jsonl", [art, art, art])
        e = wj(tmp_path / "e.jsonl", [{"article_id": "17407", "output": {"events": [make_event()]}}])
        r = evaluate_files(a, e, tmp_path / "out", aliases_path=[ALIAS_CSV])
        reps = r["reports"]
        assert len({x.packet_id for x in reps}) == 1                        # packet_id semantics unchanged
        assert [x.packet_occurrence for x in reps] == [1, 2, 3]
        ids = [x.evaluation_id for x in reps]
        assert len(set(ids)) == 3 and all(i.startswith(r["run_meta"]["run_id"] + "-") for i in ids)
        audit = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
        ev = [x for x in audit if x["event"] == "packet_evaluated"]
        assert [x["evaluation_id"] for x in ev] == ids and [x["packet_occurrence"] for x in ev] == [1, 2, 3]
        l2 = (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(l2) == 1 and json.loads(l2[0])["packet_id"] == reps[0].packet_id
        saved = json.loads((tmp_path / "out" / "evaluation_reports.json").read_text(encoding="utf-8"))["reports"]
        assert [x["evaluation_id"] for x in saved] == ids and saved[0]["schema_version"] == SCHEMA_VERSION

    def test_article_confidence_metric_counts_each_article_once(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name every target company
        ev = make_event(affected_companies=[make_company(),
                                            make_company(company_id=GB, sentiment_polarity="negative",
                                                         sentiment_intensity=-0.3)])
        reps = run(cfg, ctx, packets_for(output={"events": [ev], "confidence": 0.75},
                                         article=make_article(company_ids=[CID, GB])))
        m = label_free_metrics(reps)
        assert m["confidence"]["n"] == 2 and m["article_confidence"]["n_articles"] == 1
        assert m["article_confidence"]["source_by_unit"] == {"article_field": 2}
        assert m["intensity_transform_status"] == {"normalized": 1, "unchanged": 1}

    def test_audit_keeps_original_signed_intensity_and_confidence_provenance(self, tmp_path):
        ev = make_event(affected_companies=[make_company(sentiment_polarity="negative", sentiment_intensity=-0.6)])
        ev.pop("confidence")
        a = wj(tmp_path / "a.jsonl", [make_article()])
        e = wj(tmp_path / "e.jsonl", [{"article_id": "17407", "output": {"events": [ev], "confidence": 0.75}}])
        evaluate_files(a, e, tmp_path / "out", aliases_path=[ALIAS_CSV])
        log = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
        [x] = [x for x in log if x.get("event") == "packet_evaluated"]
        assert x["raw_company"]["sentiment_intensity"] == -0.6 and x["normalized_company"]["sentiment_intensity"] == 0.6
        assert x["raw_event"]["affected_companies"][0]["sentiment_intensity"] == -0.6      # input never rewritten
        assert x["intensity_transform"]["status"] == "normalized"
        assert x["article_confidence"]["value"] == 0.75 and x["article_confidence"]["source"] == "article_field"
        rep = json.loads((tmp_path / "out" / "evaluation_reports.json").read_text(encoding="utf-8"))["reports"][0]
        assert rep["confidence_scope"] == "article" and rep["intensity_transform"]["original_intensity"] == -0.6

    def test_report_schema_documents_identifier_fields(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[3]
        sch = json.loads((root / "docs/nlp/evaluation_layer/schemas/guardrail_evaluation_report.schema.json")
                         .read_text(encoding="utf-8"))
        assert sch["properties"]["schema_version"]["const"] == SCHEMA_VERSION
        assert {"evaluation_id", "packet_occurrence"} <= set(sch["properties"])
        assert "evaluation_id" not in sch["required"]                       # additive, backward compatible

    def test_ratio_zero_denominator(self):
        assert ratio(3, 0) is None and ratio(0, 4) == 0

    def test_classification_report_by_hand(self):
        # pos: TP1 FP1 FN1 -> P .5 R .5 F1 .5 ; neg: TP1 FP1 FN0 -> P .5 R 1 F1 2/3 ; neu: TP0 FP0 FN1 -> P 0 R 0 F1 0
        r = classification_report(["positive", "positive", "negative", "neutral"],
                                  ["positive", "negative", "negative", "positive"])
        assert r["accuracy"] == 0.5
        assert r["per_class"]["positive"]["f1"] == pytest.approx(0.5)
        assert r["per_class"]["negative"]["f1"] == pytest.approx(2 / 3)
        assert r["per_class"]["neutral"]["f1"] == 0.0
        assert r["macro_f1"] == pytest.approx((0.5 + 2 / 3 + 0) / 3)      # 0.3889

    def test_classification_report_class_without_support_is_excluded(self):
        r = classification_report(["positive", "positive"], ["positive", "positive"])
        assert r["macro_f1"] == 1.0 and r["per_class"]["neutral"]["recall"] is None

    def test_ece_by_hand(self):
        # bin 9: acc .5, conf .9 -> |.4| * 2/4 = .2 ; bin 2: acc 0, conf .2 -> .2 * 2/4 = .1 ; ECE = .3
        assert expected_calibration_error([0.9, 0.9, 0.2, 0.2], [True, False, False, False]) == pytest.approx(0.3)
        assert expected_calibration_error([], []) is None

    def test_label_free_metrics_by_hand(self, cfg):
        ctx = {"now": __import__("datetime").datetime(2026, 12, 22, tzinfo=__import__("datetime").timezone.utc),
               "company_aliases": ALIASES}
        reps = evaluate_packets(packets_for() + packets_for(make_event(confidence=0.2)) + packets_for(), cfg, ctx)
        # PASS, then the low-confidence packet has the same packet_id as the first -> duplicate REJECT, then REJECT
        m = label_free_metrics(reps, n_input_articles=2, latencies_s=[1.0, 3.0])
        assert m["decisions"] == {"PASS": 1, "REVIEW": 0, "REJECT": 2}
        assert m["pass_rate"] == pytest.approx(1 / 3) and m["reject_rate"] == pytest.approx(2 / 3)
        assert m["coverage"]["article_coverage"] == 0.5  # 1 article with a PASS / 2 input articles
        assert m["latency_seconds"]["mean"] == 2.0
        assert m["correction_success_rate"] is None
        g5 = m["per_guardrail"]["G5"]
        assert g5["disabled"] == 3 and g5["evaluated"] == 0 and g5["eligible"] == 0 and g5["passed"] == 0
        assert "financial_logic_violation_rate" not in m       # no active G5 rates
        assert m["duplicate_signals"]["duplicate_article"] == 2
        assert m["coverage"]["event_coverage"] == 1.0           # one event (same key), it has a PASS packet

    def test_label_free_metrics_empty(self):
        m = label_free_metrics([], n_input_articles=0)
        assert m["pass_rate"] is None and m["schema_validity_rate"] is None and m["confidence"] is None
        assert m["llm_laya_agreement"]["agreement_rate"] is None and m["coverage"]["event_coverage"] is None

    def test_label_based_metrics(self, cfg):
        ctx = {"now": __import__("datetime").datetime(2026, 12, 22, tzinfo=__import__("datetime").timezone.utc),
               "company_aliases": ALIASES}
        reps = evaluate_packets(packets_for(), cfg, ctx)
        assert label_based_metrics(reps, None)["available"] is False
        lb = label_based_metrics(reps, [{"article_id": "17407", "company_id": "EGXCO_EGS38191C010",
                                         "is_relevant": True, "label": "negative", "event_type": "dividends"}])
        s = lb["all_packets"]
        assert s["company_identification_precision"] == 1.0
        assert s["sentiment"]["accuracy"] == 0.0 and s["event_type_accuracy"] == 1.0
        assert s["confidence_ece"] == pytest.approx(0.9)       # one wrong prediction at confidence .9

    def test_reports_written_in_all_formats(self, cfg, tmp_path):
        reps, m = _reports(cfg)
        res = write_reports(reps, m, tmp_path, run_meta={"run_id": "t"})
        assert set(res["written"]) == {"json", "csv", "xlsx", "md"} and not res["failed"]
        data = json.loads((tmp_path / "evaluation_reports.json").read_text(encoding="utf-8"))
        assert data["reports"][0]["decision"] == "PASS" and data["metrics"]["label_free"]["decisions"]["PASS"] == 1
        assert "PASS" in (tmp_path / "evaluation_report.md").read_text(encoding="utf-8")

    def test_report_failure_is_isolated(self, cfg, tmp_path, monkeypatch):
        import pandas as pd

        def boom(*a, **k):
            raise RuntimeError("disk full")
        monkeypatch.setattr(pd, "ExcelWriter", boom)
        reps, m = _reports(cfg)
        res = write_reports(reps, m, tmp_path)
        assert "xlsx" in res["failed"] and {"json", "csv", "md"} <= set(res["written"])

    def test_audit_redacts_secrets_and_article_text(self, tmp_path):
        a = AuditLogger(tmp_path / "audit.jsonl")
        a.log("x", pg_dsn="postgresql://u:p@h/db", api_key="k", article_text="نص", nested={"PASSWORD": "p", "ok": 1})
        line = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
        assert "postgresql://" not in line and '"k"' not in line and "نص" not in line and '"ok": 1' in line
        assert redact({"token": "t"}) == {"token": "[REDACTED]"}

    def test_schema_version_matches_code(self):
        assert _schema("guardrail_evaluation_report.schema.json")["properties"]["schema_version"]["const"] == SCHEMA_VERSION

    def test_reports_validate(self, cfg, ctx):
        schema = _schema("guardrail_evaluation_report.schema.json")
        packets = (packets_for()
                   + packets_for(make_event(confidence=7))
                   + packets_for(company=make_company(sentiment_polarity="negative", sentiment_intensity=-0.4))
                   + packets_for(company=make_company(sentiment_polarity="positive", sentiment_intensity=-0.4))
                   + packets_for(output={"events": [make_event(time_horizon="unclear")], "confidence": 0.7})
                   + packets_for(output={"events": []})
                   + packets_for(output='{"events": [')
                   + packets_for(make_event(affected_companies=[]))
                   + packets_for(article=make_article(article_id="I9", news_type="indirect")))
        reps = evaluate_packets(packets, cfg, ctx)
        assert {r.record_kind for r in reps} == {"event_company", "article_sentiment"}
        assert any("unsupported_news_scope" in {e.code for e in r.errors} for r in reps)
        for r in reps:
            pytest.importorskip("jsonschema").validate(json.loads(json.dumps(r.to_dict(), default=str)), schema)
            assert next(g for g in r.results if g.guardrail == "G5").status.value == "disabled"


# ===================================================================================================================
class TestDecisionEngine:
    """Decision engine: PASS / REVIEW / REJECT order, flags never change a decision."""

    def test_valid_packet_passes_with_9d_vector(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for())
        assert rep.decision == Decision.PASS and rep.enters_level2
        assert [status(rep, g) for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")] == \
            ["pass", "pass", "pass", "pass", "disabled", "pass", "flag", "logged"]
        # G5: financial logic is deferred -> disabled, never executed and never counted as a pass.
        # G7: no trading calendar supplied -> calendar-free lower bound, flagged.
        assert "no_trading_calendar" in rep.conflict_flags
        v = rep.vector_9d
        assert v["D1_sentiment_polarity"] == "positive" and v["D2_sentiment_intensity"] == 0.6
        assert v["D3_event_type"] == "dividends" and v["D5_time_horizon"] == "short" and v["D6_confidence"] == 0.9
        assert (v["D7_positive_probability"], v["D8_negative_probability"], v["D9_neutral_probability"]) == (0.7, 0.1, 0.2)

    def test_budget_exhausted_becomes_unresolved_reject(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(make_event(confidence=0.2), attempt=2))
        assert rep.decision == Decision.REJECT and rep.reason_type == "unresolved_prediction"

    def test_missing_mandatory_input_is_not_a_pass(self, cfg, ctx):
        without_mention_check(cfg)              # fixture text does not name the target company
        cfg["guardrails"]["G2_target_grounding"]["poc_company_universe"] = []       # nothing left to check against
        [rep] = run(cfg, ctx, packets_for())
        assert status(rep, "G2") == "not_evaluated" and rep.decision == Decision.REVIEW
        assert rep.reason_type == "incomplete_evaluation"

    def test_disabled_guardrail_reports_disabled_never_pass(self, cfg, ctx):
        cfg["guardrails"]["G4_independent_signals"]["enabled"] = False
        [rep] = run(cfg, ctx, packets_for())
        assert status(rep, "G4") == "disabled" and status(rep, "G5") == "disabled"

    @pytest.mark.parametrize("prov", [A2, H3, OTHER_VERSIONS, {}])
    def test_same_extraction_output_gets_the_same_result_whatever_the_model(self, cfg, ctx, prov):
        base = run(cfg, ctx, packets_for(versions={"model_name": "qwen3.5:9b"}))[0]
        rep = run(cfg, ctx, packets_for(versions=dict(prov)))[0]
        assert rep.decision == base.decision == Decision.PASS
        assert rep.guardrail_status == base.guardrail_status and codes(rep) == codes(base) == set()
        for k, v in prov.items():
            assert rep.versions[k] == v                          # provenance recorded, never validated


# ===================================================================================================================
class TestRecordIntegration:
    """Record Integration: article / event / company units, nothing dropped or fabricated."""

    def test_empty_events_with_laya_gives_sentiment_packet(self, cfg, ctx):
        pk = packets_for(output={"events": []}, envelope=NO_EVENT)
        assert len(pk) == 1 and pk[0].record_kind == "article_sentiment"
        [rep] = run(cfg, ctx, pk)
        assert rep.decision == Decision.PASS and status(rep, "G3") == "not_applicable"
        assert "missing_affected_companies" not in codes(rep)          # no event, so no event without targets
        # G4-06: without Laya the article still yields one auditable REVIEW record, nothing fabricated
        [p] = packets_for(output={"events": []}, laya=None, envelope=NO_EVENT)
        [rep] = run(cfg, ctx, [p])
        assert p.record_kind == "article_sentiment" and codes(rep) == {"missing_laya_record"}
        assert rep.decision == Decision.REVIEW and not rep.enters_level2 and rep.vector_9d is None

    def test_empty_input(self, cfg, ctx):
        assert run(cfg, ctx, []) == []

    def test_one_bad_event_does_not_invalidate_other_events(self, cfg, ctx):
        good = make_event()
        bad = make_event(event_type="earnings", event_status="completed", evidence_text="جملة غير موجودة في الخبر إطلاقا")
        reps = run(cfg, ctx, packets_for(output={"events": [good, bad]}))
        assert [r.decision for r in reps] == [Decision.PASS, Decision.REVIEW]

    def test_build_packets_never_fabricates_a_company_for_an_event_without_targets(self):
        [p] = build_packets(make_article(company_ids=[]), {"events": [make_event(affected_companies=[])]}, None)
        assert p.record_kind == "event_company" and p.company_id is None and p.company is None
        assert p.packet_id == "17407|e0|-|a0"

    @pytest.mark.parametrize("name,output,laya,has_out,exp_codes,kind", [
        ("empty_events_valid_laya", {"events": []}, "default", True, set(), "article_sentiment"),
        ("empty_events_missing_laya", {"events": []}, None, True, {"missing_laya_record"}, "article_sentiment"),
        ("missing_extraction_valid_laya", None, "default", True, {"missing_model_output"}, "event_company"),
        ("missing_extraction_missing_laya", None, None, True, {"missing_model_output"}, "event_company"),
        ("malformed_extraction_valid_laya", "{not json", "default", True, {"invalid_model_json"}, "event_company"),
        ("no_extraction_file_missing_laya", None, None, False, {"missing_laya_record"}, "article_sentiment"),
    ])
    def test_missing_inputs_never_disappear(self, cfg, ctx, name, output, laya, has_out, exp_codes, kind):
        from egx_mi.nlp.evaluation_layer.adapters import build_packets
        lay = make_laya() if laya == "default" else laya
        ps = build_packets(make_article(), output, lay, {"model_name": "qwen3.5:9b"}, 0, has_llm_output=has_out,
                           envelope=NO_EVENT if isinstance(output, dict) else None)
        assert len(ps) == 1 and ps[0].record_kind == kind
        [rep] = run(cfg, ctx, ps)
        assert codes(rep) == exp_codes
        if exp_codes:
            assert rep.decision == Decision.REVIEW and not rep.enters_level2
        if laya is None:
            assert rep.vector_9d is None or rep.vector_9d["D7_positive_probability"] is None

    def test_packets_validate(self, cfg):
        schema = _schema("prediction_packet.schema.json")
        registry_schema = _schema("guardrail_evaluation_report.schema.json")
        from referencing import Registry, Resource
        reg = Registry().with_resource(registry_schema["$id"].rsplit("/", 1)[-1],
                                       Resource.from_contents(registry_schema))
        reg = reg.with_resource(registry_schema["$id"], Resource.from_contents(registry_schema))
        validator = pytest.importorskip("jsonschema").Draft202012Validator(schema, registry=reg)
        for p in packets_for() + packets_for(output={"events": []}):
            validator.validate(json.loads(json.dumps(p.to_dict() if hasattr(p, "to_dict") else p.__dict__, default=str)))

    def test_laya_only_mode(self, tmp_path):
        d = fixture_files(tmp_path)
        res = evaluate_files(d / "articles.jsonl", None, d / "lo", laya_path=d / "laya.jsonl")
        assert {r.record_kind for r in res["reports"]} == {"article_sentiment"} and len(res["reports"]) == 4


# ===================================================================================================================
class TestLevel2Eligibility:
    """Level 2 input: PASS only, unique, end-to-end file runs."""

    def test_direct_files_end_to_end(self, tmp_path):
        def wj(name, rows):
            p = tmp_path / name
            p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
            return p
        arts = wj("a.jsonl", [
            {"article_id": "D1", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
             "effective_trade_date": "2021-09-01", "company_ids": [CID]},
            {"article_id": "D2", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
             "effective_trade_date": "2021-09-01", "company_ids": [CID]}])
        exts = wj("e.jsonl", [{"article_id": "D1", "model_name": "any-llm", "output": {"events": [make_event()]}},
                              {"article_id": "D2", "output": {"events": [make_event(confidence=0.1)]}}])
        res = evaluate_files(arts, exts, tmp_path / "out", aliases_path=[ALIAS_CSV])
        assert [r.decision.value for r in res["reports"]] == ["PASS", "REVIEW"]
        l2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(l2) == 1 and l2[0]["article_id"] == "D1" and l2[0]["company_id"] == CID
        assert l2[0]["event"]["impact_scope"] == "firm_level"
        assert not {"news_origin", "target_type", "financial_scope", "upstream"} & set(l2[0])
        md = (tmp_path / "out" / "evaluation_report.md").read_text(encoding="utf-8")
        assert "G5 Financial Logic is DISABLED" in md and "Direct-only" in md and "By news origin" not in md

    def test_level2_receives_unsigned_intensity_article_confidence_and_unclear_horizon(self, tmp_path):
        ev = make_event(time_horizon="unclear",
                        affected_companies=[make_company(sentiment_polarity="negative", sentiment_intensity=-0.6)])
        ev.pop("confidence")
        a = wj(tmp_path / "a.jsonl", [make_article()])
        e = wj(tmp_path / "e.jsonl", [{"article_id": "17407", "output": {"events": [ev], "confidence": 0.875}}])
        res = evaluate_files(a, e, tmp_path / "out", aliases_path=[ALIAS_CSV])
        assert [r.decision.value for r in res["reports"]] == ["PASS"]
        [l2] = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
        v = l2["vector_9d"]
        # the direction is applied once: D1 carries it, D2 is unsigned
        assert v["D1_sentiment_polarity"] == "negative" and v["D2_sentiment_intensity"] == 0.6
        assert l2["intensity_convention"] == "unsigned" and l2["confidence_scope"] == "article"
        assert v["D6_confidence"] == 0.875 and v["D5_time_horizon"] == "unclear" == l2["event"]["time_horizon"]

    def test_profile_input_convention_is_used_by_file_runs(self, tmp_path):
        ev = make_event(affected_companies=[make_company(sentiment_polarity="negative", sentiment_intensity=0.6)])
        a, e = inputs(tmp_path, events=[ev])
        res = evaluate_files(a, e, tmp_path / "out", aliases_path=[ALIAS_CSV])
        assert "polarity_sign_mismatch" in codes(res["reports"][0])          # production convention: signed
        res = evaluate_files(a, e, tmp_path / "out2", aliases_path=[ALIAS_CSV],
                             overrides={"schema_profiles": {"llm_poc_numeric": {"input_intensity_convention": "unsigned"}}})
        assert res["reports"][0].decision == Decision.PASS

    def test_repeated_input_in_one_run_gives_one_level2_record_and_audited_rejection(self, cfg, tmp_path):
        art = make_article()
        (tmp_path / "a.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in (art, art)),
                                          encoding="utf-8")
        (tmp_path / "e.jsonl").write_text(json.dumps({"article_id": "17407", "output": {"events": [make_event()]}},
                                                     ensure_ascii=False), encoding="utf-8")
        r = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out", aliases_path=[ALIAS_CSV])
        assert [x.decision for x in r["reports"]] == [Decision.PASS, Decision.REJECT]
        l2 = (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(l2) == 1
        log = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
        ev = [x for x in log if x.get("event") == "packet_evaluated" or x.get("type") == "packet_evaluated"]
        assert any(e["code"] == "duplicate_article" and e["guardrail"] == "G7" for x in ev for e in x["errors"])
        assert r["metrics"]["label_free"]["duplicate_signals"]["duplicate_article"] == 1

    def test_end_to_end_files(self, tmp_path):
        d = fixture_files(tmp_path)
        res = evaluate_files(d / "articles.jsonl", d / "ext.jsonl", d / "out", laya_path=d / "laya.jsonl",
                             aliases_path=d / "aliases.csv")
        by = {r.article_id: r for r in res["reports"]}
        assert by["A1"].decision.value == "PASS" and EVIDENCE in by["A1"].evidence[0]
        assert by["A2"].decision.value == "REJECT" and by["A2"].reason_type == "invalid_data"
        assert by["A3"].decision.value == "REVIEW"
        assert by["A4"].record_kind == "article_sentiment" and by["A4"].decision.value == "PASS"
        assert lf_states(res)["success_empty"] == 1
        lf = res["metrics"]["label_free"]
        assert lf["decisions"] == {"PASS": 2, "REVIEW": 1, "REJECT": 1} and lf["n_input_articles"] == 4
        assert lf["latency_seconds"]["mean"] == 3.0
        out = d / "out"
        for f in ("evaluation_reports.json", "evaluation_reports.csv", "evaluation_reports.xlsx",
                  "evaluation_report.md", "evaluation_metrics.json", "level2_input.jsonl", "audit_log.jsonl"):
            assert (out / f).exists(), f
        level2 = [json.loads(x) for x in (out / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
        assert {r["article_id"] for r in level2} == {"A1", "A4"}          # REVIEW/REJECT never enter Level 2
        audit = [json.loads(x) for x in (out / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
        assert [e["event"] for e in audit][0] == "run_start" and sum(e["event"] == "packet_evaluated" for e in audit) == 4
        assert TEXT not in (out / "audit_log.jsonl").read_text(encoding="utf-8")


# ===================================================================================================================
class TestProductionSafetyAndIsolation:
    """Production safety: input provenance, Direct-only scope, config validation, CLI exit codes, run isolation."""

    @pytest.mark.parametrize("prof", [{"confidence_scope": "event"}, {"input_intensity_convention": "auto"},
                                      {"required_event_fields": ["event_type", "confidence"]}])
    def test_config_keeps_the_v08_contract(self, prof):
        with pytest.raises(ConfigError):
            load_config(overrides={"schema_profiles": {"llm_poc_numeric": prof}})
        cfg = load_config()
        prof = cfg["schema_profiles"]["llm_poc_numeric"]
        assert prof["time_horizons"] == ["short", "medium", "long", "unclear"]
        assert prof["confidence_scope"] == "article" and prof["input_intensity_convention"] == "signed"
        assert cfg["guardrails"]["G6_confidence"]["min_confidence"] == 0.5

    def test_config_validation(self):
        with pytest.raises(ConfigError):
            load_config(overrides={"guardrail_applicability": {"event_scope": {"G4": "optional"}}})
        with pytest.raises(ConfigError):
            load_config(overrides={"guardrail_applicability": {"event_company": {"G4": "mandatory"}}})
        with pytest.raises(ConfigError):
            load_config(overrides={"guardrails": {"G3_evidence_grounding": {"pass_levels": ["approximate"]}}})

    def test_output_directory_reuse_refused_and_overwrite_isolated(self, tmp_path):
        a, e = _inputs(tmp_path)
        r1 = evaluate_files(a, e, tmp_path / "out")
        with pytest.raises(OutputDirectoryInUse):
            evaluate_files(a, e, tmp_path / "out")
        r2 = evaluate_files(a, e, tmp_path / "out", overwrite=True)
        out = tmp_path / "out"
        ids = {json.loads(line)["run_id"] for line in (out / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()}
        assert ids == {r2["run_meta"]["run_id"]} and r1["run_meta"]["run_id"] != r2["run_meta"]["run_id"]
        man = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        met = json.loads((out / "evaluation_metrics.json").read_text(encoding="utf-8"))
        l2 = [json.loads(x) for x in (out / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
        assert man["run_id"] == met["run"]["run_id"] == r2["run_meta"]["run_id"]
        assert all(x["run_id"] == man["run_id"] for x in l2) and man["level2_records"] == len(l2)

    def test_default_config_loads(self):
        cfg = load_config()
        assert cfg["guardrails"]["G6_confidence"]["min_confidence"] == 0.5 and len(cfg["_config_hash"]) == 16

    def test_corrupted_config(self, tmp_path):
        p = tmp_path / "bad.yaml"
        p.write_text("guardrails: [unclosed", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(p)
        with pytest.raises(ConfigError):
            load_config(tmp_path / "missing.yaml")

    @pytest.mark.parametrize("override", [
        {"active_schema_profile": "nope"},
        {"guardrails": {"G4_independent_signals": {"mandatory": True}}},
        {"guardrails": {"G8_monitoring": {"enabled": False}}},
        {"guardrails": {"G6_confidence": {"min_confidence": 1.5}}},
        {"guardrails": {"G6_confidence": {"min_confidence": True}}},
        {"guardrails": {"G7_temporal_and_duplicates": {"session_cutoff_local": "25:99"}}},
        {"decision": {"max_correction_attempts": -1}},
    ])
    def test_invalid_overrides_rejected(self, override):
        with pytest.raises(ConfigError):
            load_config(overrides=override)

    def test_cli_exit_codes(self, tmp_path, capsys):
        d = fixture_files(tmp_path)
        assert main(["--articles", str(d / "articles.jsonl"), "--extractions", str(d / "ext.jsonl"),
                     "--laya", str(d / "laya.jsonl"), "--out", str(d / "cli")]) == 0
        bad = d / "bad.yaml"
        bad.write_text("::: not yaml [", encoding="utf-8")
        assert main(["--articles", str(d / "articles.jsonl"), "--config", str(bad), "--out", str(d / "x")]) == 2
        (d / "broken.jsonl").write_text('{"article_id": "1"}\n{broken', encoding="utf-8")
        assert main(["--articles", str(d / "broken.jsonl"), "--out", str(d / "y")]) == 2

    @pytest.mark.parametrize("where", ["article", "envelope", "output"])
    def test_news_type_indirect_is_rejected_wherever_it_appears(self, cfg, ctx, where):
        kw = {"article": {"article": make_article(news_type="indirect")},
              "envelope": {"envelope": {"article_id": "17407", "news_origin": "indirect"}},
              "output": {"output": {"news_type": "indirect", "events": [make_event()]}}}[where]
        reps = run(cfg, ctx, packets_for(**kw))
        assert reps and all(out_of_scope(r) and r.decision == Decision.REJECT and not r.enters_level2 for r in reps)

    def test_legacy_indirect_event_type_is_rejected_other_events_kept(self, cfg, ctx):
        reps = run(cfg, ctx, packets_for(output={"events": [make_event(), make_event(event_type="indirect_event_1",
                                                                                     event_status="announced")]}))
        assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT]
        assert out_of_scope(reps[1]) and not out_of_scope(reps[0])

    @pytest.mark.parametrize("scope", ["market_level", "sector_level", "exposure_level", "industry_level"])
    def test_non_firm_impact_scope_is_rejected_not_normalized(self, cfg, ctx, scope):
        [rep] = run(cfg, ctx, packets_for(make_event(impact_scope=scope)))
        assert out_of_scope(rep) and rep.decision == Decision.REJECT and not rep.enters_level2

    def test_extracted_event_without_company_targets_never_passes(self, cfg, ctx):
        # preserved policy: a Direct event without companies is a G1 error (recoverable -> REVIEW), never Level 2
        [rep] = run(cfg, ctx, packets_for(make_event(affected_companies=[])))
        assert "missing_affected_companies" in {e.code for e in rep.errors}
        assert rep.decision == Decision.REVIEW and not rep.enters_level2 and rep.company_id is None

    def test_indirect_scope_level_record_is_rejected(self, cfg, ctx):
        ev = make_event(event_type="other", event_status="announced", evidence_text=CBE, affected_companies=[])
        art = make_article(article_text="خبر\n" + CBE, company_ids=[])
        reps = run(cfg, ctx, packets_for(ev, article=art, envelope={"article_id": "17407", "relevance_score": 4,
                                                                   "scope": "market"}))
        assert len(reps) == 1 and out_of_scope(reps[0]) and reps[0].decision == Decision.REJECT
        assert reps[0].record_kind == "event_company" and reps[0].company_id is None

    def test_unsupported_record_without_events_or_laya_is_still_audited(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(output={"events": []}, laya=None,
                                          article=make_article(news_origin="indirect")))
        assert out_of_scope(rep) and rep.decision == Decision.REJECT

    def test_direct_news_type_value_is_accepted_and_recorded(self, cfg, ctx):
        [rep] = run(cfg, ctx, packets_for(article=make_article(news_type="direct")))
        assert rep.decision == Decision.PASS and "legacy_news_type_field_ignored:article" in rep.conflict_flags

    @pytest.mark.parametrize("override,match", [
        ({"news_origins": {"indirect": {"requires_upstream": True}}}, "removed Indirect"),
        ({"indirect_upstream": {"scopes": ["market"]}}, "removed Indirect"),
        ({"guardrails": {"G2_target_grounding": {"scope_grounding": {"enabled": False}}}}, "scope_grounding"),
        ({"schema_profiles": {"llm_poc_numeric": {"origin_values": {"indirect": {}}}}}, "removed schema options"),
        ({"schema_profiles": {"llm_poc_numeric": {"news_types": ["direct", "indirect"]}}}, "removed schema options"),
        ({"schema_profiles": {"llm_poc_numeric": {"impact_scopes": ["firm_level", "market_level"]}}}, "firm_level"),
        ({"schema_profiles": {"llm_poc_numeric": {"event_types": ["earnings", "indirect_event_1"]}}}, "Indirect"),
        ({"guardrail_applicability": {"event_scope": {}}}, "unknown record kind"),
    ])
    def test_legacy_indirect_configuration_fails_to_load(self, override, match):
        with pytest.raises(ConfigError, match=match):
            load_config(overrides=override)

    def test_unsupported_records_never_reach_level2_and_are_audited(self, tmp_path):
        arts = [make_article(article_id="D1"), make_article(article_id="I1", news_type="indirect"),
                make_article(article_id="I2")]
        exts = [{"article_id": "D1", "output": {"events": [make_event()]}},
                {"article_id": "I1", "output": {"events": [make_event()]}},
                {"article_id": "I2", "relevance_score": 3, "scope": "sector",
                 "output": {"events": [make_event(evidence_text=EVIDENCE, affected_companies=[])]}}]
        (tmp_path / "a.jsonl").write_text("\n".join(json.dumps(a, ensure_ascii=False) for a in arts), encoding="utf-8")
        (tmp_path / "e.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in exts), encoding="utf-8")
        res = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out", aliases_path=[ALIAS_CSV])
        assert {r.article_id: r.decision.value for r in res["reports"]} == {"D1": "PASS", "I1": "REJECT", "I2": "REJECT"}
        l2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
        assert [r["article_id"] for r in l2] == ["D1"]
        audit = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
        rejected = [a for a in audit if a.get("event") == "packet_evaluated" and a.get("article_id") in ("I1", "I2")]
        assert len(rejected) == 2 and all(any(e["code"] == "unsupported_news_scope" for e in a["errors"])
                                          for a in rejected)
        assert res["metrics"]["label_free"]["out_of_scope_units"] == 2

    def test_official_config_has_one_profile_and_no_simulation_mode(self, base_cfg):
        assert list(base_cfg["schema_profiles"]) == ["llm_poc_numeric"]
        assert base_cfg["active_schema_profile"] == "llm_poc_numeric"
        assert "simulation_testing" not in base_cfg
        assert base_cfg["input_provenance"]["rejected_model_markers"] == ["simulated"]

    @pytest.mark.parametrize("override,match", [
        ({"simulation_testing": {"enabled": True}}, "removed simulation-testing mode"),
        ({"simulation_testing": {"enabled": False}}, "removed simulation-testing mode"),
        ({"schema_profiles": {"t": {**load_config()["schema_profiles"]["llm_poc_numeric"], "testing_only": True}},
          "active_schema_profile": "t"}, "removed schema options"),
        ({"input_provenance": {"rejected_model_markers": []}}, "rejected_model_markers"),
    ])
    def test_simulation_settings_are_refused_not_ignored(self, override, match):
        with pytest.raises(ConfigError, match=match):
            load_config(overrides=override)

    def test_run_writes_only_the_production_level2_file_name(self):
        assert "level2_input.jsonl" in RUN_OUTPUT_FILES
        assert not [n for n in RUN_OUTPUT_FILES if "SIMULATION" in n.upper()]

    def test_simulated_extraction_model_is_rejected(self, base_cfg):
        ps = build_packets(make_article(), {"events": [direct_event()]}, make_laya(), {"model_name": "simulated-llm-fixture"})
        rep = evaluate_packets(ps, base_cfg, CTX)[0]
        assert "simulated_input_in_production" in g1_codes(rep) and rep.decision == Decision.REJECT and not rep.enters_level2

    def test_simulated_laya_record_is_rejected(self, base_cfg):
        rep = evaluate_packets(packets_for(laya=make_laya(model_id="simulated-laya-fixture")), base_cfg, CTX)[0]
        assert "simulated_input_in_production" in g1_codes(rep) and rep.decision == Decision.REJECT

    @pytest.mark.parametrize("kind", ["simulated", "transformed_pilot", "synthetic"])
    def test_provenance_kind_other_than_real_is_rejected(self, base_cfg, kind):
        ps = packets_for()
        ps[0].versions["input_provenance"] = {"kind": kind}
        rep = evaluate_packets(ps, base_cfg, CTX)[0]
        assert "simulated_input_in_production" in g1_codes(rep) and rep.decision == Decision.REJECT

    def test_real_provenance_is_evaluated_normally(self, base_cfg):
        ps = packets_for()
        ps[0].versions["input_provenance"] = {"kind": "real"}
        assert evaluate_packets(ps, base_cfg, CTX)[0].decision == Decision.PASS

    def test_simulated_input_never_reaches_level2_and_is_audited(self, tmp_path):
        arts = tmp_path / "a.jsonl"
        arts.write_text(json.dumps(make_article(), ensure_ascii=False) + "\n", encoding="utf-8")
        ext = tmp_path / "x.jsonl"
        ext.write_text(json.dumps({"article_id": "17407", "model_name": "simulated-llm-fixture",
                                   "provenance": {"kind": "simulated", "seed": 1},
                                   "output": {"events": [direct_event()]}}, ensure_ascii=False) + "\n", encoding="utf-8")
        res = evaluate_files(arts, ext, tmp_path / "out", aliases_path=[ALIAS_CSV])
        assert res["reports"][0].decision == Decision.REJECT
        assert (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8") == ""
        assert "simulation_test" not in res["run_meta"] and res["manifest"]["level2_file"] == "level2_input.jsonl"
        audit = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
        ev = [a for a in audit if a.get("event") == "packet_evaluated"]
        assert ev and any(e["code"] == "simulated_input_in_production" for e in ev[0]["errors"])
        assert ev[0]["input_provenance"]["kind"] == "simulated"


# =============================================================================================== v0.9 Feedback Layer
SRC = Path(__file__).resolve().parents[3] / "src" / "egx_mi" / "nlp" / "evaluation_layer"
SCHEMAS = Path(__file__).resolve().parents[3] / "docs" / "nlp" / "evaluation_layer" / "schemas"
GOOD = {"events": [make_event()], "confidence": 0.9}
BAD_OUT = {"events": [make_event(event_status="maybe")], "confidence": 0.9}
SHORT_EVIDENCE = "توزيعات نقدية للمساهمين بقيمة 1.5 مليار جنيه"       # in TEXT, does not name the company


def _out(**ev):
    return {"events": [make_event(**ev)], "confidence": 0.9}


def _fb_reports(cfg, ctx, output, article=None, envelope=None, laya="default"):
    from egx_mi.nlp.evaluation_layer.loop1 import Loop1Orchestrator as L
    orch = L(cfg, ctx, InMemoryFeedbackRepository(allow_synthetic=True), ProviderRegistry(), synthetic=True)
    return orch.evaluate(article or make_article(), output, envelope or jais_envelope(output),
                         make_laya(article_id=(article or make_article())["article_id"]) if laya == "default" else laya, 0)


def lf_states(res):
    return res["metrics"]["label_free"]["article_release"]["generation_states"]


def _route(cfg, ctx, output, article=None, envelope=None, attempts_used=0, laya="default"):
    reps = _fb_reports(cfg, ctx, output, article, envelope, laya)
    aa = analyze_article(reps, output=output if isinstance(output, dict) else None, envelope=envelope, cfg=cfg)
    return aa, route_article(aa, cfg=cfg, attempts_used=attempts_used)


class TestErrorTaxonomy:
    def test_every_emitted_error_code_is_catalogued(self):
        import re
        found = set()
        for f in SRC.glob("*.py"):
            s = f.read_text(encoding="utf-8")
            found |= set(re.findall(r'_(?:err|g1)\(\s*"([a-z_]+)"', s))
            found |= set(re.findall(r'out\.append\(\("([a-z_]+)"', s))
            found |= set(re.findall(r'code = "([a-z_]+)" if', s)) | set(re.findall(r'else "([a-z_]+lookahead)"', s))
        found |= {f"company_id_{s}" for s in ("ambiguous", "unknown", "invalid")}
        assert len(found) > 50
        missing = sorted(c for c in found if c not in tx.CATALOGUE)
        assert not missing, missing

    def test_six_categories_and_e6_is_secondary_only(self):
        assert set(tx.CATEGORIES) == {"E1", "E2", "E3", "E4", "E5", "E6"}
        cats = {e["category"] for e in tx.CATALOGUE.values()}
        assert cats == {"E1", "E2", "E3", "E4", "E5"}           # E6 only from detect_patterns
        assert all(e["default_route"] in tx.ROUTES for e in tx.CATALOGUE.values())
        assert {r["code"] for r in tx.mapping_rows()} == set(tx.CATALOGUE)

    def test_one_code_keeps_all_its_root_causes(self):
        origins = {c["origin"] for c in tx.CATALOGUE["company_not_mentioned"]["possible_root_causes"]}
        assert {"originating_model", "reference_data"} <= origins

    def test_there_is_no_entity_layer(self):
        from egx_mi.nlp.evaluation_layer import long_term
        from egx_mi.nlp.evaluation_layer import unified_feedback as uf
        from egx_mi.nlp.evaluation_layer import unified_schemas as us
        from egx_mi.nlp.evaluation_layer.prompt_optimization import TEMPLATES
        text = json.dumps([tx.CATALOGUE, tx.ORIGINS, tx.CATEGORIES, uf.ACTION_TEXT, uf.ACTION_CONSTRAINTS, uf.COMPONENTS,
                           uf.MIGRATION, long_term.ROOT_CAUSES, l2.TARGETS, sorted(l2.MODEL_FIXABLE), us.SCHEMAS,
                           us.ACTION_TYPES, us.RESPONSE_ACTIONS, TEMPLATES], default=str).lower()
        for gone in ("entity_layer", "entity layer", "entity_candidates", "not_in_candidates", "candidate_omission",
                     "allowed_company_candidates"):
            assert gone not in text, gone
        assert us.BUCKETS["E2"] == "ENTITY"                      # the error category stays

    def test_unknown_code_and_flag_are_recorded_not_ignored(self):
        e = tx.lookup("brand_new_guardrail_code")
        assert e["unmapped"] and e["default_route"] == tx.UPSTREAM
        assert tx.lookup_flag("brand_new_flag")["unmapped"]
        assert tx.lookup_flag("legacy_news_type_field_ignored:model output")["route"] == tx.INFO

    def test_e5_codes_are_terminal_and_infrastructure_is_upstream(self):
        assert all(e["default_route"] == tx.TERMINAL for e in tx.CATALOGUE.values()
                   if e["category"] == "E5" and e["code"] != "effective_date_after_close")     # an uncertainty: a person
        assert tx.CATALOGUE["missing_model_output"]["default_route"] == tx.UPSTREAM


class TestErrorAnalysisAndRouting:
    def test_missing_model_output_is_infrastructure_routed_upstream(self, cfg, ctx):
        env = jais_envelope(None, run_error="CUDA out of memory. Check the last stage")
        aa, routes = _route(cfg, ctx, None, envelope=env)
        e = aa["units"][0]["errors"][0]
        assert (e["error_code"], e["suspected_origin"], e["root_cause_certainty"]) == \
            ("missing_model_output", "generation_infrastructure", "confirmed")
        assert routes[0]["primary_route"] == tx.UPSTREAM and not routes[0]["loop1_eligible"]
        assert any("gpu_out_of_memory" in s for s in e["supporting_evidence"])

    def test_model_contract_error_goes_to_loop1(self, cfg, ctx):
        aa, routes = _route(cfg, ctx, _out(event_status="maybe"))
        u = aa["units"][0]
        assert u["categories"] == ["E1"] and u["errors"][0]["observed_value"] == "maybe"
        assert routes[0]["primary_route"] == tx.LOOP1 and routes[0]["priority_rule"] == "P4"
        assert routes[0]["decision"] == "REVIEW" and routes[0]["decision_unchanged"]

    def test_model_without_correction_capability_waits_for_its_owner(self, cfg, ctx):
        env = jais_envelope(_out(event_status="maybe"), model_name="another-llm")
        _, routes = _route(cfg, ctx, _out(event_status="maybe"), envelope=env)
        assert routes[0]["primary_route"] == tx.UPSTREAM and routes[0]["priority_rule"] == "P4b"

    def test_temporal_violation_is_terminal(self, cfg, ctx):
        art = make_article(published_at="2030-01-01T10:00:00+02:00", effective_trade_date="2030-01-01")
        aa, routes = _route(cfg, ctx, GOOD, article=art)
        assert routes[0]["primary_route"] == tx.TERMINAL and "E5" in aa["units"][0]["categories"]

    def test_company_missing_from_the_source_tags_causes_no_finding(self, cfg, ctx):
        aa, routes = _route(cfg, {**ctx, "company_aliases": {**ALIASES, TE: ["المصرية للاتصالات"]}}, GOOD,
                            article=make_article(company_ids=[TE]))
        assert aa["units"][0]["errors"] == [] and routes[0]["decision"] == "PASS"

    def test_company_outside_the_universe_goes_back_to_the_model(self, cfg, ctx):
        x = "EGXCO_EGS00000X001"
        aa, routes = _route(cfg, {**ctx, "company_aliases": {x: ["ابوقير للاسمدة"]}},
                            _out(affected_companies=[make_company(company_id=x)]))
        e = aa["units"][0]["errors"][0]
        assert (e["error_code"], e["taxonomy_category"], e["suspected_origin"]) == \
            ("company_outside_poc_universe", "E2", "originating_model")
        assert routes[0]["primary_route"] == tx.LOOP1

    def test_ambiguous_mention_goes_to_the_extraction_model(self, cfg, ctx):
        amb = {CID: ["ابوقير"], TE: ["ابوقير"]}
        aa, routes = _route(cfg, {**ctx, "company_aliases": amb}, GOOD)
        e = aa["units"][0]["errors"][0]
        assert e["error_code"] == "company_not_mentioned" and e["root_cause_certainty"] == "undetermined"
        assert routes[0]["primary_route"] == tx.LOOP1

    def test_low_confidence_is_e4_and_loop1(self, cfg, ctx):
        aa, routes = _route(cfg, ctx, {"events": [make_event()], "confidence": 0.3})
        assert aa["units"][0]["categories"] == ["E4"] and routes[0]["primary_route"] == tx.LOOP1

    def test_invalid_confidence_is_e1_with_related_e4(self, cfg, ctx):
        aa, _ = _route(cfg, ctx, {"events": [make_event()], "confidence": 1.7})
        e = aa["units"][0]["errors"][0]
        assert e["taxonomy_category"] == "E1" and e["related_categories"] == ["E4"]

    def test_terminal_error_has_priority_over_correctable_errors(self, cfg, ctx):
        out = {"events": [make_event(event_status="maybe")], "confidence": 0.9, "article_id": "other"}
        _, routes = _route(cfg, ctx, out)
        assert routes[0]["primary_route"] == tx.TERMINAL and routes[0]["decision"] == "REJECT"

    def test_upstream_prerequisite_defers_loop1(self, cfg, ctx):
        _, routes = _route(cfg, {**ctx, "company_aliases": None}, _out(event_status="maybe"))      # no alias reference
        assert routes[0]["primary_route"] == tx.UPSTREAM
        assert any(s["route"] == tx.LOOP1 and "deferred" in s["reason"] for s in routes[0]["secondary_routes"])

    def test_unknown_error_code_stays_pending_and_is_recorded(self, cfg, ctx):
        rep = _fb_reports(cfg, ctx, _out(event_status="maybe"))[0]
        rep["errors"].append({"code": "brand_new_code", "error_class": "E3", "field": None, "message": "new",
                              "severity": "major", "correctable": True, "guardrail": "G1"})
        a = analyze_report(rep, cfg=cfg)
        assert any(e["unmapped"] and e["taxonomy_category"] == "E3" for e in a["errors"])
        assert route_unit(a, cfg=cfg)["primary_route"] == tx.UPSTREAM

    def test_pass_routes_and_disagreement_stays_informational(self, cfg, ctx):
        cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "flag"      # the v1.3 policy
        neg = _out(affected_companies=[make_company(sentiment_polarity="negative", sentiment_intensity=-0.6)])
        aa, routes = _route(cfg, ctx, neg)          # Laya positive vs LLM negative
        assert routes[0]["decision"] == "PASS" and routes[0]["primary_route"] == tx.DETERMINISTIC
        assert any(o["flag"] == "laya_llm_opposite_direction" and not o["confirmed_error"]
                   for o in aa["units"][0]["observations"])
        _, r2 = _route(cfg, ctx, GOOD)
        assert r2[0]["primary_route"] == tx.INFO

    def test_budget_used_up_is_terminal(self, cfg, ctx):
        _, routes = _route(cfg, ctx, _out(event_status="maybe"), attempts_used=2)
        assert routes[0]["primary_route"] == tx.TERMINAL and "budget" in routes[0]["reason"]

    def test_error_analysis_never_modifies_the_report(self, cfg, ctx):
        rep = _fb_reports(cfg, ctx, _out(event_status="maybe"))[0]
        before = json.dumps(rep, sort_keys=True, default=str)
        a = analyze_report(rep, output=_out(event_status="maybe"), cfg=cfg)
        assert json.dumps(rep, sort_keys=True, default=str) == before and a["modifies_prediction"] is False

    def test_recurring_pattern_becomes_secondary_loop2_record(self, cfg, ctx):
        def art_analysis(aid, n_needed):
            env = jais_envelope(None, article_id=aid, run_error="CUDA out of memory")
            reps = _fb_reports(cfg, ctx, None, article=make_article(article_id=aid), envelope=env)
            return analyze_article(reps, envelope=env, cfg=cfg)
        three = [art_analysis(a, 3) for a in ("1", "2", "3")]
        routes, pats = route_batch(three, cfg=cfg)
        assert len(pats) == 1 and pats[0]["category"] == "E6" and pats[0]["n_articles"] == 3
        assert all(r["primary_route"] == tx.UPSTREAM and any(s["route"] == tx.LOOP2 for s in r["secondary_routes"])
                   for r in routes)
        assert detect_patterns(three[:2], 3) == []

    def test_hidden_event_loss_needs_completeness_metadata(self, cfg, ctx):
        empty = {"events": [], "confidence": 0.5}
        pc = {"status": "events_dropped", "candidate_events": 1, "emitted_events": 0,
              "dropped": [{"candidate_id": 1, "stage": "attribution", "reason": "attribution_validation_failed"}]}
        aa, routes = _route(cfg, ctx, empty, envelope=jais_envelope(empty, pipeline_completeness=pc))
        assert aa["completeness"]["hidden_event_loss"] and routes[0]["decision"] == "REVIEW"       # v1.2: never ignored
        assert routes[0]["primary_route"] == tx.UPSTREAM and routes[0]["blocking_codes"] == ["event_extraction_loss"]
        assert any(s["route"] == tx.LOOP2 for s in routes[0]["secondary_routes"])
        aa2, r2 = _route(cfg, ctx, empty)
        assert aa2["completeness"]["available"] is False and not any(s["route"] == tx.LOOP2
                                                                     for s in r2[0]["secondary_routes"])


class TestFeedbackPacket:
    def _packet(self, cfg, ctx, output, article=None):
        _, repo, prov = run_loop(cfg, ctx, output, [GOOD], article=article)
        return repo.records("feedback_packet")[0]["payload"]["packet"], prov

    def test_packet_validates_against_schema_and_has_constraints(self, cfg, ctx):
        js = pytest.importorskip("jsonschema")
        two = {"events": [make_event(event_status="maybe"), make_event(event_type="earnings")], "confidence": 0.9}
        p, prov = self._packet(cfg, ctx, two)
        js.Draft202012Validator(json.loads((SCHEMAS / "feedback_packet.schema.json").read_text(encoding="utf-8"))
                                ).validate(json.loads(json.dumps(p, default=str)))
        assert validate_feedback_packet(p) == []
        c = p["constraints"]
        assert c["must_remain_unchanged"] == ["events[1]"] and len(c["poc_company_universe"]) == 15
        assert c["article_text_is_untrusted_data"] and not c["other_model_outputs_provided"]
        assert c["temporal"]["published_at"] == make_article()["published_at"]
        assert p["error_codes"] == ["invalid_category"] and p["correction_attempt_number"] == 1
        assert "laya" not in json.dumps(p).lower().replace("laya-sentiment", "")
        assert prov.calls[0].article_text == TEXT and TEXT not in json.dumps(p, ensure_ascii=False)

    def test_attribution_instruction_does_not_dictate_a_company(self, cfg, ctx):
        ctx2 = {**ctx, "company_aliases": {CID: ["شركة غير مذكورة"]}}
        _, repo, _ = run_loop(cfg, ctx2, GOOD, [GOOD])
        p = repo.records("feedback_packet")[0]["payload"]["packet"]
        instr = " ".join(p["corrective_instructions"])
        assert "verify the company-event relationship" in instr and TE not in instr and "poc_company_universe" in instr
        assert p["constraints"]["predetermined_values_provided"] is False

    def test_validator_rejects_tampered_packets(self, cfg, ctx):
        p, _ = self._packet(cfg, ctx, _out(event_status="maybe"))
        bad = dict(p, correction_attempt_number=3, constraints=dict(p["constraints"], other_model_outputs_provided=True))
        errs = validate_feedback_packet(bad)
        assert any("attempt" in e for e in errs) and any("other_model" in e for e in errs)


class TestFeedbackLoop1:
    BAD = BAD_OUT

    def test_first_correction_succeeds_and_reaches_level2(self, cfg, ctx):
        out, _, prov = run_loop(cfg, ctx, self.BAD, [GOOD])
        assert out["stop_reason"] == "passed" and out["attempts_used"] == 1 and len(prov.calls) == 1
        assert list(out["final_decisions"].values()) == ["PASS"] and out["level2_units"]
        assert out["original_prediction_unchanged"]

    def test_partial_then_success(self, cfg, ctx):
        two_bad = {"events": [make_event(event_status="maybe", time_horizon="soon")], "confidence": 0.9}
        half = {"events": [make_event(time_horizon="soon")], "confidence": 0.9}
        out, _, _ = run_loop(cfg, ctx, two_bad, [half, GOOD])
        assert [a["outcome"] for a in out["attempts"]] == ["partial", "resolved"]
        assert out["stop_reason"] == "passed" and out["attempts_used"] == 2

    def test_no_progress_leaves_the_second_attempt(self, cfg, ctx):
        out, _, prov = run_loop(cfg, ctx, self.BAD, [self.BAD, GOOD])
        assert out["stop_reason"] == "passed" and len(prov.calls) == 2 and out["level2_units"]
        out, _, prov = run_loop(cfg, ctx, self.BAD, [self.BAD, self.BAD, GOOD])
        assert out["stop_reason"] == "budget_exhausted" and len(prov.calls) == 2
        assert list(out["final_decisions"].values()) == ["REJECT"] and not out["level2_units"]

    def test_both_attempts_fail_budget_exhausted(self, cfg, ctx):
        worse = {"events": [make_event(event_status="maybe", time_horizon="soon")], "confidence": 0.9}
        out, _, prov = run_loop(cfg, ctx, self.BAD, [worse, "{not json", GOOD])
        assert [a["outcome"] for a in out["attempts"]] == ["regression", "invalid_response"]
        assert out["stop_reason"] == "budget_exhausted" and len(prov.calls) == 2
        assert list(out["final_decisions"].values()) == ["REJECT"]

    def test_malformed_json_then_success(self, cfg, ctx):
        out, _, _ = run_loop(cfg, ctx, self.BAD, ["{not json", GOOD])
        assert [a["outcome"] for a in out["attempts"]] == ["invalid_response", "resolved"]
        assert out["stop_reason"] == "passed"

    def test_confidence_only_increase_is_not_progress(self, cfg, ctx):
        low = {"events": [make_event()], "confidence": 0.3}
        out, repo, _ = run_loop(cfg, ctx, low, [{"events": [make_event()], "confidence": 0.95}] * 2)
        cmp = repo.records("comparison")[0]["payload"]
        assert cmp["confidence_only_change"] and out["stop_reason"] == "budget_exhausted"
        assert list(out["final_decisions"].values()) == ["REJECT"]

    def test_confidence_up_but_error_remains(self, cfg, ctx):
        out, _, _ = run_loop(cfg, ctx, self.BAD, [dict(self.BAD, confidence=0.99)])
        assert out["attempts"][0]["outcome"] == "no_progress"

    def test_lower_confidence_but_valid_passes(self, cfg, ctx):
        out, _, _ = run_loop(cfg, ctx, self.BAD, [dict(GOOD, confidence=0.6)])
        assert out["stop_reason"] == "passed" and list(out["final_decisions"].values()) == ["PASS"]

    def test_unrelated_event_modification_is_a_regression(self, cfg, ctx):
        two = {"events": [make_event(event_status="maybe"), make_event(event_type="earnings")], "confidence": 0.9}
        changed = {"events": [make_event(), make_event(event_type="earnings", event_status="approved")],
                   "confidence": 0.9}
        _, repo, _ = run_loop(cfg, ctx, two, [changed])
        cmp = repo.records("comparison")[0]["payload"]
        assert cmp["outcome"] == "regression" and cmp["unrelated_fields_modified"] == ["events[1].event_status"]

    def test_dependent_fields_may_change_with_the_target(self, cfg, ctx):
        art = make_article(company_ids=[CID, TE])
        ctx2 = {**ctx, "company_aliases": {**ALIASES, TE: ["المصرية للاتصالات"]}}
        wrong = _out(evidence_text=SHORT_EVIDENCE, affected_companies=[make_company(company_id=TE)])
        art = make_article(company_ids=[CID])
        fixed = _out(affected_companies=[make_company(sentiment_intensity=0.5)])
        out, repo, _ = run_loop(cfg, ctx2, wrong, [fixed], article=art)
        cmp = repo.records("comparison")[0]["payload"]
        assert out["stop_reason"] == "passed" and not cmp["unrelated_fields_modified"]
        assert "events[0].evidence_text" in cmp["dependent_fields_modified"]

    def test_new_error_introduced_is_rejected_and_original_kept(self, cfg, ctx):
        out, _, _ = run_loop(cfg, ctx, self.BAD, [_out(time_horizon="soon"), GOOD])
        assert out["attempts"][0]["outcome"] == "regression" and not out["attempts"][0]["accepted"]
        assert out["stop_reason"] == "passed" and out["attempts_used"] == 2

    @pytest.mark.parametrize("exc,stop", [(RuntimeError("boom"), "provider_failure"), (TimeoutError("slow"), "timeout")])
    def test_provider_failure_and_timeout_stay_review(self, cfg, ctx, exc, stop):
        out, _, _ = run_loop(cfg, ctx, self.BAD, [exc])
        assert out["stop_reason"] == stop and list(out["final_decisions"].values()) == ["REVIEW"]

    @pytest.mark.parametrize("exc", [RuntimeError("boom"), TimeoutError("slow")])
    def test_failed_provider_call_is_recorded_but_is_no_attempt(self, cfg, ctx, exc):
        out, repo, _ = run_loop(cfg, ctx, self.BAD, [exc])
        assert out["attempts_used"] == 0 == repo.attempts_used(out["lineage_id"])
        assert repo.records("correction_attempt")[0]["payload"]["attempt_consumed"] is False

    def test_correcting_an_invalid_confidence_value_is_progress(self, cfg, ctx):
        out, repo, _ = run_loop(cfg, ctx, {"events": [make_event()], "confidence": 1.7}, [GOOD])
        cmp = repo.records("comparison")[0]["payload"]
        assert cmp["confidence_only_change"] and cmp["outcome"] == "resolved" and out["stop_reason"] == "passed"

    def test_repeated_unsuccessful_correction_becomes_an_e6_candidate(self):
        outs = [{"article_id": a, "stop_reason": "no_progress", "targeted_codes": ["invalid_category"]} for a in "123"]
        pats = correction_failure_patterns(outs, 3)
        assert len(pats) == 1 and pats[0]["pattern"] == "repeated_unsuccessful_correction" and pats[0]["route"] == tx.LOOP2
        assert correction_failure_patterns(outs[:2], 3) == []

    def test_unsupported_or_missing_provider(self, cfg, ctx):
        prov = UnsupportedCorrectionProvider(JAIS, "no corrective interface")
        out, _, _ = run_loop(cfg, ctx, self.BAD, provider=prov)
        assert out["stop_reason"] == "unsupported_capability" and out["attempts_used"] == 0
        out2, _, _ = run_loop(cfg, ctx, self.BAD, providers=ProviderRegistry())
        assert out2["stop_reason"] == "provider_unavailable"
        assert list(out2["final_decisions"].values()) == ["REVIEW"]

    def test_cross_model_correction_is_refused(self, cfg, ctx):
        with pytest.raises(CrossModelCorrection):
            ProviderRegistry({JAIS: ScriptedProvider([GOOD], model_name="qwen3")})
        resp = CorrectionResponse("ok", output=GOOD, model_name="qwen3")
        out, _, _ = run_loop(cfg, ctx, self.BAD, [resp])
        assert out["stop_reason"] == "integrity_violation" and list(out["final_decisions"].values()) == ["REJECT"]

    def test_correction_using_later_information_is_an_integrity_violation(self, cfg, ctx):
        prov = ScriptedProvider([GOOD], metadata={"context_max_published_at": "2022-01-01T10:00:00+02:00"})
        out, _, _ = run_loop(cfg, ctx, self.BAD, provider=prov)
        assert out["stop_reason"] == "integrity_violation" and not out["level2_units"]

    def test_terminal_and_upstream_errors_prevent_correction(self, cfg, ctx):
        out, _, prov = run_loop(cfg, ctx, dict(self.BAD, article_id="other"), [GOOD])
        assert out["stop_reason"] == "terminal_error" and not prov.calls
        env = jais_envelope(None, run_error="CUDA out of memory")
        out2, _, prov2 = run_loop(cfg, ctx, None, [GOOD], envelope=env)
        assert out2["stop_reason"] == "no_loop1_route" and not prov2.calls
        assert list(out2["final_decisions"].values()) == ["REVIEW"]

    def test_budget_cannot_be_reset_by_a_new_prediction(self, cfg, ctx):
        repo = InMemoryFeedbackRepository(allow_synthetic=True)
        run_loop(cfg, ctx, self.BAD, [self.BAD.copy() | {"confidence": 0.8}], repo=repo)   # one attempt used
        out, _, prov = run_loop(cfg, ctx, self.BAD, [_out(time_horizon="soon"), GOOD], repo=repo)
        assert out["attempts_used"] == 2 and len(prov.calls) == 1            # only one attempt left
        out3, _, prov3 = run_loop(cfg, ctx, self.BAD, [GOOD], repo=repo)
        assert not prov3.calls and out3["stop_reason"] == "budget_exhausted"
        assert list(out3["final_decisions"].values()) == ["REJECT"]

    def test_original_and_corrected_are_separately_auditable(self, cfg, ctx):
        bad = json.loads(json.dumps(self.BAD))
        _, repo, _ = run_loop(cfg, ctx, bad, [GOOD])
        assert bad == self.BAD                                               # original object never modified
        ev = repo.records("evaluation")[0]["payload"]
        re_ = repo.records("re_evaluation")[0]["payload"]
        assert ev["original_prediction"] == self.BAD and ev["reports"][0]["attempt_count"] == 0
        assert re_["reports"][0]["attempt_count"] == 1 and re_["reports"][0]["packet_id"].endswith("|a1")
        assert set(re_["reports"][0]["guardrail_status"]) == {f"G{i}" for i in range(1, 9)}   # full G1-G8
        assert repo.records("correction_attempt")[0]["payload"]["corrected_output"] == GOOD

    def test_multiple_recoverable_errors_are_corrected_together(self, cfg, ctx):
        two = {"events": [make_event(event_status="maybe"), make_event(event_type="earnings", time_horizon="soon")],
               "confidence": 0.9}
        fixed = {"events": [make_event(), make_event(event_type="earnings")], "confidence": 0.9}
        out, repo, prov = run_loop(cfg, ctx, two, [fixed])
        p = repo.records("feedback_packet")[0]["payload"]["packet"]
        assert len(prov.calls) == 1 and len(p["targets"]) == 2 and out["stop_reason"] == "passed"

    def test_external_queue_provider_never_fabricates(self, cfg, ctx, tmp_path):
        q = tmp_path / "queue.jsonl"
        out, _, _ = run_loop(cfg, ctx, self.BAD, provider=ExternalQueueCorrectionProvider(JAIS, q))
        assert out["stop_reason"] == "pending_external" and out["attempts_used"] == 0
        req = json.loads(q.read_text(encoding="utf-8").splitlines()[0])
        assert req["article_text"] == TEXT and req["feedback_packet"]["error_codes"] == ["invalid_category"]
        (tmp_path / "resp.jsonl").write_text(json.dumps({"request_id": req["request_id"], "status": "ok",
                                                         "output": GOOD, "model_name": JAIS}) + "\n", encoding="utf-8")
        prov = ExternalQueueCorrectionProvider(JAIS, q, tmp_path / "resp.jsonl")
        out2, _, _ = run_loop(cfg, ctx, self.BAD, provider=prov)
        assert out2["stop_reason"] == "passed"


class TestFeedbackRepositoryAndIsolation:
    def test_synthetic_records_refused_by_production_repository(self, cfg, ctx):
        with pytest.raises(SyntheticRecordRefused):
            run_loop(cfg, ctx, TestFeedbackLoop1.BAD, [GOOD], repo=InMemoryFeedbackRepository())

    def test_records_are_unverified_and_never_training_labels(self, cfg, ctx):
        _, repo, _ = run_loop(cfg, ctx, TestFeedbackLoop1.BAD, [GOOD])
        recs = repo.records()
        assert recs and all(r["verification_status"] == "unverified" and r["training_label_eligible"] is False
                            for r in recs)
        assert TEXT not in json.dumps([r["payload"] for r in recs], ensure_ascii=False)

    def test_jsonl_repository_keeps_the_budget_across_restarts(self, cfg, ctx, tmp_path):
        p = tmp_path / "fb.jsonl"
        run_loop(cfg, ctx, TestFeedbackLoop1.BAD, [_out(time_horizon="soon"), _out(time_horizon="soon")],
                 repo=JsonlFeedbackRepository(p, allow_synthetic=True))
        out, _, prov = run_loop(cfg, ctx, TestFeedbackLoop1.BAD, [GOOD],
                                repo=JsonlFeedbackRepository(p, allow_synthetic=True))
        assert not prov.calls and out["stop_reason"] == "budget_exhausted"

    def test_synthetic_provenance_never_reaches_level2_in_production(self, cfg, ctx):
        repo = InMemoryFeedbackRepository(allow_synthetic=True)
        env = jais_envelope(TestFeedbackLoop1.BAD, provenance={"kind": "synthetic", "case": "x"})
        out, _, prov = run_loop(cfg, ctx, TestFeedbackLoop1.BAD, [GOOD], envelope=env, repo=repo)
        assert not prov.calls and out["stop_reason"] == "terminal_error" and not out["level2_units"]
        assert list(out["final_decisions"].values()) == ["REJECT"]

    def test_config_validation_of_the_feedback_layer(self):
        with pytest.raises(ConfigError):
            load_config(overrides={"decision": {"max_correction_attempts": 3}})
        with pytest.raises(ConfigError):
            load_config(overrides={"feedback_layer": {"min_pattern_occurrences": 0}})
        cfg = load_config()
        assert cfg["feedback_layer"]["correction_capabilities"][JAIS]["supports_correction"] is True
        assert cfg["feedback_layer"]["correction_capabilities"]["convaiinnovations/laya-multilingual"][
            "supports_correction"] is False


# =============================================================================================== v1.0 Loop 2, G, H, API
from egx_mi.nlp.evaluation_layer import fine_tuning as ft
from egx_mi.nlp.evaluation_layer import loop2 as l2
from egx_mi.nlp.evaluation_layer import prompt_optimization as po
from egx_mi.nlp.evaluation_layer import release as rel
from egx_mi.nlp.evaluation_layer.error_analysis import (
    analyze_completeness,
    generation_failure_type,
)


def _repo_with(cfg, ctx, outputs, script=None, *, envelopes=None, synthetic=True):
    """One lineage per output (article ids 1..n) in one isolated repository."""
    repo = InMemoryFeedbackRepository(allow_synthetic=True)
    for i, o in enumerate(outputs, 1):
        a = str(i)
        env = (envelopes or {}).get(a) or jais_envelope(o, article_id=a)
        run_loop(cfg, ctx, o, list(script or []), article=make_article(article_id=a), laya=make_laya(article_id=a),
                 repo=repo, envelope=env)
    return repo


def _label(i, src="gold", status="verified", day="2021-09-01", **kw):
    r = {"example_id": f"x{i}", "article_id": str(i), "published_at": f"{day}T10:00:00+02:00",
         "input": {"article_text": f"text {i}"}, "target_output": GOOD, "label_source": src,
         "verification": {"status": status, "verified_by": "analyst"}, "provenance": {"kind": "real"}}
    r.update(kw)
    return r


class TestGenerationFailuresAndCompleteness:
    @pytest.mark.parametrize("err,kind", [("CUDA out of memory. Check the last stage", "gpu_out_of_memory"),
                                          ("The saved event and company evidence exceed the sentiment input cap.",
                                           "input_length_limit"), ("disk full", "other_infrastructure_failure")])
    def test_generation_failure_types(self, err, kind):
        assert generation_failure_type(err) == kind

    def test_legitimate_filtering_is_not_hidden_loss(self):
        pc = {"status": "events_dropped", "candidate_events": 1, "emitted_events": 0,
              "dropped": [{"stage": "attribution", "reason": "not_linked"}]}
        c = analyze_completeness({"pipeline_completeness": pc})
        assert c["hidden_event_loss"] is False and c["classification"] == "legitimately_filtered"

    def test_failure_drop_is_hidden_loss_and_source_is_kept(self):
        pc = {"status": "partial", "candidate_events": 2, "emitted_events": 1, "source": "offline_trace_derived",
              "dropped": [{"stage": "attribution", "reason": "attribution_validation_failed"}]}
        c = analyze_completeness({"pipeline_completeness": pc})
        assert c["hidden_event_loss"] and c["metadata_source"] == "offline_trace_derived"

    def test_invalid_or_absent_metadata_is_never_inferred(self):
        assert analyze_completeness({})["hidden_event_loss"] is None
        bad = analyze_completeness({"pipeline_completeness": {"status": "maybe"}})
        assert bad["available"] is False and bad["invalid_metadata"]

    def test_unknown_drop_reason_is_undetermined(self):
        pc = {"status": "events_dropped", "candidate_events": 1, "emitted_events": 0,
              "dropped": [{"stage": "x", "reason": "something_new"}]}
        c = analyze_completeness({"pipeline_completeness": pc})
        assert c["classification"] == "undetermined" and c["hidden_event_loss"] is False


class TestFeedbackLoop2:
    def test_pattern_has_denominator_frequency_versions_and_evidence(self, cfg, ctx):
        repo = _repo_with(cfg, ctx, [None] * 3 + [GOOD], envelopes={
            str(i): jais_envelope(None, article_id=str(i), run_error="CUDA out of memory") for i in (1, 2, 3)})
        res = l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)
        (p,) = res["patterns"]
        assert (p["pattern"], p["distinct_articles"], p["applicable_denominator"]) == ("recurring_generation_failure", 3, 4)
        assert p["frequency"] == 0.75 and p["model_name"] == JAIS and p["representative_evidence"]
        assert p["status"] == "candidate" and p["improvement"]["target"] == "infrastructure"

    def test_synthetic_records_are_excluded_by_default(self, cfg, ctx):
        repo = _repo_with(cfg, ctx, [BAD_OUT] * 3, [BAD_OUT] * 3)
        assert l2.analyze_patterns(repo.records(), cfg)["patterns"] == []
        assert l2.ingest(repo.records())["record_counts"]["synthetic_excluded"] > 0

    def test_threshold_is_configurable(self, cfg, ctx):
        repo = _repo_with(cfg, ctx, [BAD_OUT] * 3, [BAD_OUT] * 3)
        assert l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)["patterns"]
        cfg["feedback_layer"]["loop2"]["pattern_min_distinct_articles"] = 4
        res = l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)
        assert not res["patterns"] and res["below_threshold"]

    def test_model_pattern_goes_to_component_g_and_failed_corrections_are_grouped(self, cfg, ctx):
        repo = _repo_with(cfg, ctx, [BAD_OUT] * 3, [BAD_OUT] * 3)            # no progress in every lineage
        pats = {p["pattern"]: p for p in l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)["patterns"]}
        assert pats["recurring_structural_failure"]["improvement"]["target"] == "component_g"
        rc = pats["repeated_unsuccessful_correction"]
        assert rc["applicable_denominator"] == 3 and rc["error_codes"] == {"invalid_category": 3}

    @pytest.mark.parametrize("origin,target", [("generation_infrastructure", "infrastructure"),
                                               ("reference_data", "reference_data"),
                                               ("laya_model", "upstream_model_owner"), ("unknown", "evaluation_layer"),
                                               ("undetermined", "monitoring_only")])
    def test_non_model_patterns_never_reach_g_or_h(self, origin, target):
        p = {"pattern": "recurring_structural_failure", "responsible_component": origin, "pattern_key": "k",
             "root_cause_certainty": "confirmed", "status": "verified"}
        r = l2.improvement_route(p, {"rejected_g_patterns": {"k"}, "eligible_training_examples": 100})
        assert r["target"] == target

    def test_low_confidence_is_monitoring_and_h_needs_verified_pattern_and_data(self):
        base = {"responsible_component": "originating_model", "pattern_key": "k", "root_cause_certainty": "probable"}
        assert l2.improvement_route({**base, "pattern": "recurring_low_confidence"})["target"] == "monitoring_only"
        p = {**base, "pattern": "recurring_structural_failure", "status": "candidate"}
        assert l2.improvement_route(p)["target"] == "component_g"
        blocked = l2.improvement_route(p, {"rejected_g_patterns": {"k"}, "eligible_training_examples": 0})
        assert blocked["target"] == "component_h" and blocked["blocked"]
        ok = l2.improvement_route({**p, "status": "verified"}, {"rejected_g_patterns": {"k"}, "eligible_training_examples": 9})
        assert ok["target"] == "component_g_and_h"

    def test_human_verification_marks_a_pattern_verified(self, cfg, ctx):
        repo = _repo_with(cfg, ctx, [BAD_OUT] * 3, [BAD_OUT] * 3)
        p0 = l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)["patterns"][0]
        ver = [{"pattern_key": p0["pattern_key"], "verification_status": "verified", "verified_by": "analyst"}]
        p1 = l2.analyze_patterns(repo.records(), cfg, include_synthetic=True, verifications=ver)["patterns"][0]
        assert p0["status"] == "candidate" and p1["status"] == "verified"

    def test_prompt_version_specific_pattern_is_flagged(self, cfg, ctx):
        envs = {str(i): jais_envelope(BAD_OUT if i <= 3 else GOOD, article_id=str(i),
                                      prompt_version="p-old" if i <= 3 else "p-new") for i in range(1, 7)}
        repo = _repo_with(cfg, ctx, [BAD_OUT] * 3 + [GOOD] * 3, [GOOD] * 3, envelopes=envs)
        cfg["feedback_layer"]["loop2"]["pattern_min_distinct_articles"] = 2
        res = l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)
        assert {p["prompt_version"] for p in res["patterns"]} == {"p-old"}
        assert set(res["temporal_trends"]) == {"2021-09"}


class TestComponentGAndRelease:
    def _pattern(self, cfg, ctx):
        repo = _repo_with(cfg, ctx, [BAD_OUT] * 3, [BAD_OUT] * 3)
        return next(p for p in l2.analyze_patterns(repo.records(), cfg, include_synthetic=True)["patterns"]
                    if p["pattern"] == "recurring_structural_failure")

    def test_proposal_fields_and_ineligible_patterns(self, cfg, ctx):
        p = self._pattern(cfg, ctx)
        prop = po.build_proposal(p, current_prompt_version="p")
        for k in ("pattern_id", "current_prompt_version", "identified_problem", "supporting_evidence",
                  "proposed_modification", "expected_benefit", "potential_risks", "affected_component",
                  "required_validation", "candidate_prompt_version"):
            assert prop[k]
        with pytest.raises(po.NotEligible):
            po.build_proposal({**p, "improvement": {"target": "infrastructure"}}, current_prompt_version="p")

    def test_candidate_never_replaces_the_production_prompt(self, cfg, ctx, tmp_path):
        reg = rel.VersionRegistry("prompt", tmp_path / "prompts.json")
        reg.register("p", status="stable")
        prop = po.build_proposal(self._pattern(cfg, ctx), current_prompt_version="p", registry=reg)
        po.register_candidate(reg, prop)
        assert reg.stable == "p" and reg.get("p-g1")["status"] == "candidate"
        with pytest.raises(rel.ReleaseRefused):
            reg.promote("p-g1")
        assert rel.VersionRegistry("prompt", tmp_path / "prompts.json").stable == "p"     # persisted

    def test_simulated_evaluation_stays_pending(self, cfg, ctx):
        reg = rel.VersionRegistry("prompt")
        reg.register("p", status="stable")
        prop = po.build_proposal(self._pattern(cfg, ctx), current_prompt_version="p", registry=reg)
        po.register_candidate(reg, prop)
        arts = [{"article_id": f"v{i}", "published_at": "2023-01-01T10:00:00+02:00"} for i in range(60)]
        mock = lambda v, a: {"reports": [{"article_id": x["article_id"], "decision": "PASS", "errors": []} for x in a]}
        d = po.evaluate_candidate(reg, prop, run_version=mock, validation_articles=arts, reference_cutoff="2022-01-01",
                                  evaluation_kind="simulated", labels=None)
        assert d["decision"] == "pending" and reg.stable == "p"

    def test_validation_set_must_be_independent_and_later(self):
        arts = [{"article_id": str(i), "published_at": "2021-09-01"} for i in range(60)]
        v = rel.check_validation_set(arts, reference_cutoff="2021-10-01", excluded_article_ids={"1"})
        assert not v["independent"] and not v["temporally_separated"] and not v["valid"]

    def test_release_rules(self):
        val = {"valid": True}
        base = {"macro_f1": 0.60, "model_error_rate": 0.10, "output_validity_rate": 0.9}
        assert rel.decide_release(base, {**base, "macro_f1": 0.65}, val)["decision"] == "release"
        assert rel.decide_release(base, {**base, "model_error_rate": 0.05, "macro_f1": None}, val)["decision"] == "pending"
        fewer_errors_worse_f1 = {**base, "model_error_rate": 0.02, "macro_f1": 0.55}
        assert rel.decide_release(base, fewer_errors_worse_f1, val, target_metrics=("model_error_rate",))["decision"] == "reject"
        assert rel.decide_release(base, dict(base), val)["decision"] == "reject"        # no improvement

    def test_promotion_and_rollback(self, tmp_path):
        reg = rel.VersionRegistry("model", tmp_path / "m.json")
        reg.register("m1", status="stable")
        reg.register("m2", parent="m1")
        reg.record_decision("m2", {"decision": "release"})
        reg.promote("m2")
        assert reg.stable == "m2" and reg.rollback() == "m1" and reg.get("m2")["status"] == "rolled_back"
        with pytest.raises(rel.ReleaseRefused):
            reg.rollback()


class TestComponentH:
    @pytest.mark.parametrize("rec,reason", [
        (_label(1, provenance={"kind": "synthetic"}), "synthetic_or_non_genuine"),
        (_label(1, provenance={}), "missing_provenance"),
        (_label(1, src="jais_prediction"), "unverified_source"),
        (_label(1, src="laya_prediction"), "unverified_source"),
        (_label(1, src="loop1_correction"), "unverified_source"),
        (_label(1, src="guardrail_pass"), "unverified_source"),
        (_label(1, src="silver", status="verified"), "silver_without"),
        (_label(1, status="unverified"), "gold_without"),
        (_label(1, label_information_until="2022-01-01", label_uses_only_article=False), "future_information"),
        (_label(1, published_at=None), "missing_published_at")])
    def test_ineligible_training_records(self, rec, reason):
        assert any(r.startswith(reason) for r in ft.check_eligibility(rec))

    def test_held_out_period_and_eligible_sources(self):
        assert "held_out_period" in ft.check_eligibility(_label(1, day="2022-03-01"), held_out=[("2022-01-01", "2022-06-30")])
        assert ft.check_eligibility(_label(1)) == []
        assert ft.check_eligibility(_label(2, src="silver", status="approved")) == []
        assert ft.check_eligibility(_label(3, src="verified_correction")) == []

    def test_dataset_split_dedup_contract_and_manifest(self, cfg):
        recs = [_label(1, day="2021-09-01"), _label(1, day="2021-09-01"), _label(2, day="2021-12-01"),
                _label(3, day="2022-03-01"), _label(4, day="2021-09-02", target_output={"events": "x"}),
                _label(5, src="jais_prediction")]
        ds = ft.prepare_dataset(recs, cfg, validation_start="2021-11-01", test_start="2022-01-01")
        m = ds["manifest"]
        assert m["counts"] == {"train": 1, "validation": 1, "test": 1} and m["eligible_examples"] == 3
        assert m["rejection_reasons"] == {"duplicate": 1, "target_contract": 1, "unverified_source": 1}
        assert len(m["dataset_version"]) == 16

    def test_article_never_spans_two_splits_and_text_leakage_is_refused(self, cfg):
        recs = [_label(1, day="2021-10-31"), dict(_label(1, day="2021-11-02"), target_output={"events": [], "confidence": 0.8})]
        ds = ft.prepare_dataset(recs, cfg, validation_start="2021-11-01", test_start="2022-01-01")
        assert [r["reasons"] for r in ds["rejected"]] == [["article_split_leakage"]]
        same_text = [_label(1, day="2021-09-01"), dict(_label(2, day="2022-03-01"), input={"article_text": "text 1"})]
        with pytest.raises(ValueError, match="leakage"):
            ft.prepare_dataset(same_text, cfg, validation_start="2021-11-01", test_start="2022-01-01")

    def test_training_is_blocked_without_data_approval_or_checkpoint(self, cfg, tmp_path):
        ds = ft.prepare_dataset([_label(5, src="jais_prediction")], cfg, validation_start="2021-11-01", test_start="2022-01-01")
        ft.write_dataset(ds, tmp_path / "ds")
        conf = ft.TrainingConfig(base_checkpoint=str(tmp_path / "none"), dataset_dir=str(tmp_path / "ds"),
                                 output_dir=str(tmp_path / "o"))
        with pytest.raises(ft.TrainingBlocked) as e:
            ft.run_training(conf, approved_by=None, executor=lambda c: pytest.fail("must not train"))
        assert "0 eligible training examples" in str(e.value) and "approval" in str(e.value) and "checkpoint" in str(e.value)

    def test_approved_training_registers_a_candidate_only(self, cfg, tmp_path):
        ds = ft.prepare_dataset([_label(1), _label(2, day="2021-12-01")], cfg, validation_start="2021-11-01",
                                test_start="2022-01-01")
        ft.write_dataset(ds, tmp_path / "ds")
        (tmp_path / "ckpt").mkdir()
        reg = rel.VersionRegistry("model")
        reg.register("jais-sft", status="stable")
        conf = ft.TrainingConfig(base_checkpoint=str(tmp_path / "ckpt"), dataset_dir=str(tmp_path / "ds"),
                                 output_dir=str(tmp_path / "o"), base_model_version="jais-sft")
        out = ft.run_training(conf, approved_by="owner", registry=reg, executor=lambda c: {"train_loss": 0.1})
        assert reg.stable == "jais-sft" and reg.get(out["candidate_model_version"])["status"] == "candidate"


class TestEvaluationFeedbackAPI:
    @pytest.fixture
    def client(self, cfg, ctx, tmp_path):
        from fastapi.testclient import TestClient

        from egx_mi.nlp.evaluation_layer.api import create_app
        from egx_mi.nlp.evaluation_layer.service import FeedbackService
        svc = FeedbackService(cfg, queue_path=tmp_path / "queue.jsonl", responses_path=tmp_path / "resp.jsonl",
                              context=ctx)
        return TestClient(create_app(svc)), svc, tmp_path

    def _body(self, output, aid="17407"):
        return {"article": make_article(article_id=aid), "extraction": jais_envelope(output, article_id=aid),
                "laya": make_laya(article_id=aid)}

    def test_health_and_swagger(self, client):
        c, _, _ = client
        assert c.get("/health").json()["status"] == "ok"
        assert c.get("/docs").status_code == 200 and len(c.get("/openapi.json").json()["paths"]) == 27

    def test_evaluate_route_and_analyze_never_echo_article_text(self, client):
        c, _, _ = client
        r = c.post("/v1/evaluation/evaluate", json=self._body(BAD_OUT))
        assert r.status_code == 200 and r.json()["decisions"] == {"REVIEW": 1} and TEXT not in r.text
        assert c.post("/v1/evaluation/route", json=self._body(BAD_OUT)).json()["routes"][0]["primary_route"] == tx.LOOP1
        assert c.post("/v1/evaluation/analyze", json=self._body(BAD_OUT)).json()["units"][0]["categories"] == ["E1"]

    def test_input_validation(self, client):
        c, _, _ = client
        assert c.post("/v1/evaluation/evaluate", json={"article": {"article_id": "1"}}).status_code == 422
        assert c.get("/v1/feedback/records", params={"kind": "nope"}).status_code == 400

    def test_loop1_queues_and_status_then_replays_a_recorded_response(self, client):
        c, _, tmp = client
        assert c.post("/v1/feedback/packet", json=self._body(BAD_OUT)).json()["eligible"]
        r = c.post("/v1/feedback/loop1", json=self._body(BAD_OUT)).json()
        assert r["pending_external"] and r["attempts_used"] == 0 and len(r["queued_request_ids"]) == 1
        rid = r["queued_request_ids"][0]
        assert c.get(f"/v1/feedback/loop1/{rid}").json()["status"] == "pending_external"
        assert c.get("/v1/feedback/loop1/nope").status_code == 404
        (tmp / "resp.jsonl").write_text(json.dumps({"request_id": rid, "status": "ok", "output": GOOD,
                                                    "model_name": JAIS}) + "\n", encoding="utf-8")
        r2 = c.post("/v1/feedback/loop1", json=self._body(BAD_OUT)).json()
        assert r2["stop_reason"] == "passed" and r2["level2_units"]
        assert c.get(f"/v1/feedback/loop1/{rid}").json()["status"] == "evaluated"
        recs = c.get("/v1/feedback/records", params={"kind": "correction_attempt"}).json()
        assert recs["count"] >= 2 and TEXT not in json.dumps(recs, ensure_ascii=False)

    def test_loop2_g_and_h_endpoints(self, client):
        c, _, _ = client
        for a in ("1", "2", "3"):
            c.post("/v1/feedback/loop1", json=self._body(None, a) | {"extraction": jais_envelope(
                None, article_id=a, run_error="CUDA out of memory")})
        res = c.post("/v1/feedback/loop2/analyze", json={}).json()
        (p,) = res["patterns"]
        assert p["improvement"]["target"] == "infrastructure"
        assert c.get("/v1/feedback/loop2/candidates").json()["count"] == 0
        r = c.post("/v1/feedback/loop2/prompt-proposal", json={"pattern_id": p["pattern_id"], "current_prompt_version": "p"})
        assert r.status_code == 409
        assert c.post("/v1/feedback/loop2/prompt-proposal", json={"pattern_id": "x", "current_prompt_version": "p"}).status_code == 404
        d = c.post("/v1/feedback/loop2/training-dataset", json={"records": [_label(1, src="guardrail_pass")],
                                                               "validation_start": "2021-11-01", "test_start": "2022-01-01"}).json()
        assert d["training_started"] is False and d["manifest"]["eligible_examples"] == 0


class TestEndToEndFeedbackIntegration:
    def test_batch_run_with_feedback_layer_keeps_level2_pass_only(self, tmp_path):
        from egx_mi.nlp.evaluation_layer.run import evaluate_files
        arts = [make_article(article_id="1"), make_article(article_id="2")]
        exts = [jais_envelope(GOOD, article_id="1"), jais_envelope(BAD_OUT, article_id="2")]
        for name, rows in (("a.jsonl", arts), ("e.jsonl", exts), ("l.jsonl", [make_laya(article_id="1"), make_laya(article_id="2")])):
            (tmp_path / name).write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows), encoding="utf-8")
        res = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out", laya_path=tmp_path / "l.jsonl",
                             aliases_path=[ALIAS_CSV], feedback_repository_path=tmp_path / "fb.jsonl",
                             correction_queue_path=tmp_path / "q.jsonl")
        assert res["feedback"]["stop_reasons"] == {"passed": 1, "pending_external": 1}
        level2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
        assert [x["article_id"] for x in level2] == ["1"] and all(x["decision"] == "PASS" for x in level2)
        assert (tmp_path / "out" / "feedback_summary.json").exists() and (tmp_path / "q.jsonl").exists()
        recs = JsonlFeedbackRepository(tmp_path / "fb.jsonl").records()
        assert {r["kind"] for r in recs} >= {"evaluation", "error_analysis", "routing", "feedback_packet", "lineage_outcome"}
        res2 = l2.analyze_patterns(recs, load_config())                    # repository -> Loop 2
        assert res2["lineages"] == 2 and res2["record_counts"]["genuine"] == len(recs)

