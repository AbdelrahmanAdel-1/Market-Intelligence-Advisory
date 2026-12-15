"""FastAPI app factory for the dashboard's backend.

    uvicorn --factory egx_mi.api.main:create_app --port 8000

The database comes from PG_DSN (.env). Every request uses a read-only transaction. There is no
CORS: only the dashboard's Next.js server calls this API, never the browser.
"""
from __future__ import annotations

import os

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from egx_mi.api import ranking_results


def create_app(dsn: str | None = None, include_lockbox: bool | None = None) -> FastAPI:
    if dsn is None:
        from egx_mi.config import pg_dsn

        dsn = pg_dsn()
    if include_lockbox is None:
        include_lockbox = os.environ.get("EGX_API_INCLUDE_LOCKBOX") == "1"

    app = FastAPI(title="EGX Market Intelligence API", version="1")
    app.state.dsn = dsn
    app.state.include_lockbox = include_lockbox
    app.include_router(ranking_results.router)

    @app.exception_handler(psycopg.OperationalError)  # includes statement timeouts (QueryCanceled)
    async def database_unavailable(request: Request, exc: psycopg.OperationalError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "The database is not reachable."})

    @app.exception_handler(psycopg.errors.UndefinedTable)
    async def results_tables_missing(request: Request, exc: psycopg.errors.UndefinedTable) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "The results tables are missing: apply the "
                                                                "database migrations (V24)."})

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        with psycopg.connect(app.state.dsn, connect_timeout=ranking_results.CONNECT_TIMEOUT_SECONDS) as conn:
            conn.execute("SELECT 1")
        return {"status": "ok", "database": "ok"}

    return app
