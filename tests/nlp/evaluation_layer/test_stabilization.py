"""v1.1 stabilization: corrections reach Level 2, restart and replay safety, storage retrieval, API = batch.
Every correction here is a mock response written by the test; no model is called."""
import json
import threading

import pytest
from el_helpers import (
    ALIAS_CSV,
    ALIASES,
    JAIS,
    NOW,
    jais_envelope,
    make_article,
    make_event,
    make_laya,
)

from egx_mi.nlp.evaluation_layer.feedback_repository import (
    FeedbackStorageError,
    InMemoryFeedbackRepository,
    JsonlFeedbackRepository,
)
from egx_mi.nlp.evaluation_layer.loop2 import analyze_patterns
from egx_mi.nlp.evaluation_layer.run import evaluate_files
from egx_mi.nlp.evaluation_layer.service import FeedbackService

GOOD = {"events": [make_event()], "confidence": 0.9}
BAD = {"events": [make_event(event_status="maybe")], "confidence": 0.9}
BAD2 = {"events": [make_event(event_status="maybe", time_horizon="soon")], "confidence": 0.9}


def rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def write(p, items):
    p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items), encoding="utf-8")


class Batch:
    """Batch runs over one persistent storage; every run is a fresh process as far as the state is concerned."""

    def __init__(self, tmp):
        self.t, self.n, self.repo, self.queue, self.resp = tmp, 0, tmp / "fb.jsonl", tmp / "q.jsonl", tmp / "r.jsonl"

    def run(self, output=BAD, articles=None, extractions=None):
        self.n += 1
        out = self.t / f"o{self.n}"
        write(self.t / "a.jsonl", articles or [make_article(article_id="1")])
        write(self.t / "e.jsonl", extractions or [jais_envelope(output, article_id="1")])
        write(self.t / "l.jsonl", [make_laya(article_id="1")])
        res = evaluate_files(self.t / "a.jsonl", self.t / "e.jsonl", out, laya_path=self.t / "l.jsonl",
                             aliases_path=[ALIAS_CSV], feedback_repository_path=self.repo,
                             correction_queue_path=self.queue, correction_responses_path=self.resp)
        return res, rows(out / "level2_input.jsonl")

    def respond(self, output, status="ok", index=-1):
        rid = rows(self.queue)[index]["request_id"]
        write(self.resp, rows(self.resp) + [{"request_id": rid, "status": status, "output": output, "model_name": JAIS}])


@pytest.fixture
def batch(tmp_path):
    return Batch(tmp_path)


class TestCorrectedOutputReachesLevel2:
    def test_accepted_correction_is_delivered_once_with_provenance(self, batch):
        res, l2 = batch.run()
        assert l2 == [] and res["feedback"]["stop_reasons"] == {"pending_external": 1}      # pending is never released
        original_reports = json.dumps(res["reports"][0].to_dict()["decision"])
        batch.respond(GOOD)
        res, l2 = batch.run()
        assert len(l2) == 1 and l2[0]["decision"] == "PASS" and l2[0]["packet_id"].endswith("|a1")
        assert l2[0]["event"]["event_status"] == GOOD["events"][0]["event_status"]
        c = l2[0]["correction"]
        assert c["request_id"] == rows(batch.queue)[0]["request_id"] and c["attempt"] == 1
        assert c["original_evaluation_id"] == res["reports"][0].evaluation_id != c["evaluation_id"]
        assert res["reports"][0].decision == "REVIEW" and original_reports == '"REVIEW"'    # history not rewritten
        h = FeedbackService(repository_path=batch.repo).history("1")[0]
        assert h["original_prediction"] == BAD and h["attempts"][-1]["corrected_output"] == GOOD

    def test_replaying_the_response_adds_nothing(self, batch):
        batch.run()
        batch.respond(GOOD)
        _, first = batch.run()
        n = len(rows(batch.repo))
        _, again = batch.run()
        assert len(rows(batch.repo)) == n and len(rows(batch.queue)) == 1 and len(again) == 1
        assert again[0]["correction"]["request_id"] == first[0]["correction"]["request_id"]

    def test_passed_unit_keeps_its_original_prediction(self, batch):
        two = {"events": [make_event(), make_event(event_type="earnings", event_status="maybe")], "confidence": 0.9}
        fixed = {"events": [make_event(), make_event(event_type="earnings")], "confidence": 0.9}
        _, l2 = batch.run(two)
        assert l2 == []                       # v1.2: the passed unit is held while its article is unresolved
        batch.respond(fixed)
        _, l2 = batch.run(two)
        assert sorted((r["packet_id"][-3:], "correction" in r) for r in l2) == [("|a0", False), ("|a1", True)]
        assert "released_after_article_resolution" in next(r for r in l2 if "correction" not in r)
        assert len({r["packet_id"].rsplit("|a", 1)[0] for r in l2}) == 2

    def test_partial_correction_continues_from_the_accepted_attempt(self, batch):
        batch.run(BAD2)
        batch.respond(BAD)                                     # repairs one of two errors
        _, l2 = batch.run(BAD2)
        q = rows(batch.queue)
        assert l2 == [] and len(q) == 2 and q[1]["original_output"] == BAD and q[1]["attempt_number"] == 2
        batch.respond(GOOD)
        _, l2 = batch.run(BAD2)
        assert len(l2) == 1 and l2[0]["correction"]["attempt"] == 2

    def test_old_response_never_corrects_a_new_prediction(self, batch):
        batch.run()
        batch.respond(GOOD)
        new = {"events": [make_event(event_status="perhaps", event_type="earnings")], "confidence": 0.8}
        res, l2 = batch.run(new)
        assert l2 == [] and res["feedback"]["stop_reasons"] == {"pending_external": 1}
        assert len({q["request_id"] for q in rows(batch.queue)}) == 2


class TestPersistenceAndRecovery:
    def test_pending_rerun_neither_queues_nor_records_twice(self, batch):
        batch.run()
        n = len(rows(batch.repo))
        batch.run()
        assert len(rows(batch.queue)) == 1 and len(rows(batch.repo)) == n

    @pytest.mark.parametrize("status,used", [("failed", 1), ("timeout", 1), ("nonsense", 1), ("pending_external", 1)])
    def test_response_status_accounting(self, batch, status, used):
        batch.run()
        batch.respond(None, status=status)
        _, l2 = batch.run()
        assert l2 == [] and FeedbackService(repository_path=batch.repo).attempts_used("1", JAIS) == used

    def test_interrupted_and_malformed_lines_are_reported_not_fatal(self, batch):
        batch.run()
        n = len(rows(batch.repo))
        with batch.repo.open("a", encoding="utf-8") as fh:
            fh.write('not json\n{"record_id": "x", "kind": "eval')          # no newline: interrupted write
        batch.resp.write_text('{"request_id": \n', encoding="utf-8")
        r = JsonlFeedbackRepository(batch.repo)
        assert len(r.records()) == n and [e["line"] for e in r.load_errors] == [n + 1]
        r.append("evaluation", {"reports": []}, article_id="9")
        again = JsonlFeedbackRepository(batch.repo)
        assert len(again.records()) == n + 1 and len(again.load_errors) == 2
        res, _ = batch.run()
        assert res["feedback"]["stop_reasons"] == {"pending_external": 1}
        assert len(res["feedback"]["storage"]["malformed_response_lines"]) == 1

    def test_concurrent_threads_lose_no_record(self, tmp_path):
        r = JsonlFeedbackRepository(tmp_path / "fb.jsonl")
        ts = [threading.Thread(target=lambda: [r.append("evaluation", {"i": i}) for i in range(25)]) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(r.records()) == len(JsonlFeedbackRepository(tmp_path / "fb.jsonl").records()) == 200

    def test_storage_failure_is_explicit_and_keeps_level2(self, batch, monkeypatch):
        def boom(self, rec):
            raise FeedbackStorageError("disk full")
        monkeypatch.setattr(JsonlFeedbackRepository, "_persist", boom)
        res, l2 = batch.run(GOOD)
        assert res["feedback"]["status"] == "storage_failed" and len(l2) == 1
        with pytest.raises(FeedbackStorageError):
            JsonlFeedbackRepository(batch.repo).append("evaluation", {})

    def test_no_evaluated_article_is_missing_from_the_repository(self, batch):
        a = make_article(article_id="1")
        res, _ = batch.run(GOOD, articles=[a, dict(a), make_article(article_id="2")])
        stored = [r for x in rows(batch.repo) if x["kind"] == "evaluation" for r in x["payload"]["reports"]]
        assert len(stored) == len(res["reports"]) and {str(r["article_id"]) for r in stored} == {"1", "2"}


class TestRetrieval:
    @pytest.fixture
    def svc(self, tmp_path):
        s = FeedbackService(repository_path=tmp_path / "fb.jsonl", context={"now": NOW, "company_aliases": ALIASES})
        for v, out in (("m-old", BAD), ("m-new", GOOD)):
            for i in "123":
                s.loop1(make_article(article_id=i), jais_envelope(out, article_id=i, model_version=v),
                        make_laya(article_id=i))
        return s

    def test_filters_history_and_statistics_after_restart(self, svc):
        s = FeedbackService(repository_path=svc.repository.path)
        assert len(s.search()) == 6 and len(s.search(article_id="1")) == 2
        bad = s.search(decision="REVIEW")
        assert {r["model_version"] for r in bad} == {"m-old"} and len(s.search(model_version="m-new")) == 3
        r = bad[0]
        for name, value in (("error_code", r["error_codes"][0]), ("error_category", "E1"), ("guardrail", "G1"),
                            ("company_id", r["company_id"]), ("event_id", "1|e0"), ("route", r["primary_route"]),
                            ("correction_status", r["correction_status"])):
            assert s.search(**{name: value}), name
        assert not s.search(date_to="1999-01-01") and len(s.search(date_from="1999-01-01")) == 6
        with pytest.raises(ValueError):
            s.search(colour="red")
        st = s.statistics()
        assert st["articles"] == 3 and st["errors"][0]["distinct_articles"] == 3
        assert sorted(v["not_pass_rate"] for v in st["by_model_and_prompt"].values()) == [0, 1]
        assert len(s.history("1")) == 2

    def test_loop2_reads_history_and_keeps_versions_apart(self, svc, monkeypatch):
        s = FeedbackService(repository_path=svc.repository.path)
        monkeypatch.setattr(FeedbackService, "evaluate", lambda *a, **k: pytest.fail("re-evaluated"))
        pats = s.loop2_analyze()["patterns"]
        assert [(p["model_version"], p["distinct_articles"], p["applicable_denominator"]) for p in pats] == \
            [("m-old", 3, 3)]
        n = len(s.repository.records("pattern_candidate"))
        s.loop2_analyze()
        assert n == len(s.repository.records("pattern_candidate")) == 1                # stored once

    def test_late_response_stays_with_its_own_version(self, tmp_path):
        s = FeedbackService(repository_path=tmp_path / "fb", queue_path=tmp_path / "q", responses_path=tmp_path / "r",
                            context={"now": NOW, "company_aliases": ALIASES})
        def go(v, out):
            return s.loop1(make_article(article_id="1"), jais_envelope(out, article_id="1", model_version=v),
                           make_laya(article_id="1"))
        go("m-old", BAD)
        go("m-new", GOOD)
        write(tmp_path / "r", [{"request_id": rows(tmp_path / "q")[0]["request_id"], "status": "ok", "output": GOOD,
                                "model_name": JAIS}])
        assert go("m-old", BAD)["stop_reason"] == "passed"
        assert {r["model_version"]: r["correction_status"] for r in s.search()} == \
            {"m-old": "corrected", "m-new": "not_needed"}

    def test_synthetic_records_are_excluded(self):
        r = InMemoryFeedbackRepository(allow_synthetic=True)
        r.append("evaluation", {"reports": [{"packet_id": "1|e0|c|a0", "decision": "REVIEW", "errors": []}]},
                 lineage_id="L", article_id="1", synthetic=True)
        s = FeedbackService()
        s.repository = r
        assert s.search() == [] and len(s.search(include_synthetic=True)) == 1
        assert analyze_patterns(r.records(), s.cfg)["lineages"] == 0


class TestApi:
    @pytest.fixture
    def http(self, tmp_path):
        testclient = pytest.importorskip("fastapi.testclient")
        from egx_mi.nlp.evaluation_layer.api import create_app
        s = FeedbackService(repository_path=tmp_path / "fb.jsonl", queue_path=tmp_path / "q.jsonl",
                            responses_path=tmp_path / "r.jsonl", aliases_path=ALIAS_CSV)
        return testclient.TestClient(create_app(s), raise_server_exceptions=False), s

    @staticmethod
    def body(out, aid="1"):
        return {"article": make_article(article_id=aid), "extraction": jais_envelope(out, article_id=aid),
                "laya": make_laya(article_id=aid)}

    def test_correction_lifecycle_and_retrieval_over_http(self, http, tmp_path):
        c, _ = http
        r = c.post("/v1/feedback/loop1", json=self.body(BAD)).json()
        assert r["pending_external"] and r["level2_records"] == []
        rid = rows(tmp_path / "q.jsonl")[0]["request_id"]
        write(tmp_path / "r.jsonl", [{"request_id": rid, "status": "ok", "output": GOOD, "model_name": JAIS}])
        r = c.post("/v1/feedback/loop1", json=self.body(BAD)).json()
        assert not r["pending_external"] and r["level2_records"][0]["correction"]["request_id"] == rid
        assert c.post("/v1/feedback/loop1", json=self.body(BAD)).json()["resumed"]
        assert c.get(f"/v1/feedback/loop1/{rid}").json()["status"] == "evaluated"
        assert c.get("/v1/feedback/units", params={"correction_status": "corrected"}).json()["total"] == 1
        assert c.get("/v1/feedback/articles/1/history").json()["evaluations"][0]["attempts"][-1]["accepted"]
        page = c.get("/v1/feedback/records", params={"limit": 2, "offset": 1}).json()
        assert page["count"] == 2 < page["total"]
        assert c.get(f"/v1/feedback/records/{page['records'][0]['record_id']}").status_code == 200

    def test_error_statuses(self, http, monkeypatch):
        c, s = http
        assert c.get("/v1/feedback/records/none").status_code == 404
        assert c.get("/v1/feedback/articles/none/history").status_code == 404
        assert c.get("/v1/feedback/units", params={"decision": "MAYBE"}).status_code == 422
        assert c.get("/v1/feedback/units", params={"date_from": "yesterday"}).status_code == 400
        monkeypatch.setattr(s.repository, "append", lambda *a, **k: (_ for _ in ()).throw(FeedbackStorageError("x")))
        assert c.post("/v1/feedback/loop1", json=self.body(BAD)).status_code == 503

    @pytest.mark.parametrize("out", [GOOD, BAD, {"events": [], "confidence": 0.9}])
    def test_batch_and_api_agree_and_share_storage(self, http, batch, out):
        c, s = http
        res, _ = batch.run(out)
        api = c.post("/v1/evaluation/evaluate", json=self.body(out)).json()["reports"]
        assert [(r.decision, [e.code for e in r.errors]) for r in res["reports"]] == \
            [(r["decision"], [e["code"] for e in r["errors"]]) for r in api]
        assert len(s.repository.records()) == len(rows(batch.repo)) > 0               # same file, already-open service
