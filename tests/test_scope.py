"""Data scope: owner / team / whole-site tiers, org wall and 404 parity."""

from __future__ import annotations

import uuid

from tests.helpers import (
    ACTOR_ADMIN,
    ACTOR_SALES,
    ACTOR_SALES_2,
    ACTOR_SITE_OWNER,
    ACTOR_SITE_OWNER_2,
    ORG2_ID,
    SITE2_ID,
    SITE_ID,
    headers,
    seed_quote,
)


def generate(api, actor_headers, site_id=SITE_ID, site_code="SITE01", org_id=None, site_name=None):
    kwargs = {"site_id": site_id, "site_code": site_code}
    if org_id is not None:
        kwargs["org_id"] = org_id
    if site_name is not None:
        kwargs["site_name"] = site_name
    ids = seed_quote(api, **kwargs)
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract",
        json={},
        headers=actor_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def list_ids(api, actor_headers):
    response = api.client.get("/api/sales/contracts", headers=actor_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == len(body["items"])
    return {item["id"] for item in body["items"]}


def test_scope_tiers(api):
    sales_one = headers("sales", ACTOR_SALES)
    own = generate(api, sales_one)
    other_sales = generate(api, headers("sales", ACTOR_SALES_2))
    other_site = generate(api, sales_one, site_id=SITE2_ID, site_code="SITE02", site_name="示例会所 B（虚构）")

    assert list_ids(api, sales_one) == {own["id"], other_site["id"]}
    assert list_ids(api, headers("sales", ACTOR_SALES_2)) == {other_sales["id"]}
    assert list_ids(api, headers("site_owner", ACTOR_SITE_OWNER)) == {own["id"], other_sales["id"]}
    assert list_ids(api, headers("site_owner", ACTOR_SITE_OWNER_2, site_id=SITE2_ID)) == {other_site["id"]}
    assert list_ids(api, headers("admin", ACTOR_ADMIN)) == {own["id"], other_sales["id"], other_site["id"]}


def test_other_org_sees_nothing_and_detail_is_indistinguishable_from_missing(api):
    foreign_org = uuid.UUID("66666666-6666-4666-8666-666666666666")
    foreign_actor = headers("admin", "actor-admin-foreign", org_id=foreign_org)
    contract = generate(api, headers("admin", ACTOR_ADMIN))

    assert list_ids(api, foreign_actor) == set()

    detail = api.client.get("/api/sales/contracts/" + contract["id"], headers=foreign_actor)
    random_id = api.client.get(
        "/api/sales/contracts/aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", headers=foreign_actor
    )
    assert detail.status_code == 404
    assert random_id.status_code == 404
    assert detail.json() == random_id.json()


def test_org2_contract_is_invisible_to_org1(api):
    org2_headers = headers("admin", "actor-admin-org2", org_id=ORG2_ID, site_id=None)
    org2_contract = generate(api, org2_headers, site_id=uuid.UUID("77777777-7777-4777-8777-777777777777"), site_code="SITE09", org_id=ORG2_ID)
    org1_contract = generate(api, headers("admin", ACTOR_ADMIN))

    assert list_ids(api, headers("admin", ACTOR_ADMIN)) == {org1_contract["id"]}
    detail = api.client.get("/api/sales/contracts/" + org2_contract["id"], headers=headers("admin", ACTOR_ADMIN))
    assert detail.status_code == 404


def test_invalid_status_filter_returns_422(api):
    response = api.client.get("/api/sales/contracts", params={"status": "archived"}, headers=headers())
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_status"
