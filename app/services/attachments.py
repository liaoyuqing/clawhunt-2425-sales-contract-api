"""Contract attachments: versioning, supersede and the signing package view."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import now_utc
from app.enums import ATTACHMENT_TYPES, ATTACHMENT_VISIBILITIES, AttachmentVisibility
from app.errors import ApiError
from app.models import SalesContractAttachment
from app.security import Actor
from app.services.contracts import get_contract

VIEW_ALL = "all"
VIEW_INTERNAL = AttachmentVisibility.INTERNAL.value
VIEW_SIGNING = AttachmentVisibility.SIGNING_PACKAGE.value


def pick_signing_package(rows: list[SalesContractAttachment]) -> list[SalesContractAttachment]:
    """Pure selector: what the customer may see in the signing package.

    A superseded version stays readable in the internal archive but must never
    appear in the signing package, otherwise the customer signs the old PDF.
    """
    selected = [
        row for row in rows if row.visibility == VIEW_SIGNING and row.superseded_at is None
    ]
    return sorted(selected, key=lambda row: (row.type, -row.version))


def list_attachments(
    session: Session, actor: Actor, contract_id: uuid.UUID, view: str
) -> list[SalesContractAttachment]:
    get_contract(session, actor, contract_id)
    if view not in (VIEW_ALL, VIEW_INTERNAL, VIEW_SIGNING):
        raise ApiError(422, "invalid_view", "view must be all, internal or signing_package")
    rows = session.execute(
        select(SalesContractAttachment)
        .where(
            SalesContractAttachment.contract_id == contract_id,
            SalesContractAttachment.deleted_at.is_(None),
        )
        .order_by(SalesContractAttachment.type, SalesContractAttachment.version)
    ).scalars().all()
    items = list(rows)
    if view == VIEW_SIGNING:
        return pick_signing_package(items)
    if view == VIEW_INTERNAL:
        return [row for row in items if row.visibility == VIEW_INTERNAL]
    return items


def add_attachment(
    session: Session, actor: Actor, contract_id: uuid.UUID, payload: dict[str, Any]
) -> SalesContractAttachment:
    contract = get_contract(session, actor, contract_id)

    attachment_type = payload.get("type")
    visibility = payload.get("visibility")
    file_key = payload.get("file_key")
    sha256 = payload.get("sha256")

    problems: list[dict[str, Any]] = []
    if attachment_type not in ATTACHMENT_TYPES:
        problems.append({"field": "type", "allowed": list(ATTACHMENT_TYPES)})
    if visibility not in ATTACHMENT_VISIBILITIES:
        problems.append({"field": "visibility", "allowed": list(ATTACHMENT_VISIBILITIES)})
    if not isinstance(file_key, str) or not file_key.strip():
        problems.append({"field": "file_key"})
    if not isinstance(sha256, str) or len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
        problems.append({"field": "sha256"})
    if problems:
        raise ApiError(422, "invalid_attachment", "attachment metadata is invalid", details=problems)
    assert isinstance(file_key, str) and isinstance(sha256, str)

    highest = session.scalar(
        select(func.max(SalesContractAttachment.version)).where(
            SalesContractAttachment.contract_id == contract_id,
            SalesContractAttachment.type == attachment_type,
        )
    ) or 0
    version = int(highest) + 1

    session.execute(
        update(SalesContractAttachment)
        .where(
            SalesContractAttachment.contract_id == contract_id,
            SalesContractAttachment.type == attachment_type,
            SalesContractAttachment.superseded_at.is_(None),
        )
        .values(superseded_at=now_utc())
    )

    row = SalesContractAttachment(
        org_id=contract.org_id,
        site_id=contract.site_id,
        contract_id=contract.id,
        type=attachment_type,
        visibility=visibility,
        file_key=file_key.strip(),
        sha256=sha256,
        version=version,
        created_by=actor.actor_id,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ApiError(409, "attachment_version_conflict", "same contract/type/version already exists") from exc
    return row
