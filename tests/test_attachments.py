"""Attachment versions, supersede bookkeeping and the signing package view."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from app.models import SalesContract, SalesContractAttachment
from app.services.attachments import pick_signing_package
from tests.helpers import headers, seed_quote, sha256_of


def test_pick_signing_package_excludes_superseded_and_internal():
    superseded = datetime(2026, 12, 1, tzinfo=timezone.utc)
    rows: list[Any] = [
        SimpleNamespace(id="v1", type="contract_pdf", version=1, visibility="signing_package", superseded_at=superseded),
        SimpleNamespace(id="v2", type="contract_pdf", version=2, visibility="signing_package", superseded_at=None),
        SimpleNamespace(id="internal", type="approval_record", version=1, visibility="internal", superseded_at=None),
    ]
    picked = pick_signing_package(rows)
    assert [row.id for row in picked] == ["v2"]


def create_contract(api, actor_headers=None):
    ids = seed_quote(api)
    response = api.client.post(
        "/api/sales/quotes/" + str(ids["quote_id"]) + "/contract",
        json={},
        headers=actor_headers or headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_attachment(api, contract_id, payload, actor_headers=None):
    return api.client.post(
        "/api/sales/contracts/" + str(contract_id) + "/attachments",
        json=payload,
        headers=actor_headers or headers(),
    )


def list_attachments(api, contract_id, view):
    return api.client.get(
        "/api/sales/contracts/" + str(contract_id) + "/attachments",
        params={"view": view},
        headers=headers(),
    )


def test_new_version_supersedes_previous_and_leaves_signing_package(api):
    contract = create_contract(api)
    first = add_attachment(
        api,
        contract["id"],
        {"type": "contract_pdf", "visibility": "signing_package", "file_key": "contracts/v1.pdf", "sha256": sha256_of("v1")},
    )
    second = add_attachment(
        api,
        contract["id"],
        {"type": "contract_pdf", "visibility": "signing_package", "file_key": "contracts/v2.pdf", "sha256": sha256_of("v2")},
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["version"] == 1
    assert second.json()["version"] == 2

    signing = list_attachments(api, contract["id"], "signing_package")
    assert signing.status_code == 200
    items = signing.json()["items"]
    assert [item["version"] for item in items] == [2]
    assert items[0]["file_key"] == "contracts/v2.pdf"

    archive = list_attachments(api, contract["id"], "all")
    assert [item["version"] for item in archive.json()["items"]] == [1, 2]
    assert archive.json()["items"][0]["superseded_at"] is not None
    assert archive.json()["items"][1]["superseded_at"] is None


def test_internal_attachment_only_appears_in_internal_view(api):
    contract = create_contract(api)
    added = add_attachment(
        api,
        contract["id"],
        {"type": "approval_record", "visibility": "internal", "file_key": "approvals/a.pdf", "sha256": sha256_of("a")},
    )
    assert added.status_code == 201, added.text
    assert list_attachments(api, contract["id"], "internal").json()["items"]
    assert list_attachments(api, contract["id"], "signing_package").json()["items"] == []
    assert len(list_attachments(api, contract["id"], "all").json()["items"]) == 1


def test_database_refuses_duplicate_contract_type_version(api):
    contract = create_contract(api)
    add_attachment(
        api,
        contract["id"],
        {"type": "contract_pdf", "visibility": "internal", "file_key": "contracts/v1.pdf", "sha256": sha256_of("v1")},
    )
    add_attachment(
        api,
        contract["id"],
        {"type": "contract_pdf", "visibility": "internal", "file_key": "contracts/v2.pdf", "sha256": sha256_of("v2")},
    )
    with api.factory() as session:
        row = session.get(SalesContract, uuid.UUID(contract["id"]))
        session.add(
            SalesContractAttachment(
                org_id=row.org_id,
                site_id=row.site_id,
                contract_id=row.id,
                type="contract_pdf",
                visibility="internal",
                file_key="contracts/duplicate.pdf",
                sha256=sha256_of("duplicate"),
                version=2,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


def test_same_sha256_is_allowed_on_two_contracts(api):
    first = create_contract(api)
    second = create_contract(api)
    digest = sha256_of("identical-template")
    one = add_attachment(
        api, first["id"],
        {"type": "contract_pdf", "visibility": "signing_package", "file_key": "contracts/a.pdf", "sha256": digest},
    )
    two = add_attachment(
        api, second["id"],
        {"type": "contract_pdf", "visibility": "signing_package", "file_key": "contracts/b.pdf", "sha256": digest},
    )
    assert one.status_code == 201, one.text
    assert two.status_code == 201, two.text


@pytest.mark.parametrize("field,value", [("type", "invoice"), ("visibility", "public")])
def test_invalid_attachment_enum_returns_422(api, field, value):
    contract = create_contract(api)
    payload = {"type": "contract_pdf", "visibility": "internal", "file_key": "contracts/x.pdf", "sha256": sha256_of("x")}
    payload[field] = value
    response = add_attachment(api, contract["id"], payload)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "invalid_attachment"


def test_attachment_of_missing_contract_returns_404(api):
    response = add_attachment(
        api,
        "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        {"type": "other", "visibility": "internal", "file_key": "x", "sha256": sha256_of("x")},
    )
    assert response.status_code == 404
