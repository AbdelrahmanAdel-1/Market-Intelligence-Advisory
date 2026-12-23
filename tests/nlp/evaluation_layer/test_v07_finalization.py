"""v0.7 finalization: explicit reference dependencies (G2), Laya policy switch (G4), unique evaluation records (G8),
verified holidays / session hours / configurable decision cutoff (G7), G6 threshold configuration."""
import csv
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from el_helpers import ALIAS_CSV, ALIASES, CID, make_article, make_event, make_laya, packets_for
from egx_mi.nlp.evaluation_layer.company_mentions import MentionMatcher
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import SCHEMA_VERSION, Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files, load_aliases, main
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

OTHER = "EGXCO_EGS3E181C010"          # a real-format ID that the in-memory reference does not cover


def codes(rep, g=None):
    return {e.code for e in rep.errors if g is None or e.guardrail == g}


def res(rep, g):
    return next(r for r in rep.results if r.guardrail == g)


def wj(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return path


def inputs(tmp_path, articles=None, events=None):
    a = wj(tmp_path / "a.jsonl", articles or [make_article()])
    e = wj(tmp_path / "e.jsonl", [{"article_id": "17407", "output": {"events": events or [make_event()]}}])
    return a, e


# ------------------------------------------------------------------------------------------ G2 reference dependency
def test_missing_alias_reference_is_review_not_a_silent_pass(cfg, ctx):
    [rep] = evaluate_packets(packets_for(), cfg, {**ctx, "company_aliases": None})
    assert "company_mention_not_verifiable" in codes(rep, "G2") and rep.decision == Decision.REVIEW
    assert res(rep, "G2").details["checks"]["entity_mention"].startswith("not_evaluated: no alias reference")
    assert not rep.enters_level2


def test_company_absent_from_the_reference_is_review(cfg, ctx):
    ev = make_event(affected_companies=[{"company_id": OTHER, "sentiment_polarity": "positive",
                                         "sentiment_intensity": 0.5}])
    [rep] = evaluate_packets(packets_for(ev, article=make_article(company_ids=[OTHER])), cfg, ctx)
    assert codes(rep, "G2") == {"company_mention_not_verifiable"} and rep.decision == Decision.REVIEW


def test_only_unverified_or_rejected_aliases_do_not_count_as_a_reference(cfg, ctx):
    m = MentionMatcher.from_rows([{"company_id": CID, "alias": "ابوقير للاسمدة", "verification_status": "rejected"},
                                  {"company_id": CID, "alias": "ابوقير", "verification_status": "unverified_candidate"}])
    [rep] = evaluate_packets(packets_for(), cfg, {**ctx, "company_aliases": m})
    assert "company_mention_not_verifiable" in codes(rep, "G2") and rep.decision == Decision.REVIEW


def test_failed_target_id_gets_no_second_mention_error(cfg, ctx):
    [rep] = evaluate_packets(packets_for(company={"company_id": "ABUK", "sentiment_polarity": "positive",
                                                  "sentiment_intensity": 0.5}), cfg, {**ctx, "company_aliases": {}})
    assert "company_id_not_canonical" in codes(rep, "G2")
    assert "company_mention_not_verifiable" not in codes(rep, "G2")


def test_disabled_mention_check_is_explicitly_not_applicable(cfg, ctx):
    cfg["guardrails"]["G2_target_grounding"]["require_alias_in_text"] = False
    [rep] = evaluate_packets(packets_for(), cfg, {**ctx, "company_aliases": None})
    assert res(rep, "G2").details["checks"]["entity_mention"] == "not_applicable"
    assert "company_mention_not_verifiable" not in codes(rep)


def test_empty_alias_file_is_refused(tmp_path):
    p = tmp_path / "empty.csv"
    p.write_text("company_id,alias\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no usable aliases"):
        load_aliases([p])
    a, e = inputs(tmp_path)
    assert main(["--articles", str(a), "--extractions", str(e), "--aliases", str(p), "--out",
                 str(tmp_path / "out")]) == 2


def test_missing_alias_file_is_an_error(tmp_path):
    a, e = inputs(tmp_path)
    assert main(["--articles", str(a), "--extractions", str(e), "--aliases", str(tmp_path / "nope.csv"),
                 "--out", str(tmp_path / "out")]) == 2


def test_file_run_without_aliases_records_the_missing_dependency(tmp_path):
    a, e = inputs(tmp_path)
    r = evaluate_files(a, e, tmp_path / "out")
    assert r["reports"][0].decision == Decision.REVIEW
    assert "company_alias_reference" in r["run_meta"]["missing_reference_data"]
    assert (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8") == ""


def test_alias_reference_summary_and_defaulted_status(tmp_path):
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


# ------------------------------------------------------------------------------------------ G4 Laya policy
def test_laya_optional_by_default(base_cfg):
    assert base_cfg["guardrails"]["G1_schema"]["laya_required"] is False


def test_laya_required_makes_a_missing_record_review(cfg, ctx):
    cfg["guardrails"]["G1_schema"]["laya_required"] = True
    [rep] = evaluate_packets(packets_for(laya=None), cfg, ctx)
    assert "missing_laya_record" in codes(rep, "G1") and rep.decision == Decision.REVIEW
    [ok] = evaluate_packets(packets_for(), cfg, ctx)
    assert ok.decision == Decision.PASS


def test_laya_file_supplied_but_record_missing_is_flagged(tmp_path):
    a, e = inputs(tmp_path)
    lay = wj(tmp_path / "l.jsonl", [dict(make_laya(), article_id="OTHER")])
    r = evaluate_files(a, e, tmp_path / "out", laya_path=lay, aliases_path=[ALIAS_CSV])
    rep = r["reports"][0]
    assert "laya_record_missing" in rep.conflict_flags and rep.decision == Decision.PASS
    assert rep.vector_9d["D7_positive_probability"] is None          # never fabricated
    r2 = evaluate_files(a, e, tmp_path / "out2", aliases_path=[ALIAS_CSV])
    assert "laya_record_missing" not in r2["reports"][0].conflict_flags   # no Laya file: nothing expected


def test_laya_required_must_be_boolean():
    with pytest.raises(ConfigError, match="laya_required"):
        load_config(overrides={"guardrails": {"G1_schema": {"laya_required": "yes"}}})


# ------------------------------------------------------------------------------------------ G8 evaluation records
def test_duplicate_occurrences_get_unique_evaluation_ids(tmp_path):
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


def test_report_schema_documents_the_new_fields():
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    sch = json.loads((root / "docs/nlp/evaluation_layer/schemas/guardrail_evaluation_report.schema.json")
                     .read_text(encoding="utf-8"))
    assert sch["properties"]["schema_version"]["const"] == SCHEMA_VERSION
    assert {"evaluation_id", "packet_occurrence"} <= set(sch["properties"])
    assert "evaluation_id" not in sch["required"]                       # additive, backward compatible


# ------------------------------------------------------------------------------------------ G7 calendar
def _sessions(start, end, closed=()):
    d, s = start, []
    while d <= end:
        if d.weekday() not in (4, 5) and d not in closed:
            s.append(d)
        d += timedelta(days=1)
    return s


EID = [date(2022, 5, d) for d in range(1, 6)]           # Labour Day + Eid al-Fitr 2022 (verified EGX holiday)


def test_verified_holidays_remove_uncertainty_without_changing_the_date():
    s = _sessions(date(2022, 4, 1), date(2022, 5, 31), EID)
    plain = TradingCalendar(s)
    hol = TradingCalendar(s, holidays=EID)
    t = datetime(2022, 5, 2, 11, 0, tzinfo=timezone.utc)
    a, b = plain.get_effective_trade_date(t), hol.get_effective_trade_date(t)
    assert a.effective_trade_date == b.effective_trade_date == date(2022, 5, 8)
    assert a.uncertain and not b.uncertain and hol.day_status(date(2022, 5, 3)).status == "official_holiday"


def test_holiday_that_is_an_observed_session_is_refused():
    with pytest.raises(ValueError, match="both observed sessions and official holidays"):
        TradingCalendar(_sessions(date(2022, 4, 1), date(2022, 5, 31)), holidays=[date(2022, 5, 2)])


def test_official_holidays_file_is_loaded_and_recorded(tmp_path):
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


RAMADAN = [{"from": "2022-04-03", "to": "2022-04-28", "open": "10:00", "close": "13:30", "provisional": False},
           {"from": None, "to": None, "open": "10:00", "close": "14:30", "provisional": True}]


@pytest.mark.parametrize("hm,flag,eff", [
    ((13, 29), False, date(2022, 4, 4)),       # before the Ramadan close
    ((13, 30), True, date(2022, 4, 4)),        # exactly at the verified close: same session by the cutoff rule
    ((14, 29), True, date(2022, 4, 4)),
    ((14, 30), False, date(2022, 4, 5)),       # exactly at the decision cutoff -> next session
])
def test_ramadan_close_before_the_cutoff_is_flagged_not_rerouted(cfg, ctx, hm, flag, eff):
    cal = TradingCalendar(_sessions(date(2022, 3, 1), date(2022, 5, 31)), session_hours=RAMADAN)
    pub = f"2022-04-04T{hm[0]:02d}:{hm[1]:02d}:00+02:00"
    [rep] = evaluate_packets(packets_for(article=make_article(published_at=pub, effective_trade_date=eff.isoformat())),
                             cfg, {**ctx, "trading_calendar": cal})
    assert ("published_after_session_close" in rep.conflict_flags) is flag
    assert rep.decision == Decision.PASS and res(rep, "G7").details["calendar"]["effective_trade_date"] == eff.isoformat()


def test_provisional_session_hours_never_raise_the_close_flag(cfg, ctx):
    cal = TradingCalendar(_sessions(date(2022, 3, 1), date(2022, 5, 31)))       # default hours are provisional
    art = make_article(published_at="2022-04-04T14:00:00+02:00", effective_trade_date="2022-04-04")
    [rep] = evaluate_packets(packets_for(article=art), cfg, {**ctx, "trading_calendar": cal})
    assert "published_after_session_close" not in rep.conflict_flags


def test_shipped_config_session_hours_cover_ramadan_2022(base_cfg):
    cal = TradingCalendar([date(2022, 4, 4), date(2022, 6, 7)], session_hours=base_cfg["trading_calendar"]["session_hours"])
    assert cal.get_session_close(date(2022, 4, 4)).strftime("%H:%M") == "13:30"
    assert cal.get_session_close(date(2022, 6, 7)).strftime("%H:%M") == "14:30"
    assert not cal.session_hours_provisional(date(2022, 4, 4))


def test_decision_cutoff_is_configurable_and_recorded(tmp_path):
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


def test_mismatched_cutoffs_are_refused():
    with pytest.raises(ConfigError, match="one decision cutoff"):
        load_config(overrides={"guardrails": {"G7_temporal_and_duplicates": {"session_cutoff_local": "13:30"}}})


def test_invalid_session_hours_are_refused():
    with pytest.raises(ConfigError, match="session_hours"):
        load_config(overrides={"trading_calendar": {"session_hours": [{"open": "10:00", "close": "2pm"}]}})


@pytest.mark.parametrize("pub,eff", [
    ("2021-09-02T09:00:00+00:00", "2021-09-02"),     # 11:00 Cairo (UTC+2, no DST in 2021-2022): same session
    ("2021-09-02T12:30:00+00:00", "2021-09-05"),     # 14:30 Cairo exactly: next session (Thu -> Sun)
])
def test_utc_timestamps_are_converted_to_cairo(cfg, ctx, pub, eff):
    cal = TradingCalendar(_sessions(date(2021, 8, 1), date(2021, 9, 30)))
    [rep] = evaluate_packets(packets_for(article=make_article(published_at=pub, effective_trade_date=eff)),
                             cfg, {**ctx, "trading_calendar": cal})
    assert res(rep, "G7").details["calendar"]["effective_trade_date"] == eff and rep.decision == Decision.PASS


# ------------------------------------------------------------------------------------------ G6 threshold
def test_g6_threshold_is_configurable_and_not_calibrated(ctx):
    cfg = load_config(overrides={"guardrails": {"G6_confidence": {"min_confidence": 0.95}}})
    [rep] = evaluate_packets(packets_for(make_event(confidence=0.9)), cfg, ctx)
    g6 = res(rep, "G6")
    assert g6.details["threshold"] == 0.95 and rep.decision == Decision.REVIEW
    assert rep.confidence_is_calibrated is False and "not calibrated" in g6.details["note"]
