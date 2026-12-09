"""Alembic upgrade/downgrade round trip against PostgreSQL 16."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.db import build_engine
from app.models import Base

pytestmark = pytest.mark.pg

ROOT = Path(__file__).resolve().parents[1]


def test_alembic_upgrade_creates_schema_and_downgrade_removes_it(pg_url, monkeypatch):
    monkeypatch.setenv("PG16_URL", pg_url)
    engine = build_engine(pg_url)
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))

    command.upgrade(config, "head")
    tables = set(inspect(engine).get_table_names())
    assert {
        "sales_contracts",
        "sales_contract_attachments",
        "site_month_counters",
        "funnel_outbox",
        "alembic_version",
    } <= tables

    with engine.connect() as connection:
        indexdef = connection.execute(
            text("select indexdef from pg_indexes where indexname = :name"),
            {"name": "uq_sales_contracts_quote_active"},
        ).scalar()
    assert indexdef is not None
    assert "UNIQUE" in indexdef.upper()
    assert "WHERE" in indexdef.upper()

    columns = {column["name"] for column in inspect(engine).get_columns("sales_contracts")}
    assert {"contract_no", "signer_mobile_enc", "contract_total_cents", "void_reason"} <= columns

    command.downgrade(config, "base")
    remaining = set(inspect(engine).get_table_names())
    assert "sales_contracts" not in remaining
    assert "sales_contract_attachments" not in remaining
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()
