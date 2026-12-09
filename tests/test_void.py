"""Void rules: role union, reason bounds, terminal states, identical 404 body."""

from __future__ import annotations

import uuid

import pytest

from app.models import SalesContract
from tests.helpers import (
    ACTOR_SALES,
    ACTOR_SITE_OWNER,
    ACTOR_SITE_OWNER_2,
    ACTOR_SUPERVISOR,
    SITE2_ID,
    headers,
    seed_quote,
)


def create_contract(api, actor_headers=None):
    ids = seed_quote(api)
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract",
        json={},
        headers=actor_headers or headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def void(api, contract_id, reason, actor_headers=None):
    return api.client.post(
        "/api/sales/contracts/" + str(contract_id) + "/void",
        json={"reason": reason},
        headers=actor_headers or headers("supervisor", ACTOR_SUPERVISOR),
    )


def test_supervisor_can_void_and_reason_is_stored(api):
    contract = create_contract(api)
    response = void(api, contract["id"], "客户取消签约")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "void"
    assert data["void_reason"] == "客户取消签约"
    assert data["signed_at"] is None


def test_site_owner_can_void_contract_of_own_site(api):
    contract = create_contract(api)
    response = void(api, contract["id"], "会所排期冲突", headers("site_owner", ACTOR_SITE_OWNER))
    assert response.status_code == 200, response.text


def test_sales_cannot_void(api):
    contract = create_contract(api)
    response = void(api, contract["id"], "业务员想作废", headers("sales", ACTOR_SALES))
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden_role"


def test_site_owner_of_another_site_gets_identical_404(api):
    contract = create_contract(api)
    other = void(api, contract["id"], "越权作废", headers("site_owner", ACTOR_SITE_OWNER_2, site_id=SITE2_ID))
    missing = void(api, "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "随便写", headers("site_owner", ACTOR_SITE_OWNER_2, site_id=SITE2_ID))
    assert other.status_code == 404
    assert missing.status_code == 404
    assert other.json() == missing.json()
    assert other.json()["detail"] == "contract not found"


@pytest.mark.parametrize("reason", ["", "  ", "x", "x" * 201])
def test_invalid_void_reason_returns_422(api, reason):
    contract = create_contract(api)
    response = void(api, contract["id"], reason)
    assert response.status_code == 422, reason
    assert response.json()["code"] == "void_reason_invalid"


def test_two_character_reason_is_accepted(api):
    contract = create_contract(api)
    response = void(api, contract["id"], "改签")
    assert response.status_code == 200, response.text


def test_two_hundred_character_reason_is_accepted(api):
    contract = create_contract(api)
    response = void(api, contract["id"], "原" * 200)
    assert response.status_code == 200, response.text
    assert len(response.json()["void_reason"]) == 200


def test_missing_reason_returns_422(api):
    contract = create_contract(api)
    response = api.client.post(
        "/api/sales/contracts/" + str(contract["id"]) + "/void",
        json={},
        headers=headers("supervisor", ACTOR_SUPERVISOR),
    )
    assert response.status_code == 422


def test_signed_contract_cannot_be_voided(api):
    contract = create_contract(api)
    with api.factory() as session:
        row = session.get(SalesContract, uuid.UUID(contract["id"]))
        row.status = "signed"
        session.commit()
    response = void(api, contract["id"], "已签署合同走法务流程")
    assert response.status_code == 409
    assert response.json()["code"] == "contract_not_voidable"
    assert response.json()["details"][0]["status"] == "signed"


def test_voiding_twice_returns_409(api):
    contract = create_contract(api)
    first = void(api, contract["id"], "第一次作废")
    assert first.status_code == 200
    second = void(api, contract["id"], "第二次作废")
    assert second.status_code == 409
    assert second.json()["code"] == "contract_not_voidable"
