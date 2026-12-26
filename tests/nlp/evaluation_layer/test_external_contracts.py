"""The two official external outputs (schemas/external/v1.0): shape, content, no internal ids, automatic export.
Synthetic records only; every response is a mock."""
import copy
import csv
import json
from datetime import date
from pathlib import Path

import pytest
from el_helpers import (
    ALIAS_CSV,
    CID,
    NO_EVENT,
    TE,
    jais_envelope,
    make_article,
    make_company,
    make_event,
    make_laya,
)
from test_evaluation_layer import RAMADAN, _sessions
from test_unified_feedback import BAD, EMPTY, GOOD, answer, start, svc, ticket_of  # noqa: F401  (svc is a fixture)

from egx_mi.nlp.evaluation_layer import external_schemas as xs
from egx_mi.nlp.evaluation_layer import level2_export as l2
from egx_mi.nlp.evaluation_layer import unified_feedback as uf
from egx_mi.nlp.evaluation_layer import unified_schemas as us
from egx_mi.nlp.evaluation_layer.config import (
    ConfigError,
    poc_company_ids,
    poc_company_reference,
)
from egx_mi.nlp.evaluation_layer.feedback import allowed_schema
from egx_mi.nlp.evaluation_layer.feedback_export import (
    CONFIG_FILE,
    FEEDBACK_FILE,
    correction_config,
    feedback_packet,
    validate_packets,
    write_feedback,
)
from egx_mi.nlp.evaluation_layer.run import RUN_OUTPUT_FILES, evaluate_files
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

DOCS = Path(__file__).parents[3] / "docs" / "nlp" / "evaluation_layer"
PACKET = ["article_id", "article_text", "article_context", "prediction_to_correct", "error_categories", "feedback",
          "responsible_component"]
ITEM = ["error_category", "guardrail", "error_code", "event_index", "company_id", "company_name", "affected_fields", "problem",
        "evidence", "required_action"]
APPROVED = ("article_id article_text source published_at effective_trade_date company_id company_name ticker event_id "
            "event_type event_status time_horizon impact_scope event_sentiment event_intensity event_confidence evidence "
            "article_sentiment article_sentiment_probabilities disagreement_flag disagreement_type "
            "evaluation_decision").split()
INTERNAL = {"feedback_id", "feedback_buckets", "feedback_bucket", "bucket", "ticket_id", "evaluation_id", "lineage_id", "finding_id", "evaluation_unit_ids", "revision",
            "original_generation_metadata", "attempt_history", "attempt_count", "timestamp", "model_name", "model_version",
            "prompt_version", "processing_status", "original_prediction", "current_prediction", "reasons",
            "required_actions", "poc_company_universe", "allowed_output_schema", "constraints", "schema_version"}
# two events of two companies: the same problems on several units, which the ticket merges
TWO = {"events": [make_event(event_status="maybe", affected_companies=[make_company(), make_company(company_id=TE)]),
                  make_event(event_status="maybe", event_type="project")], "confidence": 0.9}


def packet_of(svc, out):  # noqa: F811
    return feedback_packet(svc.tickets.get(out["feedback_ids"]["ticket_id"]), poc_company_reference(svc.cfg))


def all_keys(o):
    if isinstance(o, dict):
        return set(o) | {k for v in o.values() for k in all_keys(v)}
    return {k for v in o for k in all_keys(v)} if isinstance(o, list) else set()


class TestContracts:
    def test_documents_equal_the_code_and_are_valid_json_schema(self):
        js = pytest.importorskip("jsonschema")
        files = {p.name.removesuffix(".schema.json"): p for p in (DOCS / "schemas/external/v1.0").glob("*.json")}
        assert set(files) == set(xs.EXTERNAL_SCHEMAS)
        for n, p in files.items():
            doc = json.loads(p.read_text(encoding="utf-8"))
            assert doc == json.loads(json.dumps(xs.document(n)))
            js.Draft202012Validator.check_schema(doc)

    def test_exact_fields(self):
        assert (len(PACKET), len(ITEM)) == (7, 10)
        assert list(xs.NLP_LEVEL1_FEEDBACK["required"]) == list(xs.NLP_LEVEL1_FEEDBACK["properties"]) == PACKET
        assert list(xs.FEEDBACK_ITEM["required"]) == list(xs.FEEDBACK_ITEM["properties"]) == ITEM
        assert list(xs.NLP_LEVEL2_APPROVED["required"]) == APPROVED == list(l2.FIELDS) and len(APPROVED) == 22
        assert len(l2.CSV_FIELDS) == 24 and xs.COMPONENTS == uf.COMPONENTS
        assert not set(xs.EXTERNAL_SCHEMAS) & set(us.SCHEMAS) and len(us.SCHEMAS) == 5      # internal schemas stay

    def test_company_reference_is_the_configured_universe(self, cfg):
        ref = poc_company_reference(cfg)
        assert list(ref) == poc_company_ids(cfg) and len(ref) == 15 and all(r["company_name"] for r in ref.values())
        cfg["guardrails"]["G2_target_grounding"]["poc_company_universe"][0]["ticker"] = "XXXX"
        with pytest.raises(ConfigError):
            poc_company_reference(cfg)

    @pytest.mark.parametrize("name", ["nlp_level1_feedback", "nlp_level2_approved_output"])
    def test_examples_are_valid(self, cfg, name):
        js = pytest.importorskip("jsonschema")
        rows = json.loads((DOCS / f"api/examples/external_{name}.json").read_text(encoding="utf-8"))
        for r in rows:
            js.validate(r, xs.EXTERNAL_SCHEMAS[name])
        assert rows and (validate_packets(rows, poc_company_reference(cfg)) if "level1" in name else l2.validate_rows(rows)) == []


class TestFeedbackPacket:
    def test_external_categories_are_the_internal_buckets_and_the_ticket_keeps_its_names(self, svc):  # noqa: F811
        out = start(svc, BAD)
        t, p = ticket_of(svc, out), packet_of(svc, out)
        assert p["error_categories"] == t["feedback_buckets"] == ["STRUCTURAL"] and t["error_categories"] == ["E1"]
        assert [f["error_category"] for f in p["feedback"]] == [f["feedback_bucket"] for f in t["findings"]]

    def test_every_unit_finding_is_listed_with_its_own_company_event_and_instruction(self, svc):  # noqa: F811
        out = start(svc, TWO)
        t, p = ticket_of(svc, out), packet_of(svc, out)
        merged = [(f["error_code"], u) for f in t["findings"] for u in f["evaluation_unit_ids"]]
        got = [(f["error_code"], f"{p['article_id']}|e{f['event_index']}|{f['company_id']}") for f in p["feedback"]]
        assert sorted(got) == sorted(merged) and len(got) > len(t["findings"]) and len(set(got)) == len(got)
        names = poc_company_reference(svc.cfg)
        for f in p["feedback"]:
            assert f["company_name"] == names[f["company_id"]]["company_name"]
            named = f"event {f['event_index']}, company {f['company_id']}" in f["required_action"]
            assert named or f["error_code"] == "company_mention_not_verifiable"       # an owner's task, not a correction
        assert p["prediction_to_correct"] == TWO
        owner = {i: c for c, v in p["responsible_component"].items() for i in v}      # TE has no alias in the test data
        assert {f["error_code"] for i, f in enumerate(p["feedback"]) if owner[i] != "jais"} == {"company_mention_not_verifiable"}

    def test_no_internal_field_or_id_and_no_repeated_text(self, svc):  # noqa: F811
        p = packet_of(svc, start(svc, TWO))
        assert not all_keys({**p, "prediction_to_correct": None}) & INTERNAL
        for f in p["feedback"]:
            assert f["problem"] not in f["evidence"] and f["problem"] not in f["required_action"]

    def test_internal_unit_ids_in_messages_are_rewritten(self, svc):  # noqa: F811
        entry = svc.tickets.get(start(svc, BAD)["feedback_ids"]["ticket_id"])
        f = entry["context"]["unit_findings"][0]
        f["reason"] = f"one passage is given two sentiments for one company: 17407|e2|{CID}|a0"
        f["evidence"] = [f["reason"], f"see 17407|e1|{CID}"]
        item = feedback_packet(entry, poc_company_reference(svc.cfg))["feedback"][0]
        assert item["problem"].endswith(f": event 2, company {CID}") and item["evidence"] == [f"see event 1, company {CID}"]

    def test_long_quotes_are_complete(self, svc):  # noqa: F811
        entry = svc.tickets.get(start(svc, BAD)["feedback_ids"]["ticket_id"])
        quote = entry["ticket"]["current_prediction"]["events"][0]["evidence_text"]
        entry["context"]["unit_findings"][0]["evidence"] = ["cited evidence: " + quote[:20]]
        assert feedback_packet(entry, poc_company_reference(svc.cfg))["feedback"][0]["evidence"] == ["cited evidence: " + quote]

    def test_article_level_finding_has_no_company(self, svc):  # noqa: F811
        [f] = packet_of(svc, start(svc, EMPTY))["feedback"]
        assert (f["event_index"], f["company_id"], f["company_name"]) == (None, None, None)
        assert f["error_code"] == "generation_status_unverified"

    def test_a_company_outside_the_reference_gets_no_invented_name(self, svc):  # noqa: F811
        entry = svc.tickets.get(start(svc, BAD)["feedback_ids"]["ticket_id"])
        entry["context"]["unit_findings"][0]["company_id"] = "EGXCO_EGS00000C000"
        assert feedback_packet(entry, poc_company_reference(svc.cfg))["feedback"][0]["company_name"] is None

    def test_data_findings_never_go_to_jais_and_mixed_routing_is_unambiguous(self, svc):  # noqa: F811
        svc.ctx["trading_calendar"] = TradingCalendar(_sessions(date(2022, 3, 1), date(2022, 5, 31)), session_hours=RAMADAN)
        late = make_article(published_at="2022-04-04T14:01:00+02:00", effective_trade_date="2022-04-04")
        p = packet_of(svc, start(svc, GOOD, article=late))
        assert p["responsible_component"] == "data_temporal_alignment"
        assert [f["error_code"] for f in p["feedback"]] == ["effective_date_after_close"]
        p = packet_of(svc, start(svc, BAD, aid="2", article={**late, "article_id": "2"}))
        rc = p["responsible_component"]
        assert set(rc) == {"jais", "data_temporal_alignment"}
        assert {p["feedback"][i]["error_category"] for i in rc["data_temporal_alignment"]} == {"DATA_TEMPORAL"}
        assert sorted(i for v in rc.values() for i in v) == list(range(len(p["feedback"])))

    @pytest.mark.parametrize("change,part", [
        ({"ticket_id": "tk-1"}, "unknown field"), ({"responsible_component": "nobody"}, "allowed forms"),
        ({"responsible_component": {"jais": [0], "laya": [0]}}, "exactly one"), ({"error_categories": ["ENTITY"]}, "differ"),
        ({"feedback": []}, "fewer")])
    def test_validation_finds_bad_packets(self, svc, change, part):  # noqa: F811
        names, p = poc_company_reference(svc.cfg), packet_of(svc, start(svc, BAD))
        assert validate_packets([p], names) == []
        assert part in " ".join(validate_packets([{**p, **change}], names))
        assert "more than one packet" in " ".join(validate_packets([p, p], names))
        for k, v, why in (("company_name", "Other", "official name"), ("problem", "see fd-0123456789abcdef", "internal id")):
            bad = copy.deepcopy(p)
            bad["feedback"][0][k] = v
            assert why in " ".join(validate_packets([bad], names))
        assert "duplicate finding" in " ".join(validate_packets([{**p, "feedback": p["feedback"] * 2}], names))

    def test_the_packet_follows_an_accepted_partial_correction(self, svc):  # noqa: F811
        out = start(svc, {"events": [make_event(event_status="maybe"), make_event(event_status="x", event_type="project")],
                          "confidence": 0.9})
        fixed = {"events": [make_event(), make_event(event_status="x", event_type="project")], "confidence": 0.9}
        svc.submit_response(answer(ticket_of(svc, out), "PARTIALLY_RESOLVED", infer=True, updated_prediction=fixed))
        t, p = ticket_of(svc, out), packet_of(svc, out)
        assert t["attempt_count"] == 1 and t["max_attempts"] == 2                 # policy unchanged, not in the packet
        assert p["prediction_to_correct"] == t["current_prediction"]
        assert sum(len(f["evaluation_unit_ids"]) for f in t["findings"]) == len(p["feedback"])

    def test_shared_configuration(self, cfg):
        c = correction_config(cfg)
        assert [x["company_id"] for x in c["poc_company_universe"]] == poc_company_ids(cfg)
        assert c["allowed_prediction_schema"] == allowed_schema(cfg) and c["correction_constraints"] == uf.COMMON_CONSTRAINTS
        assert c["max_correction_attempts"] == 2
        assert "Do not change the prediction." in c["component_constraints"]["data_temporal_alignment"]
        assert "Do not change the prediction." not in c["component_constraints"]["jais"]

    def test_files_are_never_replaced(self, svc, tmp_path):  # noqa: F811
        p = packet_of(svc, start(svc, BAD))
        assert write_feedback([p], tmp_path, svc.cfg) == [FEEDBACK_FILE, CONFIG_FILE]
        assert json.loads((tmp_path / FEEDBACK_FILE).read_text(encoding="utf-8")) == [p]
        with pytest.raises(FileExistsError):
            write_feedback([p], tmp_path, svc.cfg)
        with pytest.raises(ValueError):
            write_feedback([{**p, "x": 1}], tmp_path / "bad", svc.cfg)
        assert not (tmp_path / "bad").exists()


class TestPipeline:
    def files(self, tmp_path, outs, **laya):
        data = {"a": [make_article(article_id=i) for i in outs], "l": [make_laya(article_id=i, **laya) for i in outs],
                "e": [jais_envelope(o, article_id=i, **(NO_EVENT if i == "9" else {})) for i, o in outs.items()]}
        for n, rows in data.items():
            (tmp_path / f"{n}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows), encoding="utf-8")
        return lambda d, **kw: evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / d, laya_path=tmp_path /
                                              "l.jsonl", aliases_path=[ALIAS_CSV], **kw)

    def test_every_run_writes_both_outputs_and_they_are_disjoint(self, tmp_path):
        run = self.files(tmp_path, {"10": GOOD, "2": BAD, "3": EMPTY, "9": EMPTY, "1": GOOD})
        res = run("o", feedback_repository_path=tmp_path / "fb.jsonl")
        o, ext = tmp_path / "o", res["manifest"]["external_outputs"]
        rows = [json.loads(x) for x in (o / l2.JSONL_FILE).read_text(encoding="utf-8").splitlines()]
        packets = json.loads((o / FEEDBACK_FILE).read_text(encoding="utf-8"))
        assert [r["article_id"] for r in rows] == ["1", "10"] and list(rows[0]) == APPROVED     # 9: no event, no row
        assert {p["article_id"] for p in packets} == {"2", "3"} and list(packets[0]) == PACKET
        assert l2.validate_rows(rows) == [] and l2.csv_problems(rows, o / l2.CSV_FILE) == []
        assert ext["nlp_level2_approved_output"]["records"] == 2 and ext["nlp_level1_feedback"]["articles"] == 2
        assert {l2.JSONL_FILE, l2.CSV_FILE, FEEDBACK_FILE, CONFIG_FILE} <= set(RUN_OUTPUT_FILES) & set(res["manifest"]["files"])
        again = run("o2", feedback_repository_path=tmp_path / "fb.jsonl")            # resumed: same packets, no attempt
        assert (tmp_path / "o2" / FEEDBACK_FILE).read_bytes() == (o / FEEDBACK_FILE).read_bytes()
        assert again["feedback"]["tickets"] == {"PENDING": 2}

    def test_without_the_feedback_layer_the_reason_is_stated(self, tmp_path):
        ext = self.files(tmp_path, {"1": GOOD, "2": BAD})("o")["manifest"]["external_outputs"]
        assert ext["nlp_level2_approved_output"]["status"] == "written"
        assert ext["nlp_level1_feedback"]["status"] == "not_written" and not (tmp_path / "o" / FEEDBACK_FILE).exists()

    def test_a_row_that_breaks_the_contract_blocks_the_file_not_the_run(self, tmp_path):
        run = self.files(tmp_path, {"1": GOOD})
        art = make_article(article_id="1", source="")
        (tmp_path / "a.jsonl").write_text(json.dumps(art, ensure_ascii=False), encoding="utf-8")
        res = run("o")
        assert res["manifest"]["external_outputs"]["nlp_level2_approved_output"]["status"] == "not_written"
        assert not (tmp_path / "o" / l2.JSONL_FILE).exists() and res["manifest"]["level2_records"] == 1

    def test_csv_check_finds_a_changed_value(self, tmp_path):
        self.files(tmp_path, {"1": GOOD})("o")
        p = tmp_path / "o" / l2.CSV_FILE
        rows = [json.loads(x) for x in (tmp_path / "o" / l2.JSONL_FILE).read_text(encoding="utf-8").splitlines()]
        with p.open(encoding="utf-8-sig", newline="") as fh:
            assert len(next(csv.reader(fh))) == 24
        p.write_bytes(p.read_bytes().replace(b"ABUK", b"COMI"))
        assert l2.csv_problems(rows, p) == ["row 1: ticker"]

    def test_the_api_delivers_the_same_packets(self, svc):  # noqa: F811
        testclient = pytest.importorskip("fastapi.testclient")
        from egx_mi.nlp.evaluation_layer.api import create_app
        c, p = testclient.TestClient(create_app(svc)), packet_of(svc, start(svc, TWO))
        assert c.get("/v1/feedback/immediate/packets").json() == {"total": 1, "offset": 0, "packets": [p]}
        assert c.get("/v1/feedback/immediate/packets", params={"article_id": "0"}).json()["total"] == 0
        assert c.get("/v1/feedback/immediate/correction-config").json() == correction_config(svc.cfg)
