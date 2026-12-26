"""
Feedback Repository interface (architecture Figure 3: receives PASS, REVIEW and REJECT records through G8; stores
original and corrected predictions, guardrail results, error classifications, evidence references, feedback packets,
attempt histories, final statuses, rejection reasons, versions, verification levels, latency, cost and timestamps).

Two local implementations: InMemoryFeedbackRepository and JsonlFeedbackRepository (append-only JSON Lines). A
PostgreSQL implementation needs a separately approved migration and is not part of this package.

Rules enforced here:
* append-only; every record carries kind, lineage_id, article_id, timestamp and a record_id;
* verification_status is 'unverified' and training_label_eligible is False for every record: a guardrail PASS or an
  accepted Loop 1 correction is never a ground-truth training label (only a separate, human verification process
  may promote a record, outside this repository);
* article text is never stored (only its hash and length); secret-looking keys are redacted (audit.redact);
* synthetic records are refused unless the repository is created for an isolated test (allow_synthetic=True).
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from egx_mi.nlp.evaluation_layer.audit import redact

KINDS = ("evaluation", "error_analysis", "routing", "feedback_packet", "correction_attempt", "re_evaluation",
         "comparison", "lineage_outcome", "pattern_candidate", "level2_release", "article_release",
         # v1.3 (unified_schemas.py). upstream_resolution = a correction_attempt without model inference
         "guardrail_result", "evaluation_feedback", "correction_ticket", "nlp_response", "long_term_feedback",
         "reject_audit", "upstream_resolution")
UNIFIED_KINDS = KINDS[KINDS.index("guardrail_result"):]
UNVERIFIED = "unverified"


class SyntheticRecordRefused(ValueError):
    """A synthetic (test) record was offered to a production repository."""


class FeedbackRepository(Protocol):
    def append(self, kind: str, payload: dict, *, lineage_id: str | None = None, article_id: Any = None,
               synthetic: bool = False) -> dict: ...

    def records(self, kind: str | None = None, lineage_id: str | None = None) -> list[dict]: ...

    def attempts_used(self, lineage_id: str) -> int: ...


class FeedbackStorageError(OSError):
    """The persistent store could not be written: the record is NOT stored (never reported as stored)."""


def read_jsonl(path: str | Path | None) -> tuple[list[dict], list[dict]]:
    """Tolerant JSON Lines reader: (objects, malformed lines). A half-written line never hides the valid ones and is
    always reported ({line, error}), never silently dropped. A missing file is an empty store."""
    rows, bad = [], []
    if path and Path(path).exists():
        for n, line in enumerate(Path(path).read_bytes().split(b"\n"), 1):
            if line.strip():
                rec, err = _parse(line)
                rows.append(rec) if err is None else bad.append({"line": n, "error": err})
    return rows, bad


def _parse(line: bytes) -> tuple[Any, str | None]:
    try:
        rec = json.loads(line.decode("utf-8-sig"))
    except ValueError as exc:            # JSONDecodeError and UnicodeDecodeError
        return None, f"{type(exc).__name__}: {exc}"
    return (rec, None) if isinstance(rec, dict) else (None, "not a JSON object")


class InMemoryFeedbackRepository:
    """Demonstration mode: records are lost when the process stops."""
    persistent = False

    def __init__(self, allow_synthetic: bool = False):
        self.allow_synthetic = allow_synthetic
        self.load_errors: list[dict] = []
        self._records: list[dict] = []
        self._by_lineage: dict[Any, list[dict]] = {}
        self._ids: set = set()
        self._lock = threading.RLock()

    def _persist(self, rec: dict) -> None:
        pass

    def refresh(self) -> None:
        pass

    def _add(self, rec: dict) -> None:
        if rec["record_id"] not in self._ids:
            self._ids.add(rec["record_id"])
            self._records.append(rec)
            self._by_lineage.setdefault(rec.get("lineage_id"), []).append(rec)

    def append(self, kind: str, payload: dict, *, lineage_id: str | None = None, article_id: Any = None,
               synthetic: bool = False) -> dict:
        if kind not in KINDS:
            raise ValueError(f"unknown feedback record kind {kind!r}")
        if synthetic and not self.allow_synthetic:
            raise SyntheticRecordRefused(f"synthetic {kind} record refused by a production feedback repository")
        rec = {"record_id": uuid.uuid4().hex, "kind": kind, "ts": datetime.now(timezone.utc).isoformat(),
               "lineage_id": lineage_id, "article_id": None if article_id is None else str(article_id),
               "synthetic": bool(synthetic), "verification_status": UNVERIFIED, "training_label_eligible": False,
               "payload": redact(payload)}
        with self._lock:
            self._persist(rec)                    # first the store, then memory: memory never claims more than disk
            self._add(rec)
        return rec

    def records(self, kind: str | None = None, lineage_id: str | None = None) -> list[dict]:
        with self._lock:
            self.refresh()
            src = self._records if lineage_id is None else self._by_lineage.get(lineage_id, [])
            return [r for r in src if kind is None or r["kind"] == kind]

    def attempts_used(self, lineage_id: str) -> int:
        """Completed correction attempts of a lineage, by the model or by an upstream component: one shared counter,
        never reset by a new prediction, another guardrail or a restart; the same answer is counted once however often it
        is replayed."""
        used = [r for k in ("correction_attempt", "upstream_resolution") for r in self.records(k, lineage_id)
                if r["payload"].get("attempt_consumed")]
        return len({r["payload"].get("request_id") or r["record_id"] for r in used})

    def extend(self, recs: Iterable[dict]) -> None:
        for r in recs:
            if r.get("synthetic") and not self.allow_synthetic:
                raise SyntheticRecordRefused("synthetic record refused by a production feedback repository")
            self._add(r)


class JsonlFeedbackRepository(InMemoryFeedbackRepository):
    """Append-only JSON Lines file (persistent local mode). Existing records are loaded, so correction budgets survive
    restarts, and lines appended by another process on the same path (batch run, API) are picked up on every read.
    Malformed lines are listed in ``load_errors``. Threads are safe; one WRITING process at a time is supported."""
    persistent = True

    def __init__(self, path: str | Path, allow_synthetic: bool = False):
        super().__init__(allow_synthetic)
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._offset = self._line = 0
        self.refresh()

    def _size(self) -> int:
        try:
            return os.stat(self.path).st_size
        except FileNotFoundError:
            return 0

    def refresh(self) -> None:
        if self._size() <= self._offset:
            return
        with self.path.open("rb") as fh:
            fh.seek(self._offset)
            data = fh.read()
        done = data.rfind(b"\n") + 1               # an unterminated last line may still be being written
        good = []
        for line in data[:done].split(b"\n")[:-1]:
            self._line += 1
            if not line.strip():
                continue
            rec, err = _parse(line)
            if err is None and not (rec.get("record_id") and rec.get("kind") in KINDS
                                    and isinstance(rec.get("payload"), dict)):
                err = "not a feedback record"
            if err is None:
                good.append(rec)
            else:
                self.load_errors.append({"line": self._line, "error": err})
        self._offset += done
        self.extend(good)

    def _persist(self, rec: dict) -> None:
        line = json.dumps(rec, ensure_ascii=False, default=str).encode("utf-8") + b"\n"
        try:
            self.refresh()
            clean = self._size() == self._offset
            with self.path.open("ab") as fh:         # an interrupted line is closed: it must not swallow this record
                fh.write(line if clean else b"\n" + line)
            if clean:
                self._offset += len(line)            # own line: no need to read it back
                self._line += 1
        except OSError as exc:
            raise FeedbackStorageError(f"feedback repository {self.path} is not writable: {exc}") from exc
