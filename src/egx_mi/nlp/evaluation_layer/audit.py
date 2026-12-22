"""
G8 monitoring: a structured, append-only JSON Lines audit log.

Every prediction, guardrail result, error, attempt count, decision and version is logged.
Article text and anything whose key looks secret (password, token, DSN, ...) is never logged.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("egx_mi.nlp.evaluation_layer")

DEFAULT_REDACT = ("password", "passwd", "secret", "token", "api_key", "apikey", "dsn", "pg_dsn", "authorization")
NEVER_LOG = ("article_text", "body", "clean_body")


def redact(obj: Any, keys=DEFAULT_REDACT) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if any(s in lk for s in keys):
                out[k] = "[REDACTED]"
            elif lk in NEVER_LOG:
                out[k] = f"[omitted {len(v) if isinstance(v, str) else 0} chars]"
            else:
                out[k] = redact(v, keys)
        return out
    if isinstance(obj, list):
        return [redact(v, keys) for v in obj]
    return obj


class AuditLogger:
    def __init__(self, path: Optional[str | Path] = None, run_id: Optional[str] = None,
                 redact_keys=DEFAULT_REDACT):
        self.path = Path(path) if path else None
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.redact_keys = tuple(redact_keys)
        self.events: list[dict] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event: str, **fields) -> dict:
        rec = {"ts": datetime.now(timezone.utc).isoformat(), "run_id": self.run_id, "event": event}
        rec.update(redact(fields, self.redact_keys))
        self.events.append(rec)
        if self.path:
            try:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            except OSError as exc:      # logging must never stop the evaluation
                log.error("audit log write failed: %s", exc)
        return rec
