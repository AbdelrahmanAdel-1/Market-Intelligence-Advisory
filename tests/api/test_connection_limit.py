"""The API never holds more than MAX_CONNECTIONS database connections at once (PostgreSQL allows 100 in all).

Before the limit, a dozen page loads at the same time opened over 100 connections and some requests failed with
"database not reachable" (found by the Part 5 design audit).
"""
from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from egx_mi.api import risk_ranking as rr


class _FakeConn:
    def __init__(self, counter: dict) -> None:
        self.counter = counter
        self.read_only = False

    def execute(self, *_args, **_kwargs):
        return None

    def close(self) -> None:
        with self.counter["lock"]:
            self.counter["open"] -= 1


def test_dalil_threads_stay_under_their_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    counter = {"open": 0, "peak": 0, "lock": threading.Lock()}

    def fake_connect(*_args, **_kwargs):
        with counter["lock"]:
            counter["open"] += 1
            counter["peak"] = max(counter["peak"], counter["open"])
        return _FakeConn(counter)

    monkeypatch.setattr(rr.psycopg, "connect", fake_connect)
    monkeypatch.setattr(rr, "_slots", threading.BoundedSemaphore(4))

    def request(_: int) -> None:
        with rr.read_only_connection("dsn") as conn:
            assert conn.read_only is True
            time.sleep(0.02)

    with ThreadPoolExecutor(max_workers=20) as pool:
        list(pool.map(request, range(60)))

    assert counter["peak"] <= 4
    assert counter["open"] == 0


def test_a_failed_connect_gives_its_slot_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_connect(*_args, **_kwargs):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(rr.psycopg, "connect", failing_connect)
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(rr, "_slots", slots)
    for _ in range(3):
        # "busy" would mean the slot leaked
        with pytest.raises(psycopg.OperationalError, match="down"), rr.read_only_connection("dsn"):
            pass
    assert slots.acquire(blocking=False)


def test_page_requests_stay_under_the_limit_without_holding_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    """60 requests at once through the real dependency: never more than the limit open, and all finish."""
    counter = {"open": 0, "peak": 0, "lock": threading.Lock()}

    def fake_connect(*_args, **_kwargs):
        with counter["lock"]:
            counter["open"] += 1
            counter["peak"] = max(counter["peak"], counter["open"])
        return _FakeConn(counter)

    monkeypatch.setattr(rr.psycopg, "connect", fake_connect)
    monkeypatch.setattr(rr, "MAX_CONNECTIONS", 4)
    monkeypatch.setattr(rr, "_loop_slots", {})

    class _Req:
        class app:
            class state:
                dsn = "dsn"

    async def one() -> None:
        gen = rr.connection(_Req())  # type: ignore[arg-type]
        conn = await gen.__anext__()
        assert conn.read_only is True
        await asyncio.sleep(0.01)
        with pytest.raises(StopAsyncIteration):
            await gen.__anext__()

    async def main() -> None:
        await asyncio.wait_for(asyncio.gather(*(one() for _ in range(60))), 10)

    asyncio.run(main())
    assert counter["peak"] <= 4
    assert counter["open"] == 0


def test_the_limits_leave_room_under_postgres_default() -> None:
    assert rr.MAX_CONNECTIONS + rr.DALIL_CONNECTIONS <= 50
