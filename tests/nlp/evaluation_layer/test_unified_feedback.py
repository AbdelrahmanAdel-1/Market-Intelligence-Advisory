"""v1.3: unified schemas 01-04, the three decision branches, the two feedback paths and the NLP Level 1 responses.

Every response here is a MOCK written by the test (provenance kind "mock"); no model runs and no real correction is
claimed. Mock responses are accepted only by repositories created with allow_synthetic=True."""
import copy
import json
from pathlib import Path

import pytest
from el_helpers import (
    ALIAS_CSV,
    JAIS,
    NO_EVENT,
    TE,
    TEXT,
    jais_envelope,
    make_article,
    make_company,
    make_event,
    make_laya,
)
from test_evidence_and_article_release import laya as laya_with_methods

from egx_mi.nlp.evaluation_layer import guardrails, long_term
from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer import unified_feedback as uf
from egx_mi.nlp.evaluation_layer import unified_schemas as us
from egx_mi.nlp.evaluation_layer.feedback_repository import (
    InMemoryFeedbackRepository,
    JsonlFeedbackRepository,
    SyntheticRecordRefused,
)
from egx_mi.nlp.evaluation_layer.fine_tuning import prepare_dataset
from egx_mi.nlp.evaluation_layer.service import FeedbackService
from egx_mi.nlp.evaluation_layer.tickets import ResponseRefused, TicketStore

DOCS = Path(__file__).parents[3] / "docs" / "nlp" / "evaluation_layer"
GOOD = {"events": [make_event()], "confidence": 0.9}
BAD = {"events": [make_event(event_status="maybe")], "confidence": 0.9}              # E1, same-model correction
EMPTY = {"events": [], "confidence": 0.9}
OTHER = {"events": [make_event(affected_companies=[make_company(company_id=TE)])], "confidence": 0.9}
MOCK = {"kind": "mock"}
LOG = [{"source": "mock generation log", "detail": "line 1"}]


@pytest.fixture
def svc(cfg, ctx):
    return FeedbackService(cfg, context=ctx, repository=InMemoryFeedbackRepository(allow_synthetic=True))


@pytest.fixture
def opposite(monkeypatch, cfg):
    """A stable, directly comparable Laya record of the opposite direction (as in test_evidence_and_article_release), under
    the strict policy: an uncertainty about the extraction model's direction."""
    cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "review"
    real = guardrails.laya_diagnostics
    monkeypatch.setattr(guardrails, "laya_diagnostics", lambda r: {
        **real({k: v for k, v in r.items() if k != "aggregation_results"}), "methods_agree_recomputed": True})
    monkeypatch.setattr(guardrails, "validate_laya_record", lambda *a: [])
    return laya_with_methods("negative")


def start(svc, output, aid="17407", article=None, laya="default", **env):
    art = article or make_article(article_id=aid)
    lay = make_laya(article_id=aid) if laya == "default" else laya
    return svc.loop1(art, jais_envelope(output, article_id=aid, **env), lay)


def ticket_of(svc, out):
    return svc.tickets.get(out["feedback_ids"]["ticket_id"])["ticket"]


def answer(t, status="RESOLVED", actions=("recovered_generation_metadata",), infer=False, **kw):
    r = {**{k: t[k] for k in ("feedback_id", "ticket_id", "article_id", "lineage_id")}, "processing_status": status,
         "inference_performed": infer, "actions_performed": list(actions), "resolved_findings": [],
         "unresolved_findings": [], "resolution_evidence": LOG, "schema_version": "1.4", "provenance": MOCK}
    if infer:
        r.update(model_name=JAIS, actions_performed=["same_model_inference"])
    return {**r, **kw}


def refused(svc, resp):
    with pytest.raises(ResponseRefused) as e:
        svc.submit_response(resp)
    return e.value.code


class TestSchemas:
    def test_documents_equal_the_code_and_are_valid_json_schema(self):
        js = pytest.importorskip("jsonschema")
        files = {p.name.removesuffix(".schema.json"): p for p in (DOCS / "schemas" / "v1.4").glob("*.json")}
        assert set(files) == set(us.SCHEMAS) and len(us.SCHEMAS) == 5
        for n, p in files.items():
            doc = json.loads(p.read_text(encoding="utf-8"))
            assert doc == json.loads(json.dumps(us.document(n)))
            js.Draft202012Validator.check_schema(doc)

    def test_real_objects_satisfy_jsonschema_and_own_validator(self, svc):
        js = pytest.importorskip("jsonschema")
        t = ticket_of(svc, start(svc, BAD))
        r = svc.repository
        objs = {"01_unified_guardrail_output": r.records("guardrail_result")[0]["payload"]["results"][0],
                "02_evaluation_feedback": r.records("evaluation_feedback")[0]["payload"]["feedback"],
                "03_immediate_correction_feedback": t, "nlp_correction_response": answer(t),
                "04_long_term_improvement_feedback": svc.long_term_records()[0]}
        for n, o in objs.items():
            js.validate(o, us.SCHEMAS[n])
            assert us.validate(o, us.SCHEMAS[n]) == []

    @pytest.mark.parametrize("change,part", [
        ({"status": "pass"}, "status"), ({"schema_version": "1.3"}, "1.4"), ({"evidence": "x"}, "evidence"),
        ({"blocking": 1}, "blocking"), ({"extra": 1}, "extra"), ({"guardrail_id": "G9"}, "G9"), ({"reason": ""}, "empty")])
    def test_validator_rejects(self, cfg, ctx, svc, change, part):
        o = svc.unified_results(make_article(), jais_envelope(GOOD), svc.evaluate(
            make_article(), jais_envelope(GOOD), make_laya()))[1][0]
        assert us.validate(o, us.GUARDRAIL_OUTPUT) == []
        assert part in " ".join(us.validate({**o, **change}, us.GUARDRAIL_OUTPUT))

    def test_exact_numbers_of_the_architecture(self):
        assert us.PATHS == ("immediate_correction", "long_term_improvement")
        assert len(us.CATEGORIES) == len(us.BUCKETS) == len(tx.CATEGORIES) == 6 and us.BUCKETS["E2"] == "ENTITY"
        assert set(uf.MIGRATION) == set(tx.ROUTES) and {m["v1_2"] for m in uf.MIGRATION.values()} == set(tx.ROUTES.values())
        assert {m["path"] for m in uf.MIGRATION.values()} == {*us.PATHS, None}
        for terminal in (tx.TERMINAL, tx.INFO):
            assert uf.MIGRATION[terminal]["path"] is None


class TestUnifiedGuardrailOutput:
    @pytest.mark.parametrize("output,laya", [(GOOD, "d"), (BAD, "d"), (OTHER, "d"), (EMPTY, "d"), (None, "d"), (GOOD, None),
                                             ({"events": [make_event(confidence=None)], "confidence": 0.1}, "d")])
    def test_all_eight_guardrails_and_the_decision_is_carried(self, cfg, svc, output, laya):
        env = jais_envelope(output)
        for r in svc.evaluate(make_article(), env, make_laya() if laya else None):
            o = uf.guardrail_outputs(r, cfg, "ev-1")
            assert [x["guardrail_id"] for x in o] == [f"G{i}" for i in range(1, 9)]
            assert uf.decision_from_outputs(o, cfg, r["attempt_count"]) == r["decision"]
            g5 = o[4]
            assert g5["status"] == "SKIPPED" and "disabled" in g5["reason"] and not g5["blocking"]

    def test_missing_reference_is_error_not_passed(self, cfg):
        s = FeedbackService(cfg, context={"now": None})                      # no alias reference: G2 cannot run fully
        r = s.evaluate(make_article(), jais_envelope(GOOD), make_laya())[0]
        o = uf.guardrail_outputs(r, cfg, "ev")
        assert r["decision"] == "REVIEW" and uf.decision_from_outputs(o, cfg) == "REVIEW"
        assert any(x["blocking"] for x in o)

    def test_not_evaluated_mandatory_guardrail_gives_a_complete_ticket(self, cfg, svc):
        r = copy.deepcopy(svc.evaluate(make_article(), jais_envelope(GOOD), make_laya()))
        g2 = r[0]["results"][1]
        g2.update(status="not_evaluated", errors=[], flags=[], details={"reason": "no reference"})
        r[0].update(decision="REVIEW", decision_reason="mandatory guardrail not evaluated: G2",
                    reason_type="incomplete_evaluation", errors=[], enters_level2=False)
        r[0]["article_release"]["article_decision"] = "REVIEW"
        o = uf.guardrail_outputs(r[0], cfg, "ev")
        assert o[1]["status"] == "ERROR" and o[1]["blocking"] and uf.decision_from_outputs(o, cfg) == "REVIEW"
        opened = svc.immediate.open(make_article(), jais_envelope(GOOD), None, r)
        t = svc.tickets.get(opened["ticket_id"])["ticket"]
        assert t["error_codes"] == [uf.INCOMPLETE] and t["action_types"] == ["resolve_reference_data"]


class TestThreeBranches:
    def test_pass_has_no_feedback(self, svc):
        out = start(svc, GOOD)
        assert out["article_release"]["level2_status"] == "released" and out["feedback_ids"]["ticket_id"] is None
        kinds = {r["kind"] for r in svc.repository.records()}
        assert "guardrail_result" in kinds
        assert not kinds & {"evaluation_feedback", "correction_ticket", "long_term_feedback", "reject_audit"}

    def test_reject_is_terminal_and_audited(self, svc):
        out = start(svc, GOOD, article=make_article(published_at="2030-01-01T10:00:00+02:00"))
        assert set(out["final_decisions"].values()) == {"REJECT"} and out["feedback_ids"]["ticket_id"] is None
        audit = svc.repository.records("reject_audit")
        assert len(audit) == 1 and audit[0]["payload"]["output_blocked"] and audit[0]["payload"]["units"][0]["errors"]
        assert not svc.repository.records("evaluation_feedback") and not svc.tickets.tickets()
        assert not svc.long_term_records() and svc.guardrail_results("17407")

    def test_review_takes_exactly_the_two_paths(self, svc):
        out = start(svc, BAD)
        row = svc.repository.records("evaluation_feedback")[0]["payload"]
        assert [p["path"] for p in row["routing"]] == list(us.PATHS)
        assert row["routing"][1]["resolves_current_prediction"] is False
        assert out["ticket_status"] == "PENDING" and out["article_release"]["level2_status"] == "none"
        lt = svc.long_term_records()[0]                                  # exists while the correction is still open
        assert lt["resolution_status"] == "PENDING" and lt["final_decision"] == "REVIEW" and lt["revision"] == 1
        assert {row["feedback"]["feedback_id"], ticket_of(svc, out)["feedback_id"]} == {lt["feedback_id"]}

    def test_preview_names_the_branch(self, svc):
        body = lambda o, **a: (make_article(**a), jais_envelope(o), make_laya())
        assert svc.feedback_preview(*body(GOOD))["branch"] == "level_2"
        rej = svc.feedback_preview(*body(GOOD, published_at="2030-01-01T10:00:00+02:00"))
        assert rej["branch"] == "blocked_and_audited" and rej["feedback_paths"] == [] and rej["evaluation_feedback"] is None
        assert len(svc.feedback_preview(*body(BAD))["feedback_paths"]) == 2 and not svc.repository.records()


class TestTickets:
    def test_ticket_is_complete_and_repository_holds_no_text(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        assert t["article_text"] == TEXT and len(t["poc_company_universe"]) == 15 and t["original_prediction"] == BAD
        assert t["max_attempts"] == 2 and t["attempt_count"] == 0 and t["model_name"] == JAIS
        assert "generation_status" in t["original_generation_metadata"]["missing_fields"]
        assert t["findings"][0]["required_action"] and t["feedback_buckets"] == ["STRUCTURAL"]
        assert TEXT not in json.dumps(svc.repository.records(), ensure_ascii=False)

    def test_several_findings_are_combined_without_losing_evidence(self, svc):
        out = {"events": [make_event(event_status="maybe"),
                          make_event(event_type="earnings", affected_companies=[make_company(company_id=TE)])],
               "confidence": 0.1}
        t = ticket_of(svc, start(svc, out))
        assert len(svc.tickets.tickets()) == 1 and {"STRUCTURAL", "ENTITY", "RELIABILITY"} <= set(t["feedback_buckets"])
        codes = {e["code"] for r in svc.repository.records("evaluation")[0]["payload"]["reports"] for e in r["errors"]}
        assert set(t["error_codes"]) == codes
        low = [f for f in t["findings"] if f["error_code"] == "low_confidence"]
        assert len(low) == 1 and len(low[0]["evaluation_unit_ids"]) == 2     # one article-level problem, both units named
        msgs = {e["message"] for r in svc.repository.records("evaluation")[0]["payload"]["reports"] for e in r["errors"]}
        assert msgs <= set(t["evidence"])
        assert "allowed_company_candidates" not in " ".join(t["required_actions"])          # a name of the v1.2 packet

    def test_same_input_never_gets_a_second_ticket_and_a_new_prediction_replaces_it(self, svc):
        a = start(svc, BAD)
        n = len(svc.repository.records())
        assert start(svc, BAD)["feedback_ids"] == a["feedback_ids"] and len(svc.repository.records()) == n
        b = start(svc, EMPTY)
        st = {t["ticket_id"]: t["processing_status"] for t in svc.tickets.tickets()}
        assert st == {a["feedback_ids"]["ticket_id"]: "SUPERSEDED", b["feedback_ids"]["ticket_id"]: "PENDING"}
        assert refused(svc, answer(svc.tickets.get(a["feedback_ids"]["ticket_id"])["ticket"])) == "ticket_closed"
        start(svc, BAD)                                             # the first input again: its ticket is open again
        assert ticket_of(svc, a)["processing_status"] == "PENDING" and ticket_of(svc, b)["processing_status"] == "SUPERSEDED"

    def test_a_former_human_case_goes_to_the_extraction_model(self, svc, opposite):
        out = start(svc, GOOD, laya=opposite)
        t = ticket_of(svc, out)
        assert t["error_codes"] == ["material_sentiment_disagreement"] and t["action_types"] == ["same_model_correction"]
        assert t["processing_status"] == "PENDING" and out["article_release"]["level2_status"] == "none"
        assert t["findings"][0]["responsible_component"] == "jais"
        assert any("force agreement" in c for c in t["constraints"])


class TestResponsesWithoutInference:
    def test_recovered_metadata_resolves_an_empty_output(self, svc):
        out = start(svc, EMPTY)
        t = ticket_of(svc, out)
        assert t["action_types"] == ["recover_generation_metadata"]
        r = svc.submit_response(answer(t, updated_generation_metadata=NO_EVENT, model_version="v1"))
        assert r["accepted"] and r["re_evaluated"] and r["processing_status"] == "RESOLVED"
        assert r["attempt_count"] == 1 and r["upstream_resolution_count"] == 1   # an upstream correction is an attempt
        assert svc.attempts_used("17407", JAIS) == 1
        again = start(svc, EMPTY)
        assert again["ticket_status"] == "RESOLVED" and len(again["corrected_units"]) == 1
        assert long_term.latest(svc.repository.records(), True)[0]["resolution_status"] == "RESOLVED"
        assert svc.long_term_records()[0]["resolution_status"] == "PENDING"       # the default view ignores mock corrections

    def test_empty_without_proof_stays_in_review(self, svc):
        t = ticket_of(svc, start(svc, EMPTY))
        r = svc.submit_response(answer(t, "UNRESOLVED", updated_generation_metadata={"generation_status": "success"}))
        assert r["processing_status"] == "PENDING" and r["level2_units"] == []
        assert ticket_of(svc, {"feedback_ids": t})["error_codes"] == ["generation_status_unverified"]

    def test_partial_facts_are_kept(self, svc):
        t = ticket_of(svc, start(svc, EMPTY))
        svc.submit_response(answer(t, "PARTIALLY_RESOLVED", updated_generation_metadata={"prompt_version": "p-7"}))
        t2 = svc.tickets.get(t["ticket_id"])["ticket"]
        assert t2["prompt_version"] == "p-7" and t2["processing_status"] == "PENDING"

    def test_metadata_that_reveals_a_failure_updates_the_ticket(self, svc):
        t = ticket_of(svc, start(svc, EMPTY))
        r = svc.submit_response(answer(t, "PARTIALLY_RESOLVED", updated_generation_metadata={
            "generation_status": "failed", "run_error": "CUDA out of memory"}))
        t2 = svc.tickets.get(t["ticket_id"])["ticket"]
        assert r["accepted"] and t2["action_types"] == ["reprocess_failed_generation"] and t2["processing_status"] == "PENDING"
        ok = svc.submit_response(answer(t2, infer=True, updated_prediction=GOOD))          # then one same-model rerun
        assert ok["processing_status"] == "RESOLVED" and ok["attempt_count"] == 2

    def test_lost_events_are_recovered(self, svc):
        pc = {"status": "partial", "candidate_events": 2, "emitted_events": 1, "source": "production",
              "dropped": [{"stage": "attribution", "reason": "attribution_validation_failed"}]}
        out = start(svc, GOOD, generation_status="success", pipeline_completeness=pc)
        t = ticket_of(svc, out)
        assert t["error_codes"] == ["event_extraction_loss"] and t["action_types"] == ["recover_lost_events"]
        assert out["article_release"]["level2_status"] == "held"                               # the PASS unit waits
        second = make_event(event_type="earnings")
        r = svc.submit_response(answer(t, actions=["recovered_events"], updated_prediction={
            "events": [make_event(), second], "confidence": 0.9}, updated_generation_metadata={
            "pipeline_completeness": {"status": "complete", "candidate_events": 2, "emitted_events": 2, "dropped": []}}))
        assert r["processing_status"] == "RESOLVED" and len(r["level2_units"]) == 2 and r["attempt_count"] == 1
        units = start(svc, GOOD, generation_status="success", pipeline_completeness=pc)["corrected_units"]
        assert sorted(bool(u.get("held_original")) for u in units) == [False, True]

    def test_company_missing_from_the_source_tags_opens_no_ticket(self, svc):
        out = start(svc, GOOD, article=make_article(company_ids=[TE]))
        assert out["article_release"]["article_decision"] == "PASS" and not svc.tickets.tickets()

    def test_correction_request_gives_the_complete_universe_as_a_neutral_list(self, svc, cfg):
        a = ticket_of(svc, start(svc, BAD, article=make_article(company_ids=[TE])))
        assert a["poc_company_universe"] == [c["company_id"] for c in
                                             cfg["guardrails"]["G2_target_grounding"]["poc_company_universe"]]
        assert "not a hint" in " ".join(a["constraints"]) and "correct event" in " ".join(a["constraints"])

    @pytest.mark.parametrize("kw,code", [
        ({"resolution_evidence": []}, "missing_evidence"),
        ({"updated_generation_metadata": {"invented": 1}}, "unknown_metadata"),
        ({"updated_generation_metadata": None, "updated_prediction": GOOD}, "unexplained_change"),
        ({"inference_performed": True}, "inconsistent_response"), ({"lineage_id": "x"}, "identity_mismatch"),
        ({"article_id": "9"}, "identity_mismatch"), ({"ticket_id": "tk-x"}, "unknown_ticket"),
        ({"schema_version": "1.2"}, "invalid_response"), ({"actions_performed": []}, "invalid_response"),
        ({"surprise": 1}, "invalid_response")])
    def test_unusable_responses_change_nothing(self, svc, kw, code):
        t = ticket_of(svc, start(svc, EMPTY))
        n = len(svc.repository.records())
        assert refused(svc, answer(t, **{"updated_generation_metadata": NO_EVENT, **kw})) == code
        assert len(svc.repository.records()) == n and svc.tickets.get(t["ticket_id"])["ticket"] == t

    def test_mock_responses_are_refused_by_a_production_repository(self, cfg, ctx):
        s = FeedbackService(cfg, context=ctx)
        t = ticket_of(s, start(s, EMPTY))
        assert refused(s, answer(t, updated_generation_metadata=NO_EVENT)) == "mock_response"
        with pytest.raises(SyntheticRecordRefused):
            s.repository.append("nlp_response", {}, synthetic=True)

    def test_answers_without_a_correction_leave_the_ticket_pending(self, svc):
        t = ticket_of(svc, start(svc, EMPTY))
        for i in range(8):
            r = svc.submit_response(answer(t, "UNRESOLVED", actions=["inspected_generation_logs"], resolution_evidence=[
                {"source": "mock", "detail": f"nothing found, search {i}"}]))
        assert r["processing_status"] == "PENDING" and not r["re_evaluated"] and r["attempt_count"] == 0

    @pytest.mark.parametrize("kw", [
        {"actions": ["recorded_human_verification"], "human_verification": {"verified_by": "x", "verdict": "confirmed"}},
        {"actions": ["requested_human_verification"]}, {"status": "HUMAN_VERIFICATION_REQUESTED"}])
    def test_human_verdicts_are_no_longer_accepted(self, svc, opposite, kw):
        t = ticket_of(svc, start(svc, GOOD, laya=opposite))
        assert refused(svc, answer(t, **kw)) == "human_review_removed"
        assert svc.tickets.get(t["ticket_id"])["ticket"] == t


class TestResponsesWithInference:
    def test_success_releases_and_keeps_both_predictions(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        r = svc.submit_response(answer(t, infer=True, updated_prediction=GOOD))
        lt = long_term.latest(svc.repository.records(), True)[0]
        assert r["outcome"] == "resolved" and r["processing_status"] == "RESOLVED" and r["attempt_count"] == 1
        assert lt["original_prediction"] == BAD and lt["corrected_prediction"] == GOOD and lt["final_decision"] == "PASS"
        assert lt["correction_history"][0]["kind"] == "model_inference" and lt["revision"] == 2
        assert lt["reevaluation_results"]["units"][0]["decision"] == "PASS"

    def test_failed_runs_are_no_attempts_and_two_bad_corrections_reject(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        for i in "123":
            r = svc.submit_response(answer(t, "FAILED", infer=True, resolution_evidence=[{"source": "m", "detail": i}]))
            assert r["outcome"] == "provider_failure" and r["attempt_count"] == 0 and r["processing_status"] == "PENDING"
        still = lambda c: {"events": [make_event(event_status=c)], "confidence": 0.9}
        r1 = svc.submit_response(answer(t, infer=True, updated_prediction=still("perhaps")))
        assert r1["attempt_count"] == 1 and r1["re_evaluated"] and r1["processing_status"] == "PENDING"
        r2 = svc.submit_response(answer(t, infer=True, updated_prediction=still("unknown")))
        assert [f["error_code"] for f in r2["remaining_findings"]] == ["invalid_category"]
        assert r2["attempt_count"] == 2 and r2["processing_status"] == "CLOSED_REJECTED" and r2["level2_units"] == []
        assert svc.repository.records("reject_audit")
        assert refused(svc, answer(t, infer=True, updated_prediction=GOOD)) == "ticket_closed"

    def test_uncertain_case_is_rejected_after_two_attempts(self, svc, opposite):
        t = ticket_of(svc, start(svc, GOOD, laya=opposite))
        for i in "12":
            r = svc.submit_response(answer(t, infer=True, updated_prediction=GOOD, resolution_evidence=[
                {"source": "m", "detail": i}]))
        assert r["processing_status"] == "CLOSED_REJECTED" and r["attempt_count"] == 2 and r["level2_units"] == []
        assert refused(svc, answer(t, infer=True, updated_prediction=BAD)) == "ticket_closed"

    def test_mixed_article_shows_every_finding_and_stays_open(self, svc, opposite):
        t = ticket_of(svc, start(svc, {"events": [make_event(event_status="maybe")], "confidence": 0.9}, laya=opposite))
        assert {f["error_code"]: f["resolution_status"] for f in t["findings"]} == {
            "invalid_category": "PENDING", "material_sentiment_disagreement": "PENDING"}
        fail = lambda i: svc.submit_response(answer(t, "FAILED", infer=True, resolution_evidence=[
            {"source": "m", "detail": i}]))["processing_status"]
        assert t["processing_status"] == "PENDING" == fail("1")

    def test_unchanged_prediction_is_a_completed_attempt(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        r = svc.submit_response(answer(t, infer=True, updated_prediction=BAD))
        assert r["outcome"] == "no_progress" and r["re_evaluated"] and r["attempt_count"] == 1
        assert r["processing_status"] == "PENDING"                                       # one attempt is left

    def test_other_model_and_later_information_are_refused(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        assert refused(svc, answer(t, infer=True, updated_prediction=GOOD, model_name="qwen3.5:9b")) == "integrity_violation"
        assert refused(svc, answer(t, infer=True, updated_prediction=GOOD, model_name=None)) == "missing_model"
        assert refused(svc, answer(t, infer=True, updated_prediction=GOOD, context_max_published_at=
                                   "2021-12-01T00:00:00+02:00")) == "integrity_violation"
        assert svc.attempts_used("17407", JAIS) == 0

    def test_regression_is_not_accepted(self, svc):
        out = {"events": [make_event(event_status="maybe"), make_event(event_type="earnings")], "confidence": 0.9}
        t = ticket_of(svc, start(svc, out))
        worse = {"events": [make_event(), make_event(event_type="earnings", time_horizon="bad")], "confidence": 0.9}
        r = svc.submit_response(answer(t, infer=True, updated_prediction=worse))
        assert r["outcome"] == "regression" and not r["accepted"] and r["processing_status"] == "PENDING"
        assert svc.tickets.get(t["ticket_id"])["ticket"]["current_prediction"] == out

    def test_same_answer_twice_is_processed_once(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        a = answer(t, infer=True, updated_prediction=BAD)
        svc.submit_response(a)
        n = len(svc.repository.records())
        again = svc.submit_response({**a, "timestamp": "later"})
        assert again["duplicate"] and svc.attempts_used("17407", JAIS) == 1 and len(svc.repository.records()) == n

    def test_failed_generation_is_reprocessed_and_new_findings_open_the_next_step(self, svc):
        out = start(svc, None, run_error="CUDA out of memory")
        t = ticket_of(svc, out)
        assert t["action_types"] == ["reprocess_failed_generation"] and t["article_text"] == TEXT
        r = svc.submit_response(answer(t, "PARTIALLY_RESOLVED", infer=True, updated_prediction=BAD))
        t2 = svc.tickets.get(t["ticket_id"])["ticket"]
        assert r["accepted"] and t2["error_codes"] == ["invalid_category"] and t2["original_prediction"] is None
        assert svc.submit_response(answer(t2, infer=True, updated_prediction=GOOD))["processing_status"] == "RESOLVED"
        assert svc.attempts_used("17407", JAIS) == 2

    def test_rerun_with_an_empty_result_needs_metadata(self, svc):
        t = ticket_of(svc, start(svc, None, run_error="CUDA out of memory"))
        r = svc.submit_response(answer(t, infer=True, updated_prediction=EMPTY))
        assert r["processing_status"] == "PENDING" and r["level2_units"] == []

    def test_record_first_evaluate_later(self, svc):
        t = ticket_of(svc, start(svc, BAD))
        assert not svc.submit_response(answer(t, infer=True, updated_prediction=GOOD), evaluate=False)["evaluated"]
        assert svc.attempts_used("17407", JAIS) == 0
        assert svc.re_evaluate(t["ticket_id"])["processing_status"] == "RESOLVED"
        with pytest.raises(ResponseRefused):
            svc.re_evaluate(t["ticket_id"])


class TestLoop1AndTicketShareOneState:
    def test_recorded_queue_response_closes_the_ticket(self, cfg, ctx, tmp_path):
        s = FeedbackService(cfg, context=ctx, queue_path=tmp_path / "q.jsonl", responses_path=tmp_path / "r.jsonl")
        out = start(s, BAD)
        assert out["stop_reason"] == "pending_external" and out["ticket_status"] == "PENDING"
        rid = json.loads((tmp_path / "q.jsonl").read_text(encoding="utf-8"))["request_id"]
        (tmp_path / "r.jsonl").write_text(json.dumps({"request_id": rid, "status": "ok", "output": GOOD,
                                                      "model_name": JAIS}) + "\n", encoding="utf-8")
        done = start(s, BAD)
        t = ticket_of(s, done)
        assert done["stop_reason"] == "passed" and t["processing_status"] == "RESOLVED" and t["attempt_count"] == 1
        lt = s.long_term_records()[0]
        assert lt["corrected_prediction"] == GOOD and len(lt["correction_history"]) == 1
        n = len(s.repository.records())
        start(s, BAD)
        assert len(s.repository.records()) == n


class TestPersistenceAndLongTerm:
    def test_everything_survives_a_restart(self, cfg, ctx, tmp_path):
        mk = lambda: FeedbackService(cfg, context=ctx, repository=JsonlFeedbackRepository(
            tmp_path / "fb.jsonl", allow_synthetic=True), tickets_path=tmp_path / "t.jsonl")
        t = ticket_of(mk(), start(mk(), EMPTY))
        s = mk()
        assert s.tickets.get(t["ticket_id"])["ticket"] == json.loads(json.dumps(t))
        s.submit_response(answer(t, updated_generation_metadata=NO_EVENT))
        s2 = mk()
        assert s2.tickets.get(t["ticket_id"])["ticket"]["processing_status"] == "RESOLVED"
        assert s2.immediate.history(t["ticket_id"])["responses"][0]["result"]["outcome"] == "resolved"
        n = len(s2.repository.records())
        assert start(s2, EMPTY)["ticket_status"] == "RESOLVED" and len(s2.repository.records()) == n

    def test_ticket_file_is_separate_and_damage_is_reported(self, cfg, ctx, tmp_path):
        s = FeedbackService(cfg, context=ctx, repository_path=tmp_path / "fb.jsonl")
        start(s, BAD)
        p = tmp_path / "fb.tickets.jsonl"
        assert p.exists() and TEXT not in (tmp_path / "fb.jsonl").read_text(encoding="utf-8")
        with p.open("ab") as fh:
            fh.write(b'{"type": "ticket", "tic')
        s2 = FeedbackService(cfg, context=ctx, repository_path=tmp_path / "fb.jsonl")
        start(s2, BAD, aid="2")
        s3 = TicketStore(p)
        assert len(s3.tickets()) == 2 and len(s3.load_errors) == 1

    def test_lost_ticket_file_is_rebuilt_without_duplicate_records(self, cfg, ctx, tmp_path):
        mk = lambda: FeedbackService(cfg, context=ctx, repository_path=tmp_path / "fb.jsonl")
        start(mk(), BAD)
        n = len(mk().repository.records())
        (tmp_path / "fb.tickets.jsonl").unlink()
        s = mk()
        assert start(s, BAD)["ticket_status"] == "PENDING" and len(s.repository.records()) == n

    def test_filters(self, svc):
        start(svc, BAD, aid="1")
        start(svc, EMPTY, aid="2", model_version="m2")
        ids = lambda **f: sorted(r["article_id"] for r in svc.long_term_records(**f))
        assert ids() == ["1", "2"] and ids(error_code="invalid_category") == ["1"] and ids(article_id="2") == ["2"]
        assert ids(bucket="STRUCTURAL", guardrail="G1", error_category="E1") == ["1", "2"] == ids(prompt_version="p")
        assert ids(model_version="m2") == ["2"] and ids(resolution_status="RESOLVED") == []
        assert ids(verification_status="unverified", final_decision="REVIEW") == ["1", "2"]
        with pytest.raises(ValueError):
            svc.long_term_records(colour="red")

    def test_patterns_count_articles_apart_from_findings(self, svc):
        for i in range(3):
            start(svc, {"events": [make_event(event_status="maybe"), make_event(
                event_type="earnings", time_horizon="bad")], "confidence": 0.9}, aid=str(i))
        s = svc.long_term_patterns()
        assert s["error_codes"] == [{"name": "invalid_category", "distinct_articles": 3, "findings": 6}]
        assert s["root_causes"][0]["root_cause"] == "model_behavior_or_prompt_instructions"
        assert s["versions"]["prompt_specific_errors"].startswith("not assessable")

    def test_components_g_and_h_take_the_standard_input(self, svc, cfg):
        for i in range(3):
            start(svc, BAD, aid=str(i))
        p = next(x for x in svc.loop2_analyze()["patterns"] if x["pattern"] == "recurring_structural_failure")
        assert p["improvement"]["target"] == "component_g" and p["long_term_input"]["distinct_articles"] == 3
        assert svc.prompt_proposal(p["pattern_id"], "p")["pattern_id"] == p["pattern_id"]
        sys_rows = svc.long_term_records(bucket="SYSTEMATIC")
        assert len(sys_rows) == 3 == len(svc.long_term_records(error_category="E6"))
        n = len(svc.repository.records())
        svc.loop2_analyze()
        assert len(svc.repository.records()) == n                                   # an unchanged pattern is stored once
        # H: unresolved or unverified corrections are never training data
        t = {x["article_id"]: x for x in svc.tickets.tickets()}
        svc.submit_response(answer(t["0"], infer=True, updated_prediction=GOOD))
        texts = {str(i): f"{TEXT} {i}" for i in range(3)}
        c = long_term.training_candidates(svc.repository.records(), texts)
        assert c["records"] == [] and sum(c["refused"].values()) == 3
        recs = copy.deepcopy(svc.repository.records())                                # as if a genuine, confirmed one
        for r in recs:
            r["synthetic"] = False
            if r["kind"] == "long_term_feedback" and r["payload"]["resolution_status"] == "RESOLVED":
                r["payload"].update(verification_status="human_verified", human_verification={"verified_by": "analyst"})
        c = long_term.training_candidates(recs, texts)
        assert [r["article_id"] for r in c["records"]] == ["0"] and c["refused"] == {"not_resolved": 2}
        ds = prepare_dataset(c["records"], cfg, validation_start="2022-01-01", test_start="2022-06-01")
        assert ds["manifest"]["eligible_examples"] == 1


class TestApiAndBatch:
    @pytest.fixture
    def client(self, svc):
        from fastapi.testclient import TestClient

        from egx_mi.nlp.evaluation_layer.api import create_app
        return TestClient(create_app(svc))

    @staticmethod
    def body(output, aid="17407"):
        return {"article": make_article(article_id=aid), "extraction": jais_envelope(output, article_id=aid),
                "laya": make_laya(article_id=aid)}

    def test_whole_immediate_path(self, client):
        c = client
        r = c.post("/v1/feedback/loop1", json=self.body(EMPTY)).json()
        assert r["ticket_status"] == "PENDING"
        rows = c.get("/v1/feedback/immediate/tickets").json()
        assert rows["total"] == 1 and "article_text" not in rows["tickets"][0]
        url = f"/v1/feedback/immediate/tickets/{r['ticket_id']}"
        t = c.get(url).json()
        assert t["article_text"] == TEXT and "article_text" not in c.get(url, params={"include_text": False}).json()
        a = answer(t, updated_generation_metadata=NO_EVENT)
        assert c.post("/v1/feedback/immediate/responses", json={**a, "schema_version": "1.2"}).status_code == 422
        bad = c.post("/v1/feedback/immediate/responses", json={**a, "lineage_id": "x"})
        assert bad.status_code == 409 and bad.json()["detail"]["code"] == "identity_mismatch"
        assert c.post("/v1/feedback/immediate/responses", params={"evaluate": False}, json=a).json()["evaluated"] is False
        done = c.post(url + "/re-evaluate").json()
        assert done["processing_status"] == "RESOLVED"
        assert c.post("/v1/feedback/immediate/responses", json=a).json()["duplicate"]
        assert c.post(url + "/re-evaluate").status_code == 409
        h = c.get(url + "/history")
        assert len(h.json()["responses"]) == 1 and TEXT not in h.text
        assert c.get("/v1/feedback/immediate/tickets").json()["total"] == 0
        assert c.get("/v1/feedback/immediate/tickets", params={"status": "RESOLVED"}).json()["total"] == 1
        for u in ("/v1/feedback/immediate/tickets/nope", "/v1/feedback/immediate/tickets/nope/history",
                  "/v1/evaluation/guardrail-results/nope"):
            assert c.get(u).status_code == 404

    def test_long_term_and_guardrail_endpoints(self, client):
        client.post("/v1/feedback/loop1", json=self.body(BAD))
        r = client.get("/v1/feedback/long-term/records", params={"bucket": "STRUCTURAL"})
        assert r.json()["total"] == 1 and TEXT not in r.text
        assert client.get("/v1/feedback/long-term/patterns").json()["records"] == 1
        g = client.get("/v1/evaluation/guardrail-results/17407", params={"guardrail": "G1", "status": "FAILED"}).json()
        assert g["evaluations"][0]["results"][0]["blocking"]

    def test_swagger_shows_two_paths(self, client):
        spec = client.get("/openapi.json").json()
        tags = {t for p in spec["paths"].values() for o in p.values() for t in o.get("tags", [])}
        assert {t for t in tags if t[0].isdigit()} == {"1 Immediate Correction", "2 Long-term Improvement"}
        assert spec["paths"]["/v1/feedback/packet"]["post"]["deprecated"]

    def test_batch_equals_api_and_protects_level2(self, cfg, ctx, tmp_path):
        from egx_mi.nlp.evaluation_layer.run import evaluate_files
        outs = {"1": GOOD, "2": BAD, "3": EMPTY}
        for n, rows in (("a", [make_article(article_id=i) for i in outs]), ("l", [make_laya(article_id=i) for i in outs]),
                        ("e", [jais_envelope(o, article_id=i) for i, o in outs.items()])):
            (tmp_path / f"{n}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows), encoding="utf-8")
        run = lambda d: evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / d, laya_path=tmp_path /
                                       "l.jsonl", aliases_path=[ALIAS_CSV], feedback_repository_path=tmp_path / "fb.jsonl")
        rows = lambda p: [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        res = run("o1")
        assert res["feedback"]["tickets"] == {"PENDING": 2}
        assert [r["article_id"] for r in rows(tmp_path / "o1" / "level2_input.jsonl")] == ["1"]
        guard = rows(tmp_path / "o1" / "guardrail_results.jsonl")
        assert len(guard) == 24
        s = FeedbackService(cfg, repository_path=tmp_path / "fb.jsonl", aliases_path=ALIAS_CSV)
        api = FeedbackService(cfg, aliases_path=ALIAS_CSV)
        for i, o in outs.items():
            x = start(api, o, aid=i)["feedback_ids"]
            assert x["evaluation_id"] == next(g["evaluation_id"] for g in guard if g["article_id"] == i)
            assert x["ticket_id"] is None if i == "1" else s.tickets.has(x["ticket_id"])
        # a genuine-looking resolution reaches Level 2 with the next batch run, once
        t = s.tickets.tickets(article_id="3")[0]
        s.submit_response({**answer(t, updated_generation_metadata=NO_EVENT), "provenance": None})
        for d in ("o2", "o3"):
            run(d)
            l2 = rows(tmp_path / d / "level2_input.jsonl")
            assert sorted(r["article_id"] for r in l2) == ["1", "3"]

