"""Contract generation from a quotation snapshot (AC1, AC3, AC4 and neighbours)."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta

from app import clock
from app.models import SalesContract, SalesQuote
from app.snapshot import LEASE_FIELDS, MONEY_FIELDS
from tests.helpers import ACTOR_SUPERVISOR, BASE_NOW, headers, make_snapshot, seed_quote


def post_contract(api, quote_id, body=None, actor_headers=None):
    return api.client.post(
        "/api/sales/quotes/" + str(quote_id) + "/contract",
        json=body if body is not None else {},
        headers=actor_headers or headers(),
    )


def test_contract_copies_all_ten_snapshot_fields(api):
    ids = seed_quote(api)
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 201, response.text
    data = response.json()
    snapshot = make_snapshot()
    for key in MONEY_FIELDS + LEASE_FIELDS:
        assert data[key] == snapshot[key], key
    assert data["status"] == "draft"
    assert data["quote_revision"] == 3
    assert re.fullmatch(r"HT-SITE01-\d{6}-\d{4}", data["contract_no"]), data["contract_no"]


def test_duplicate_generation_for_same_quote_returns_409(api):
    ids = seed_quote(api)
    first = post_contract(api, ids["quote_id"])
    assert first.status_code == 201, first.text
    second = post_contract(api, ids["quote_id"])
    assert second.status_code == 409, second.text
    body = second.json()
    assert body["code"] == "contract_already_exists"
    assert body["details"][0]["contract_id"] == first.json()["id"]


def test_expired_quote_returns_422(api):
    clock.set_clock(lambda: BASE_NOW)
    ids = seed_quote(api, valid_until=BASE_NOW - timedelta(seconds=1))
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "quote_expired"


def test_expiry_boundary_at_valid_until_still_generates(api):
    clock.set_clock(lambda: BASE_NOW)
    ids = seed_quote(api, valid_until=BASE_NOW)
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 201, response.text


def test_expiry_boundary_one_millisecond_after_returns_422(api):
    clock.set_clock(lambda: BASE_NOW + timedelta(milliseconds=1))
    ids = seed_quote(api, valid_until=BASE_NOW)
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 422
    assert response.json()["code"] == "quote_expired"


def test_expiry_boundary_one_millisecond_before_still_generates(api):
    clock.set_clock(lambda: BASE_NOW - timedelta(milliseconds=1))
    ids = seed_quote(api, valid_until=BASE_NOW)
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 201, response.text


def test_expired_quote_with_existing_contract_reports_422_not_409(api):
    clock.set_clock(lambda: BASE_NOW)
    ids = seed_quote(api, valid_until=BASE_NOW + timedelta(days=1))
    first = post_contract(api, ids["quote_id"])
    assert first.status_code == 201, first.text
    with api.factory() as session:
        quote = session.get(SalesQuote, ids["quote_id"])
        quote.valid_until = BASE_NOW - timedelta(days=1)
        session.commit()
    second = post_contract(api, ids["quote_id"])
    assert second.status_code == 422, second.text
    assert second.json()["code"] == "quote_expired"


def test_quote_status_not_usable_returns_422(api):
    ids = seed_quote(api, quote_status="draft")
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 422
    assert response.json()["code"] == "quote_not_available"


def test_voided_contract_frees_the_quote_for_regeneration(api):
    ids = seed_quote(api)
    first = post_contract(api, ids["quote_id"])
    contract_id = first.json()["id"]
    voided = api.client.post(
        "/api/sales/contracts/" + contract_id + "/void",
        json={"reason": "客户改签主体"},
        headers=headers("supervisor", ACTOR_SUPERVISOR),
    )
    assert voided.status_code == 200, voided.text
    second = post_contract(api, ids["quote_id"])
    assert second.status_code == 201, second.text
    assert second.json()["id"] != contract_id
    assert second.json()["contract_no"].endswith("-0002")


def test_contract_number_resets_per_month(api):
    clock.set_clock(lambda: BASE_NOW)
    first = seed_quote(api)
    one = post_contract(api, first["quote_id"])
    assert one.status_code == 201, one.text
    assert one.json()["contract_no"] == "HT-SITE01-202612-0001"

    clock.set_clock(lambda: BASE_NOW + timedelta(days=31))
    second = seed_quote(api)
    two = post_contract(api, second["quote_id"])
    assert two.status_code == 201, two.text
    assert two.json()["contract_no"] == "HT-SITE01-202701-0001"


def test_contract_number_increments_within_the_month(api):
    clock.set_clock(lambda: BASE_NOW)
    first = seed_quote(api)
    second = seed_quote(api)
    one = post_contract(api, first["quote_id"])
    two = post_contract(api, second["quote_id"])
    assert one.json()["contract_no"] == "HT-SITE01-202612-0001"
    assert two.json()["contract_no"] == "HT-SITE01-202612-0002"


def test_contract_keeps_snapshot_after_quote_revision(api):
    ids = seed_quote(api)
    created = post_contract(api, ids["quote_id"])
    assert created.status_code == 201, created.text
    original = created.json()

    with api.factory() as session:
        quote = session.get(SalesQuote, ids["quote_id"])
        quote.revision = 9
        quote.calc_snapshot = make_snapshot(
            final_monthly_cents=1,
            free_days=0,
            contract_total_cents=1,
            first_year_amount_cents=1,
            deposit_cents=1,
            unit_ids=["99999999-9999-4999-8999-999999999999"],
            term_months=1,
            start_date="2030-01-01",
            end_date="2030-02-01",
        )
        session.commit()

    detail = api.client.get("/api/sales/contracts/" + original["id"], headers=headers())
    assert detail.status_code == 200, detail.text
    data = detail.json()
    for key in MONEY_FIELDS + LEASE_FIELDS:
        assert data[key] == original[key], key
    assert data["quote_revision"] == 3


def test_missing_snapshot_key_fails_loudly(api):
    snapshot = make_snapshot()
    del snapshot["deposit_cents"]
    ids = seed_quote(api, snapshot=snapshot)
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 500, response.text
    assert response.json()["code"] == "snapshot_incomplete"
    with api.factory() as session:
        assert session.query(SalesContract).count() == 0


def test_generation_requires_actor_headers(api):
    ids = seed_quote(api)
    response = api.client.post("/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={})
    assert response.status_code == 401


def test_quote_from_another_org_is_not_found(api):
    ids = seed_quote(api)
    other_org_headers = headers(org_id=uuid.UUID("55555555-5555-4555-8555-555555555555"))
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract",
        json={},
        headers=other_org_headers,
    )
    assert response.status_code == 404
