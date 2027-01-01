"""/v1/assistant: Dalil, the controlled assistant. Only the dashboard's Next.js server may call it.

- Every request must carry X-Dalil-Secret, equal to DALIL_API_SECRET (server-only). Without it: 401. When the
  secret is not configured, every call is refused (503), so the endpoint is never open by accident.
- Next.js checks the session first and sends an opaque user key (a hash, never an email or name).
- Limits (in memory, per API process; reset on restart): question length, requests per user per minute,
  questions per user per day, and a daily budget of Gemini requests for the whole app.
- Logs hold only time, path (button / local / gemini / cache), intent, status, duration and Gemini requests sent.
  No question, no answer, no user.
- With "stream": true the reply is NDJSON: one {"step": ...} line as each real step starts, then {"result": ...}.
"""
from __future__ import annotations

import contextlib
import hmac
import json
import logging
import os
import queue
import threading
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import psycopg
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from egx_mi.assistant import smalltalk
from egx_mi.assistant import templates as T
from egx_mi.assistant.engine import BadRequest, Engine
from egx_mi.assistant.provider import ProviderUnavailable, provider_from_env
from egx_mi.assistant.schema import detect_language
from egx_mi.config import ROOT

log = logging.getLogger("egx_mi.dalil")
if not log.handlers:   # time, intent, status, duration only (see _log)
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
router = APIRouter(prefix="/v1/assistant", tags=["assistant"])

LIMIT_MESSAGES = {
    "length": {"en": "Please keep your question under {n} characters.", "ar": "يرجى ألا يتجاوز سؤالك {n} حرفًا."},
    "minute": {"en": "Too many questions in a minute. Please wait a moment and try again.",
               "ar": "أسئلة كثيرة خلال دقيقة. يرجى الانتظار قليلًا ثم المحاولة مرة أخرى."},
    "day": {"en": "You have reached today's limit of {n} questions. The rest of the dashboard still works.",
            "ar": "وصلت إلى حد اليوم وهو {n} سؤالًا. باقي لوحة المعلومات يعمل بشكل طبيعي."},
    "budget": T.UNAVAILABLE,
}


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


@dataclass
class Limits:
    max_chars: int = 300
    per_minute: int = 6            # typed questions (each may call Gemini)
    per_day: int = 60
    gemini_per_day: int = 400
    actions_per_minute: int = 30   # buttons and suggestions: structured, no Gemini

    @classmethod
    def from_env(cls) -> Limits:
        return cls(_int_env("DALIL_MAX_QUESTION_CHARS", 300), _int_env("DALIL_PER_MINUTE", 6),
                   _int_env("DALIL_PER_DAY", 60), _int_env("DALIL_GEMINI_DAILY_BUDGET", 400),
                   _int_env("DALIL_ACTIONS_PER_MINUTE", 30))


class Meter:
    """In-memory counters. One API process only; documented as a version 1 limitation."""

    def __init__(self, limits: Limits, clock=time.time):
        self.limits, self.clock = limits, clock
        self._minute: dict[tuple[str, bool], deque[float]] = defaultdict(deque)
        self._day: dict[tuple[str, str], int] = defaultdict(int)
        self._gemini: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock()))

    def admit(self, user: str, question: bool) -> str | None:
        """Count one request; return the limit it breaks, if any. Questions and button actions have separate
        per-minute limits; only questions count toward the daily limit."""
        now = self.clock()
        with self._lock:
            q = self._minute[(user, question)]
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) >= (self.limits.per_minute if question else self.limits.actions_per_minute):
                return "minute"
            if question and self._day[(user, self._today())] >= self.limits.per_day:
                return "day"
            q.append(now)
            if question:
                self._day[(user, self._today())] += 1
            return None

    def gemini_allowed(self) -> bool:
        with self._lock:
            return self._gemini[self._today()] < self.limits.gemini_per_day

    def gemini_used(self, n: int = 1) -> None:
        with self._lock:
            self._gemini[self._today()] += n


class AskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")   # opaque key from Next.js
    question: str | None = Field(default=None, max_length=4000)
    action: dict | None = None
    context: dict | None = None
    previous: dict | None = None
    conversation: dict | None = None   # last fixed reply id and unclear streak; nothing about the user
    stream: bool = False


def _secret_ok(given: str | None) -> bool:
    expected = os.environ.get("DALIL_API_SECRET", "")
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="Dalil is not configured.")
    return given is not None and hmac.compare_digest(given.encode(), expected.encode())


def state(request: Request) -> tuple[Engine, Meter]:
    app = request.app
    if getattr(app.state, "dalil", None) is None:
        try:
            provider = provider_from_env()
        except ProviderUnavailable:
            provider = None   # every question then gets the fixed "unavailable" message; buttons still work
        dsn = app.state.dsn

        @contextlib.contextmanager
        def connect() -> Iterator[psycopg.Connection]:
            conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5)
            conn.read_only = True
            conn.execute("SET statement_timeout = '10s'")
            try:
                yield conn
            finally:
                conn.close()

        meter = Meter(Limits.from_env())
        cache = os.environ.get("DALIL_CACHE_FILE") or str(ROOT / ".run" / "dalil-cache.json")   # "off": none
        app.state.dalil = (Engine(provider, connect, cache_file=None if cache == "off" else Path(cache),
                                  gemini_gate=meter.gemini_allowed), meter)
    return app.state.dalil


def _limited(kind: str, lang: str, meter: Meter) -> JSONResponse:
    n = {"length": meter.limits.max_chars, "day": meter.limits.per_day}.get(kind, 0)
    status = "unavailable" if kind == "budget" else "limited"
    answer = T.Answer(status, lang, "none", LIMIT_MESSAGES[kind][lang].format(n=n),
                      mascot="error" if kind == "budget" else "idle")
    code = 400 if kind == "length" else 429
    return JSONResponse(status_code=code, content={"answer": answer.to_dict(), "query": None, "limit": kind})


@router.post("/ask")
def ask(body: AskBody, request: Request, x_dalil_secret: str | None = Header(default=None)) -> JSONResponse:
    if not _secret_ok(x_dalil_secret):
        raise HTTPException(status_code=401, detail="Unauthorized.")
    started = time.perf_counter()
    engine, meter = state(request)
    question = (body.question or "").strip() or None
    if (question is None) == (body.action is None):
        raise HTTPException(status_code=422, detail="Send a question or an action.")
    lang = detect_language(question) if question else str((body.action or {}).get("language", "en"))
    lang = lang if lang in ("en", "ar") else "en"
    if question and len(question) > meter.limits.max_chars:
        return _log(_limited("length", lang, meter), "none", "length", started)
    # Small talk is answered locally with fixed replies and never calls Gemini, so it counts like a button.
    gemini_possible = question is not None and not smalltalk.split(question).whole
    broken = meter.admit(body.user, gemini_possible)
    if broken:
        return _log(_limited(broken, lang, meter), "none", broken, started)
    # The app's daily Gemini budget is checked inside the engine, only when a question needs Gemini: clear
    # questions (local reading) and buttons keep working when it is used up.
    kwargs = {"question": question, "action": body.action, "context": body.context, "previous": body.previous,
              "conversation": body.conversation}
    if body.stream:
        return _stream(engine, meter, kwargs, started)
    try:
        result = engine.ask(**kwargs)
    except BadRequest:
        raise HTTPException(status_code=422, detail="Invalid action or context.") from None
    return _log(JSONResponse(content=_payload(result, meter)), result.answer.intent, result.answer.status, started,
                result.cached, result.path, result.gemini_requests)


def _payload(result, meter: Meter) -> dict:
    if result.gemini_requests:
        meter.gemini_used(result.gemini_requests)
    return {"answer": result.answer.to_dict(), "query": result.query, "cached": result.cached, "path": result.path}


def _stream(engine: Engine, meter: Meter, kwargs: dict, started: float) -> StreamingResponse:
    """NDJSON: a line per real step as it starts, then the result. Steps carry only their name and path."""
    events: queue.Queue = queue.Queue()

    def work() -> None:
        try:
            result = engine.ask(**kwargs, on_step=lambda name, detail: events.put({"step": name, **detail}))
            events.put({"result": _payload(result, meter)})
            _log(None, result.answer.intent, result.answer.status, started, result.cached, result.path,
                 result.gemini_requests)
        except BadRequest:
            events.put({"error": "invalid"})
        except Exception:   # never details
            log.exception("dalil stream failed")
            events.put({"error": "unavailable"})
        events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def lines() -> Iterator[bytes]:
        while (item := events.get()) is not None:
            yield (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"cache-control": "no-store"})


def _log(resp, intent: str, status: str, started: float, cached: bool = False, path: str = "none",
         sent: int = 0):
    log.info("dalil path=%s intent=%s status=%s ms=%d cached=%s gemini_requests=%d", path, intent, status,
             (time.perf_counter() - started) * 1000, cached, sent)
    return resp
