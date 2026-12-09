"""Signer mobile never appears in clear text, storage, list or detail."""

from __future__ import annotations

from sqlalchemy import text

from tests.helpers import headers, make_snapshot, seed_quote

MOBILE = "13800012345"
MASK = "138****2345"


def test_mobile_is_encrypted_at_rest_and_masked_in_detail(api):
    ids = seed_quote(api, snapshot=make_snapshot(signer_mobile=MOBILE))
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
    )
    assert response.status_code == 201, response.text
    contract = response.json()
    assert contract["signer_mobile_masked"] == MASK
    assert MOBILE not in response.text

    with api.engine.connect() as connection:
        stored = connection.execute(text("select signer_mobile_enc from sales_contracts")).scalar()
    assert stored is not None
    assert MOBILE not in stored
    assert stored.startswith("v1:gAAAA")


def test_list_never_returns_signer_identity(api):
    ids = seed_quote(api, snapshot=make_snapshot(signer_mobile=MOBILE))
    api.client.post("/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers())
    listing = api.client.get("/api/sales/contracts", headers=headers())
    assert listing.status_code == 200
    assert "signer" not in listing.text
    assert MOBILE not in listing.text
    assert "138" not in listing.text


def test_detail_mask_survives_patch(api):
    ids = seed_quote(api, snapshot=make_snapshot(signer_mobile=MOBILE))
    created = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
    ).json()
    patched = api.client.patch(
        "/api/sales/contracts/" + created["id"],
        json={"signer_mobile": "13900005678"},
        headers=headers(),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["signer_mobile_masked"] == "139****5678"
    assert "13900005678" not in patched.text


def test_short_mobile_is_fully_masked(api):
    ids = seed_quote(api, snapshot=make_snapshot(signer_mobile="12345"))
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract", json={}, headers=headers()
    )
    assert response.status_code == 201, response.text
    assert response.json()["signer_mobile_masked"] == "*****"
