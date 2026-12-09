"""Offline self-test for the four acceptance behaviours.

Runs with an in-memory SQLite database: no DATABASE_URL, no PostgreSQL and no
network access are needed. It exercises the real FastAPI app through TestClient,
prints one PASS/FAIL line per check and exits 0 only when every check passes.

Usage:
    python scripts/selftest.py
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ephemeral test key for this process only; never printed and never stored.
os.environ.setdefault("CONTRACT_ENC_KEY", Fernet.generate_key().decode("utf-8"))

from fastapi.testclient import TestClient  # noqa: E402

from app.db import build_engine, build_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.snapshot import FROZEN_FIELDS  # noqa: E402
from tests.helpers import headers, make_snapshot, seed_quote  # noqa: E402

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

RESULTS: list[bool] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(bool(ok))
    suffix = (" :: " + detail) if detail else ""
    print(("PASS" if ok else "FAIL") + "  " + label + suffix)


def main() -> int:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    app = create_app(engine=engine, session_factory=factory)
    api = SimpleNamespace(factory=factory, engine=engine, client=None)

    print("selftest: in-memory SQLite, no external database required")
    with TestClient(app) as client:
        api.client = client

        # 1. generation copies the ten frozen fields from calc_snapshot
        snapshot = make_snapshot()
        ids = seed_quote(api, valid_until=None, snapshot=snapshot)
        created = client.post(
            "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
        )
        ok = created.status_code == 201
        detail = "status=" + str(created.status_code)
        if ok:
            body = created.json()
            mismatched = [key for key in FROZEN_FIELDS if body.get(key) != snapshot.get(key)]
            ok = not mismatched
            detail = "10/10 fields copied" if ok else "mismatched=" + ",".join(mismatched)
        check("AC1 generation copies all ten calc_snapshot fields", ok, detail)
        contract_id = created.json().get("id") if created.status_code == 201 else None

        # 2. a frozen money field cannot be patched
        patched = client.patch(
            "/api/sales/contracts/" + str(contract_id),
            json={"contract_total_cents": 1},
            headers=headers(),
        )
        patch_body = patched.json() if patched.headers.get("content-type", "").startswith("application/json") else {}
        fields = [item.get("field") for item in patch_body.get("details", [])]
        check(
            "AC2 PATCH contract_total_cents returns 422 immutable_field",
            patched.status_code == 422
            and patch_body.get("code") == "immutable_field"
            and fields == ["contract_total_cents"],
            "status=" + str(patched.status_code) + " code=" + str(patch_body.get("code")),
        )

        # 3. the same quote cannot produce a second active contract
        duplicate = client.post(
            "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
        )
        duplicate_body = duplicate.json()
        check(
            "AC3 duplicate generation returns 409 contract_already_exists",
            duplicate.status_code == 409 and duplicate_body.get("code") == "contract_already_exists",
            "status=" + str(duplicate.status_code) + " code=" + str(duplicate_body.get("code")),
        )

        # 4. an expired quote is refused
        expired_snapshot = make_snapshot()
        expired_ids = seed_quote(
            api,
            valid_until=datetime.now(timezone.utc) - timedelta(hours=1),
            snapshot=expired_snapshot,
        )
        expired = client.post(
            "/api/sales/quotes/" + str(expired_ids["quote_id"]) + "/contract",
            json={},
            headers=headers(),
        )
        expired_body = expired.json()
        check(
            "AC4 expired quote returns 422 quote_expired",
            expired.status_code == 422 and expired_body.get("code") == "quote_expired",
            "status=" + str(expired.status_code) + " code=" + str(expired_body.get("code")),
        )

    Base.metadata.drop_all(engine)
    engine.dispose()
    passed = sum(1 for item in RESULTS if item)
    total = len(RESULTS)
    print("selftest: " + str(passed) + "/" + str(total) + " checks passed")
    if passed == total and total > 0:
        print("SELFTEST PASS (" + str(passed) + "/" + str(total) + ")")
        return 0
    print("SELFTEST FAIL (" + str(passed) + "/" + str(total) + ")")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())