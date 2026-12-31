"""v1.7: no Human Review, one shared counter of two completed correction attempts, reject after the second.

Every correction here is a MOCK written by the test (provenance kind "mock"): no model runs and no real correction is
claimed."""
import json
from datetime import date

import pytest
from el_helpers import (
    JAIS,
    TE,
    jais_envelope,
    make_article,
    make_company,
    make_event,
    make_laya,
)
from test_evaluation_layer import RAMADAN, _sessions
from test_unified_feedback import (  # noqa: F401  (svc is a fixture)
    BAD,
    EMPTY,
    GOOD,
    NO_EVENT,
    answer,
    refused,
    start,
    svc,
    ticket_of,
)

from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer import unified_feedback as uf
from egx_mi.nlp.evaluation_layer.error_analysis import _narrow
from egx_mi.nlp.evaluation_layer.feedback_repository import (
    InMemoryFeedbackRepository,
    JsonlFeedbackRepository,
)
from egx_mi.nlp.evaluation_layer.routing import PRIORITY
from egx_mi.nlp.evaluation_layer.service import FeedbackService
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

LEGACY = ("human_verification", "PENDING_HUMAN_VERIFICATION", "HUMAN_VERIFICATION_REQUESTED")


def bad(status):
    return {"events": [make_event(event_status=status)], "confidence": 0.9}


def two(status="maybe"):
    """One event that is wrong and one that passes (held with its article)."""
    return {"events": [make_event(event_status=status), make_event(event_type="earnings")], "confidence": 0.9}


def fix(svc, t, prediction, note="1", **kw):
    return svc.submit_response(answer(t, infer=True, updated_prediction=prediction,
                                      resolution_evidence=[{"source": "mock", "detail": note}], **kw))


class TestHumanReviewIsGone:
    def test_no_code_and_no_rule_needs_a_person(self):
        assert not [c for c, e in tx.CATALOGUE.items() if e["default_route"] == tx.HUMAN]
        assert tx.lookup("never_seen_code")["default_route"] == tx.UPSTREAM
        assert not [r for r in PRIORITY if r["route"] == tx.HUMAN]

    @pytest.mark.parametrize("mention", [{}, {"status": "ambiguous", "ambiguous_aliases": ["x"]},
                                         {"status": "not_found", "context_failed": [{"alias": "x"}]},
                                         {"status": "grounded", "location": "body"}])
    def test_error_analysis_never_narrows_to_a_person(self, mention):
        rep = {"results": [{"guardrail": "G2", "details": {"mention": mention}, "flags": []}]}
        for code in [*tx.CATALOGUE, "never_seen_code"]:
            assert _narrow(code, tx.lookup(code), rep, {})[3] != tx.HUMAN, code

    def test_every_open_finding_names_a_component(self, svc):
        out = start(svc, {"events": [make_event(event_status="maybe", affected_companies=[make_company(company_id=TE)])],
                          "confidence": 0.3})
        t = ticket_of(svc, out)
        assert {f["responsible_component"] for f in t["findings"]} <= set(uf.COMPONENTS)
        text = json.dumps([r["payload"] for r in svc.repository.records()], default=str)
        assert not [w for w in LEGACY if f'"{w}"' in text] and not [w for w in LEGACY if f'"{w}"' in json.dumps(t)]

    @pytest.mark.parametrize("code,component", [
        ("company_not_mentioned", "jais"), ("company_reference_ambiguous", "jais"), ("event_label_unsupported", "jais"),
        ("inconsistent_event_sentiment", "jais"), ("event_sentiment_contradicted_by_quote", "jais"),
        ("evidence_names_other_company", "jais"), ("generation_status_unverified", "jais"),
        ("missing_model_output", "jais"), ("unstable_article_sentiment", "laya"), ("missing_laya_record", "laya"),
        ("company_outside_poc_universe", "jais"),
        ("company_mention_not_verifiable", "data_temporal_alignment"), ("effective_date_after_close", "data_temporal_alignment")])
    def test_destination_of_each_code(self, code, component):
        origin, _, _, route, _ = _narrow(code, tx.lookup(code), {"results": []}, {})
        assert uf.responsible_component(uf.action_type(code, route), origin, code) == component


class TestAttempts:
    def test_several_guardrails_fail_and_one_request_carries_them_all(self, svc):
        out = start(svc, {"events": [make_event(event_status="maybe", evidence_text="نص غير موجود في المقال إطلاقا")],
                          "confidence": 0.3})
        t = ticket_of(svc, out)
        assert {"G1", "G3", "G6"} <= set(t["failed_guardrails"]) and t["attempt_count"] == 0 and t["max_attempts"] == 2
        assert all(f["evidence"] and f["reason"] and f["required_action"] for f in t["findings"])
        assert len(svc.tickets.tickets()) == 1

    def test_pass_at_the_first_attempt_ends_the_loop(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        r = fix(svc, t, GOOD)
        assert r["processing_status"] == "RESOLVED" and r["attempt_count"] == 1 and r["level2_units"]
        assert refused(svc, answer(t, infer=True, updated_prediction=GOOD, resolution_evidence=[
            {"source": "mock", "detail": "a second vote"}])) == "ticket_closed"

    def test_pass_at_the_second_attempt(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        r1 = fix(svc, t, bad("perhaps"))
        t1 = svc.tickets.get(t["ticket_id"])["ticket"]
        assert r1["processing_status"] == "PENDING" and t1["attempt_count"] == 1 and t1["revision"] > t["revision"]
        assert t1["attempt_history"][0]["attempt_number"] == 1 and t1["attempt_history"][0]["blocking_remaining"]
        r2 = fix(svc, t, GOOD, "2")
        assert r2["processing_status"] == "RESOLVED" and r2["attempt_count"] == 2

    def test_another_guardrail_does_not_reset_the_counter(self, svc):
        t = ticket_of(svc, start(svc, BAD))                                          # G1
        r1 = fix(svc, t, {"events": [make_event()], "confidence": 0.2})              # now only G6 fails
        assert r1["attempt_count"] == 1 and r1["processing_status"] == "PENDING"
        r2 = fix(svc, t, {"events": [make_event(evidence_text="نص غير موجود في المقال إطلاقا")], "confidence": 0.9}, "2")
        assert r2["attempt_count"] == 2 and r2["processing_status"] == "CLOSED_REJECTED" and not r2["level2_units"]
        assert r2["article_release"]["article_decision"] == "REJECT"

    def test_rejection_keeps_every_unresolved_finding(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        fix(svc, t, bad("perhaps"))
        r = fix(svc, t, bad("unknown"), "2")
        end = svc.tickets.get(t["ticket_id"])["ticket"]
        assert end["processing_status"] == "CLOSED_REJECTED" and end["findings"] and r["remaining_findings"]
        assert svc.repository.records("reject_audit")[-1]["payload"]["units"][0]["errors"][0]["code"] == "invalid_category"
        assert len(end["attempt_history"]) == 2

    def test_an_article_rejected_after_corrections_releases_nothing(self, svc):
        out = start(svc, two())
        assert out["article_release"]["level2_status"] == "held" and len(out["article_release"]["held_units"]) == 1
        t = ticket_of(svc, out)
        fix(svc, t, two("perhaps"))
        r = fix(svc, t, two("unknown"), "2")
        rel = r["article_release"]
        assert rel["article_decision"] == "REJECT" and rel["level2_status"] == "none" and r["level2_units"] == []
        assert "PASS" in r["unit_decisions"].values()                                # the decision of the unit is kept
        assert start(svc, two())["corrected_units"] == []

    def test_model_and_upstream_corrections_share_one_counter(self, svc):
        t = ticket_of(svc, start(svc, EMPTY))
        r1 = svc.submit_response(answer(t, "PARTIALLY_RESOLVED", updated_generation_metadata={
            "generation_status": "failed", "run_error": "CUDA out of memory"}))
        assert r1["attempt_count"] == 1 and not r1["inference_performed"]
        r2 = fix(svc, t, BAD, "2")
        assert r2["attempt_count"] == 2 and r2["processing_status"] == "CLOSED_REJECTED"

    @pytest.mark.parametrize("status,kw", [
        ("UNRESOLVED", {"actions": ["inspected_generation_logs"]}), ("FAILED", {"infer": True}),
        ("PARTIALLY_RESOLVED", {"actions": ["no_action"]}),
        ("UNRESOLVED", {"updated_generation_metadata": {"prompt_version": "p-7"}})])
    def test_an_answer_without_a_correction_is_no_attempt(self, svc, status, kw):
        t = ticket_of(svc, start(svc, EMPTY))
        for _ in range(3):
            r = svc.submit_response(answer(t, status, **kw))
        assert r["attempt_count"] == 0 and r["processing_status"] == "PENDING" and svc.attempts_used("17407", JAIS) == 0

    def test_a_repeated_answer_is_counted_once(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        a = answer(t, infer=True, updated_prediction=bad("perhaps"))
        assert svc.submit_response(a)["attempt_count"] == 1
        assert svc.submit_response(a)["duplicate"] and svc.attempts_used("17407", JAIS) == 1

    def test_missing_answer_never_changes_anything(self, svc):
        first = start(svc, BAD)
        n = len(svc.repository.records())
        for _ in range(3):
            again = start(svc, BAD)
        assert again["ticket_status"] == "PENDING" and len(svc.repository.records()) == n
        assert ticket_of(svc, first)["attempt_count"] == 0

    def test_counter_survives_a_restart(self, cfg, ctx, tmp_path):
        def service():
            return FeedbackService(cfg, context=ctx, tickets_path=tmp_path / "t.jsonl",
                                   repository=JsonlFeedbackRepository(tmp_path / "fb.jsonl", allow_synthetic=True))
        s = service()
        t = ticket_of(s, start(s, BAD))
        fix(s, t, bad("perhaps"))
        s = service()
        assert s.attempts_used("17407", JAIS) == 1 and s.tickets.get(t["ticket_id"])["ticket"]["attempt_count"] == 1
        assert fix(s, t, bad("unknown"), "2")["processing_status"] == "CLOSED_REJECTED"
        assert start(service(), BAD)["corrected_units"] == []


class TestFatalErrors:
    def test_fatal_error_is_rejected_at_once_without_a_ticket(self, svc):
        art = make_article(published_at="2030-01-01T10:00:00+02:00", effective_trade_date="2030-01-01")
        out = start(svc, GOOD, article=art)
        assert out["stop_reason"] == "terminal_error" and out["feedback_ids"]["ticket_id"] is None
        assert out["attempts_used"] == 0 and set(out["final_decisions"].values()) == {"REJECT"}
        assert svc.repository.records("reject_audit") and not svc.tickets.tickets()

    def test_foreign_model_and_later_information_are_no_attempts(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        for kw in ({"model_name": "other"}, {"context_max_published_at": "2030-01-01T00:00:00+02:00"}):
            assert refused(svc, answer(t, infer=True, updated_prediction=GOOD, **kw)) == "integrity_violation"
        assert svc.attempts_used("17407", JAIS) == 0


class TestQueue:
    """The same rules when JAIS answers through the correction queue file."""

    def run(self, cfg, ctx, tmp_path, *answers):
        s = FeedbackService(cfg, context=ctx, queue_path=tmp_path / "q", responses_path=tmp_path / "r",
                            repository_path=tmp_path / "fb", tickets_path=tmp_path / "t")
        out = start(s, BAD)
        for a in answers:
            rid = json.loads((tmp_path / "q").read_text(encoding="utf-8").splitlines()[-1])["request_id"]
            with (tmp_path / "r").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"request_id": rid, "model_name": JAIS, **a}) + "\n")
            s = FeedbackService(cfg, context=ctx, queue_path=tmp_path / "q", responses_path=tmp_path / "r",
                                repository_path=tmp_path / "fb", tickets_path=tmp_path / "t")
            out = start(s, BAD)
        return s, out

    @pytest.mark.parametrize("status", ["failed", "timeout"])
    def test_failure_stays_pending_until_a_real_answer(self, cfg, ctx, tmp_path, status):
        s, out = self.run(cfg, ctx, tmp_path, {"status": status})
        assert out["attempts_used"] == 0 and out["ticket_status"] == "PENDING"
        n = len(s.repository.records())
        start(s, BAD)
        assert len(s.repository.records()) == n                                      # the same failure is read once
        s, out = self.run(cfg, ctx, tmp_path, {"status": "ok", "output": GOOD})
        assert out["stop_reason"] == "passed" and out["attempts_used"] == 1 and out["ticket_status"] == "RESOLVED"

    def test_two_bad_answers_reject_the_article_and_close_its_ticket(self, cfg, ctx, tmp_path):
        s, out = self.run(cfg, ctx, tmp_path, {"status": "ok", "output": bad("perhaps")}, {"status": "ok", "output": BAD})
        assert out["stop_reason"] == "budget_exhausted" and out["ticket_status"] == "CLOSED_REJECTED"
        assert out["article_release"]["article_decision"] == "REJECT" and not out["level2_units"]
        assert ticket_of(s, out)["findings"] and len(ticket_of(s, out)["attempt_history"]) == 2
        assert len((tmp_path / "q").read_text(encoding="utf-8").splitlines()) == 2                   # no third request


class TestDeliveredCorrection:
    """Laya and the data component answer by delivering their record again."""

    @staticmethod
    def art(hhmm):
        """Verified Ramadan close 13:30: an article published later on that session is an open question about its date."""
        return make_article(published_at=f"2022-04-04T{hhmm}:00+02:00", effective_trade_date="2022-04-04",
                            collected_at="2022-04-05T10:00:00+02:00")

    @pytest.fixture
    def ctx(self, ctx):
        cal = TradingCalendar(_sessions(date(2022, 3, 1), date(2022, 5, 31)), session_hours=RAMADAN)
        return {**ctx, "trading_calendar": cal}

    def test_a_new_dates_record_is_one_attempt(self, svc):
        first = start(svc, GOOD, article=self.art("13:45"))
        assert ticket_of(svc, first)["findings"][0]["responsible_component"] == "data_temporal_alignment"
        out = start(svc, GOOD, article=self.art("12:00"))
        assert out["stop_reason"] == "passed" and svc.attempts_used("17407", JAIS) == 1
        assert ticket_of(svc, first)["processing_status"] == "SUPERSEDED"
        start(svc, GOOD, article=self.art("12:00"))
        assert svc.attempts_used("17407", JAIS) == 1

    def test_two_useless_deliveries_reject(self, svc):
        start(svc, GOOD, article=self.art("13:45"))
        o1 = start(svc, GOOD, article=self.art("14:00"))
        assert o1["ticket_status"] == "PENDING" and ticket_of(svc, o1)["attempt_count"] == 1
        o2 = start(svc, GOOD, article=self.art("14:10"))
        assert o2["ticket_status"] == "CLOSED_REJECTED" and o2["article_release"]["article_decision"] == "REJECT"

    def test_new_source_company_tags_are_no_answer_and_open_nothing(self, svc):
        start(svc, BAD)
        start(svc, BAD, article=make_article(company_ids=[TE]))
        assert svc.attempts_used("17407", JAIS) == 0 and len(svc.tickets.tickets()) == 1

    def test_a_new_extraction_or_configuration_is_no_answer(self, svc, cfg):
        start(svc, BAD)
        start(svc, bad("perhaps"))
        assert svc.attempts_used("17407", JAIS) == 0
        start(svc, GOOD, article=self.art("13:45"), aid="17407")
        cfg["_config_hash"] = "another"
        start(svc, GOOD, article=self.art("12:00"), aid="17407")
        assert svc.attempts_used("17407", JAIS) == 0


@pytest.mark.parametrize("jais", ["positive", "negative", "neutral"])
@pytest.mark.parametrize("laya", [(0.9, 0.05, 0.05), (0.05, 0.9, 0.05), (0.05, 0.05, 0.9)])
def test_a_disagreement_alone_never_asks_for_a_correction(svc, jais, laya):
    pol = {"positive": 0.6, "negative": -0.6, "neutral": 0.0}[jais]
    ev = make_event(affected_companies=[make_company(sentiment_polarity=jais, sentiment_intensity=pol)])
    out = start(svc, {"events": [ev], "confidence": 0.9}, laya=make_laya(*laya))
    codes = {e["code"] for r in svc.repository.records("evaluation")[0]["payload"]["reports"] for e in r["errors"]}
    assert not codes & {"material_sentiment_disagreement", "independent_signal_conflict"}
    if not codes:
        assert out["article_release"]["article_decision"] == "PASS" and not svc.tickets.tickets()


def test_same_answers_give_the_same_result(cfg, ctx):
    def once():
        s = FeedbackService(cfg, context=ctx, repository=InMemoryFeedbackRepository(allow_synthetic=True))
        t = ticket_of(s, start(s, two()))
        rs = [fix(s, t, two("perhaps")), fix(s, t, {"events": [make_event(), two()["events"][1]], "confidence": 0.9}, "2")]
        return [{k: v for k, v in r.items() if k != "timestamp"} for r in rs]
    a, b = once(), once()
    for r in (*a, *b):
        r["article_release"].pop("run_id", None)
    assert a == b and a[-1]["processing_status"] == "RESOLVED" and len(a[-1]["level2_units"]) == 2


def test_the_original_prediction_is_never_modified(svc):
    out = two()
    before = json.dumps(out, sort_keys=True)
    t = ticket_of(svc, start(svc, out))
    fix(svc, t, two("perhaps"))
    end = svc.tickets.get(t["ticket_id"])["ticket"]
    assert json.dumps(out, sort_keys=True) == before == json.dumps(end["original_prediction"], sort_keys=True)
    assert jais_envelope(out)["output"] == out and NO_EVENT
