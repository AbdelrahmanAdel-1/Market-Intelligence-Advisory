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
import uuid
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from egx_mi.nlp.evaluation_layer.audit import redact

KINDS = ("evaluation", "error_analysis", "routing", "feedback_packet", "correction_attempt", "re_evaluation",
         "comparison", "lineage_outcome", "pattern_candidate", "level2_release")
UNVERIFIED = "unverified"


class SyntheticRecordRefused(ValueError):
    """A synthetic (test) record was offered to a production repository."""


class FeedbackRepository(Protocol):
    def append(self, kind: str, payload: dict, *, lineage_id: str | None = None, article_id: Any = None,
               synthetic: bool = False) -> dict: ...

    def records(self, kind: str | None = None, lineage_id: str | None = None) -> list[dict]: ...

    def attempts_used(self, lineage_id: str) -> int: ...


class InMemoryFeedbackRepository:
    def __init__(self, allow_synthetic: bool = False):
        self.allow_synthetic = allow_synthetic
        self._records: list[dict] = []

    def _persist(self, rec: dict) -> None:
        pass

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
        self._records.append(rec)
        self._persist(rec)
        return rec

    def records(self, kind: str | None = None, lineage_id: str | None = None) -> list[dict]:
        return [r for r in self._records if (kind is None or r["kind"] == kind)
                and (lineage_id is None or r["lineage_id"] == lineage_id)]

    def attempts_used(self, lineage_id: str) -> int:
        """Loop 1 correction attempts consumed by a lineage (never reset by a new prediction or packet id)."""
        return sum(1 for r in self.records("correction_attempt", lineage_id) if r["payload"].get("attempt_consumed"))

    def extend(self, recs: Iterable[dict]) -> None:
        for r in recs:
            if r.get("synthetic") and not self.allow_synthetic:
                raise SyntheticRecordRefused("synthetic record refused by a production feedback repository")
            self._records.append(r)


class JsonlFeedbackRepository(InMemoryFeedbackRepository):
    """Append-only JSON Lines file; existing records are loaded so that correction budgets survive restarts."""

    def __init__(self, path: str | Path, allow_synthetic: bool = False):
        super().__init__(allow_synthetic)
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.extend(json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip())

    def _persist(self, rec: dict) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
