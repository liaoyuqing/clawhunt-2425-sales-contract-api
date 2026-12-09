"""Contract number allocation: HT-{site_code}-{yyyymm}-{0001}.

The counter is keyed by (site_id, yyyymm) so it resets every month, and it is
incremented inside the same transaction as the contract insert. The row lock
(SELECT ... FOR UPDATE on PostgreSQL) serialises concurrent generation, and a
rolled back insert also rolls back the number, so failed attempts leave no gap.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import is_postgres
from app.models import OrgSite, SiteMonthCounter


def month_key(now: datetime, tz_offset_minutes: int) -> str:
    local = now + timedelta(minutes=tz_offset_minutes)
    return f"{local.year:04d}{local.month:02d}"


def _ensure_counter(session: Session, site: OrgSite, yyyymm: str) -> None:
    values = {
        "site_id": site.id,
        "yyyymm": yyyymm,
        "org_id": site.org_id,
        "last_seq": 0,
    }
    dialect = session.get_bind().dialect.name
    statement: Any
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        statement = pg_insert(SiteMonthCounter).values(**values).on_conflict_do_nothing(
            index_elements=["site_id", "yyyymm"]
        )
        session.execute(statement)
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        statement = sqlite_insert(SiteMonthCounter).values(**values).on_conflict_do_nothing()
        session.execute(statement)
    else:
        existing = session.get(SiteMonthCounter, (site.id, yyyymm))
        if existing is None:
            session.add(SiteMonthCounter(**values))
            session.flush()


def next_contract_no(session: Session, site: OrgSite, now: datetime) -> str:
    yyyymm = month_key(now, site.tz_offset_minutes)
    _ensure_counter(session, site, yyyymm)

    statement = select(SiteMonthCounter).where(
        SiteMonthCounter.site_id == site.id,
        SiteMonthCounter.yyyymm == yyyymm,
    )
    if is_postgres(session):
        statement = statement.with_for_update()
    counter = session.execute(statement).scalar_one()
    counter.last_seq += 1
    session.flush()
    return f"HT-{site.code}-{yyyymm}-{counter.last_seq:04d}"


def counter_value(session: Session, site_id: uuid.UUID, yyyymm: str) -> int | None:
    counter = session.get(SiteMonthCounter, (site_id, yyyymm))
    return None if counter is None else counter.last_seq
