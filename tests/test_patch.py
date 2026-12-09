"""PATCH rules: only signer fields and template choice on a draft (AC2)."""

from __future__ import annotations

import uuid

import pytest

from app.models import SalesContract
from app.snapshot import FROZEN_FIELDS
from tests.helpers import ACTOR_SALES, headers, make_snapshot, seed_quote

FROZEN_VALUES = {
    "contract_total_cents": 1,
    "final_monthly_cents": 1,
    "first_year_amount_cents": 1,
    "deposit_cents": 1,
    "free_days": 0,
    "unit_ids": ["99999999-9999-4999-8999-999999999999"],
    "start_date": "2030-01-01",
    "end_date": "2030-12-31",
    "term_months": 3,
    "payment_cycle": "monthly",
}


def create_contract(api, actor_headers=None):
    ids = seed_quote(api)
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract",
        json={},
        headers=actor_headers or headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def patch(api, contract_id, body, actor_headers=None):
    return api.client.patch(
        "/api/sales/contracts/" + str(contract_id),
        json=body,
        headers=actor_headers or headers(),
    )


def test_patch_contract_total_cents_returns_422(api):
    contract = create_contract(api)
    response = patch(api, contract["id"], {"contract_total_cents": 1})
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "immutable_field"
    assert len(body["details"]) == 1
    assert body["details"][0]["field"] == "contract_total_cents"


def test_patch_money_and_lease_together_reports_two_details(api):
    contract = create_contract(api)
    response = patch(api, contract["id"], {"final_monthly_cents": 1, "unit_ids": []})
    assert response.status_code == 422
    fields = sorted(item["field"] for item in response.json()["details"])
    assert fields == ["final_monthly_cents", "unit_ids"]


@pytest.mark.parametrize("field", FROZEN_FIELDS)
def test_every_frozen_field_is_refused(api, field):
    contract = create_contract(api)
    response = patch(api, contract["id"], {field: FROZEN_VALUES[field]})
    assert response.status_code == 422, field
    assert response.json()["details"][0]["field"] == field


def test_patch_signer_and_template_is_applied(api):
    contract = create_contract(api)
    response = patch(
        api,
        contract["id"],
        {
            "signer_name": "新签署人（虚构）",
            "signer_title": "总经理",
            "signer_mobile": "13900005678",
            "template_id": "tpl-standard-v4",
            "template_version": 4,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["signer_name"] == "新签署人（虚构）"
    assert data["signer_mobile_masked"] == "139****5678"
    assert data["template_id"] == "tpl-standard-v4"
    assert data["template_version"] == 4
    assert data["contract_total_cents"] == contract["contract_total_cents"]


def test_patch_non_draft_returns_409(api):
    contract = create_contract(api)
    with api.factory() as session:
        row = session.get(SalesContract, uuid.UUID(contract["id"]))
        row.status = "signing"
        session.commit()
    response = patch(api, contract["id"], {"signer_name": "另一签署人（虚构）"})
    assert response.status_code == 409
    assert response.json()["code"] == "contract_not_draft"


def test_patch_unknown_field_returns_422(api):
    contract = create_contract(api)
    response = patch(api, contract["id"], {"status": "signed"})
    assert response.status_code == 422
    assert response.json()["code"] == "unknown_field"


def test_patch_quote_revision_is_not_editable(api):
    contract = create_contract(api)
    response = patch(api, contract["id"], {"quote_revision": 9})
    assert response.status_code == 422


def test_patch_empty_body_returns_422(api):
    contract = create_contract(api)
    response = patch(api, contract["id"], {})
    assert response.status_code == 422
    assert response.json()["code"] == "empty_patch"


def test_patch_requires_draft_even_for_frozen_fields(api):
    contract = create_contract(api)
    with api.factory() as session:
        row = session.get(SalesContract, uuid.UUID(contract["id"]))
        row.status = "signed"
        session.commit()
    response = patch(api, contract["id"], {"contract_total_cents": 7})
    assert response.status_code == 422
    assert response.json()["code"] == "immutable_field"


def test_patch_missing_contract_returns_404(api):
    response = patch(api, "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", {"signer_name": "x"})
    assert response.status_code == 404
