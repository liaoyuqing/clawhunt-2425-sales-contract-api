"""Fixtures: an isolated SQLite app per test, plus an opt-in PostgreSQL 16 app."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app import clock
from app.db import build_engine, build_session_factory
from app.main import create_app
from app.models import Base


@dataclass
class Api:
    client: TestClient
    factory: sessionmaker
    engine: Engine
    app: FastAPI | None = None


@pytest.fixture(autouse=True)
def _isolated_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONTRACT_ENC_KEY", Fernet.generate_key().decode("utf-8"))
    clock.reset_clock()
    yield
    clock.reset_clock()


@pytest.fixture
def api():
    engine = build_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    app = create_app(engine=engine, session_factory=factory)
    with TestClient(app) as client:
        yield Api(client=client, factory=factory, engine=engine, app=app)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(scope="session")
def pg_url() -> str:
    url = os.getenv("PG16_URL")
    if not url:
        pytest.skip("PG16_URL is not set, PostgreSQL integration tests skipped")
    return url


@pytest.fixture
def pg_api(pg_url: str):
    engine = build_engine(pg_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    app = create_app(engine=engine, session_factory=factory)
    with TestClient(app) as client:
        yield Api(client=client, factory=factory, engine=engine, app=app)
    Base.metadata.drop_all(engine)
    engine.dispose()
