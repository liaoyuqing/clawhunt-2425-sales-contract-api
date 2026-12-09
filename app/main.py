"""FastAPI application factory.

Usage:
    DATABASE_URL=... uvicorn app.main:app --reload

When DATABASE_URL is absent the app falls back to an in-memory SQLite database so
a reviewer can start it with zero infrastructure. PostgreSQL 16 is the target
database; README.md lists the behavioural differences and how they are avoided.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import load_settings
from app.db import build_engine, build_session_factory
from app.errors import ApiError
from app.models import Base, SalesContract
from app.routers.contracts import router as contracts_router
from app.snapshot import FROZEN_FIELDS

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
LOGGER = logging.getLogger("sales_contracts")


def assert_snapshot_columns() -> None:
    """Fail fast if a frozen snapshot key has no matching contract column."""
    columns = {column.name for column in SalesContract.__table__.columns}
    missing = [key for key in FROZEN_FIELDS if key not in columns]
    if missing:
        raise RuntimeError("frozen snapshot keys without a contract column: " + ", ".join(missing))


def create_app(*, engine: Any = None, session_factory: Any = None) -> FastAPI:
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        assert_snapshot_columns()
        if session_factory is None:
            actual_engine = engine or build_engine(settings.database_url)
            app.state.engine = actual_engine
            app.state.session_factory = build_session_factory(actual_engine)
        else:
            app.state.session_factory = session_factory
            app.state.engine = engine
        if settings.database_url.startswith("sqlite"):
            Base.metadata.create_all(bind=app.state.engine)
        yield

    app = FastAPI(
        title="Membership Space Sales Contract API",
        version="1.0.0",
        description=("Ticket 2425: sales_contracts / sales_contract_attachments and contract "
                     "generation from a quotation calc_snapshot."),
        lifespan=lifespan,
    )
    app.include_router(contracts_router)

    @app.exception_handler(ApiError)
    async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code, "details": exc.details},
        )

    @app.get("/healthz", tags=["ops"], summary="Liveness probe")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
