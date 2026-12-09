"""Verification helper for the shared PostgreSQL test instance.

It reports whether the tables created by this delivery are still present and,
with --clean, removes the alembic bookkeeping table left by a downgrade run.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import create_engine, text

OURS = ("sales_contracts", "sales_contract_attachments", "site_month_counters", "funnel_outbox", "alembic_version")


def main() -> None:
    engine = create_engine(os.environ["PG16_URL"])
    if "--clean" in sys.argv:
        with engine.begin() as connection:
            connection.execute(text("drop table if exists alembic_version"))
    with engine.connect() as connection:
        rows = connection.execute(
            text("select tablename from pg_tables where schemaname = 'public'"),
        ).scalars().all()
    present = sorted(name for name in rows if name in OURS)
    print("tables owned by this delivery still present", len(present))
    print(", ".join(present) if present else "none")
    engine.dispose()


if __name__ == "__main__":
    main()