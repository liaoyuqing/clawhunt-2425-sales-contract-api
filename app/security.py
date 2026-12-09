"""Caller identity and data scope.

The platform gateway is expected to authenticate the caller and forward the
actor attributes as headers. This ticket does not own login, so the header
contract below is the integration point (documented in README.md).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Header
from sqlalchemy import ColumnElement, and_

from app.enums import ActorRole
from app.errors import ApiError
from app.models import SalesContract


@dataclass(frozen=True)
class Actor:
    actor_id: str
    org_id: uuid.UUID
    role: str
    site_id: uuid.UUID | None


def _parse_uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ApiError(400, "invalid_actor_header", field + " must be a UUID") from exc


def current_actor(
    x_actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    x_actor_role: str | None = Header(default=None, alias="X-Actor-Role"),
    x_actor_org: str | None = Header(default=None, alias="X-Actor-Org"),
    x_actor_site: str | None = Header(default=None, alias="X-Actor-Site"),
) -> Actor:
    if not x_actor_id or not x_actor_role or not x_actor_org:
        raise ApiError(401, "unauthenticated", "actor headers are required")
    if x_actor_role not in {r.value for r in ActorRole}:
        raise ApiError(403, "forbidden_role", "unknown actor role")
    site_id = _parse_uuid(x_actor_site, "X-Actor-Site") if x_actor_site else None
    return Actor(
        actor_id=x_actor_id,
        org_id=_parse_uuid(x_actor_org, "X-Actor-Org"),
        role=x_actor_role,
        site_id=site_id,
    )


def scope_clause(actor: Actor) -> ColumnElement[bool]:
    """Row filter for list/detail: org is always applied, then the role tier."""
    clauses: list[ColumnElement[bool]] = [
        SalesContract.org_id == actor.org_id,
        SalesContract.deleted_at.is_(None),
    ]
    if actor.role in (ActorRole.ADMIN.value, ActorRole.SUPERVISOR.value):
        return and_(*clauses)
    if actor.role == ActorRole.SITE_OWNER.value:
        if actor.site_id is None:
            raise ApiError(403, "site_scope_required", "X-Actor-Site is required for this role")
        clauses.append(SalesContract.site_id == actor.site_id)
        return and_(*clauses)
    clauses.append(SalesContract.created_by == actor.actor_id)
    return and_(*clauses)


def can_void(actor: Actor, contract: SalesContract) -> bool:
    if actor.role == ActorRole.SUPERVISOR.value:
        return True
    if actor.role == ActorRole.SITE_OWNER.value:
        return actor.site_id is not None and actor.site_id == contract.site_id
    return False
