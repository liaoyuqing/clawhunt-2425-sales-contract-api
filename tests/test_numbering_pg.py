"""PostgreSQL-only checks: concurrent numbering and rollback safety."""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.services import funnel
from tests.helpers import BASE_NOW, headers, seed_quote

pytestmark = pytest.mark.pg


def test_concurrent_generation_allocates_unique_contiguous_numbers(pg_api):
    clock.set_clock(lambda: BASE_NOW)
    quote_ids = [seed_quote(pg_api)["quote_id"] for _ in range(12)]
    barrier = threading.Barrier(len(quote_ids))
    results: list[tuple[int, dict]] = []
    guard = threading.Lock()

    def worker(quote_id) -> None:
        barrier.wait(timeout=30)
        with TestClient(pg_api.app) as client:
            response = client.post(
                "/api/sales/quotes/" + str(quote_id) + "/contract", json={}, headers=headers()
            )
        with guard:
            results.append((response.status_code, response.json()))

    threads = [threading.Thread(target=worker, args=(qid,)) for qid in quote_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert len(results) == len(quote_ids)
    assert [status for status, _ in results] == [201] * len(quote_ids), results
    numbers = sorted(int(body["contract_no"].rsplit("-", 1)[1]) for _, body in results)
    assert numbers == list(range(1, len(quote_ids) + 1))
    assert {body["contract_no"].rsplit("-", 1)[0] for _, body in results} == {"HT-SITE01-202612"}


def test_failed_transaction_does_not_consume_a_number(pg_api, monkeypatch):
    clock.set_clock(lambda: BASE_NOW)
    ids = seed_quote(pg_api)

    def explode(*args, **kwargs):
        raise RuntimeError("forced failure after number allocation")

    with monkeypatch.context() as patch:
        patch.setattr(funnel, "enqueue_contract_created", explode)
        with pytest.raises(RuntimeError):
            pg_api.client.post(
                "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
            )

    response = pg_api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
    )
    assert response.status_code == 201, response.text
    assert response.json()["contract_no"] == "HT-SITE01-202612-0001"


def test_amounts_match_snapshot_on_postgres(pg_api):
    from app.snapshot import LEASE_FIELDS, MONEY_FIELDS
    from tests.helpers import make_snapshot

    ids = seed_quote(pg_api)
    response = pg_api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
    )
    assert response.status_code == 201, response.text
    snapshot = make_snapshot()
    for key in MONEY_FIELDS + LEASE_FIELDS:
        assert response.json()[key] == snapshot[key], key
