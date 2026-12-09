"""HTTP layer for /api/sales: thin, delegating every rule to the service layer."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db import build_session_factory
from app.models import SalesContract
from app.schemas import (
    AttachmentCreate,
    AttachmentListOut,
    AttachmentOut,
    ContractListOut,
    ContractOut,
    ErrorBody,
    GenerateContractRequest,
    PatchContractRequest,
    VoidContractRequest,
)

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorBody, "description": "not found in the caller scope"},
    403: {"model": ErrorBody, "description": "role is not allowed to perform this action"},
    409: {"model": ErrorBody, "description": "state conflict"},
    422: {"model": ErrorBody, "description": "validation rejected the request"},
    500: {"model": ErrorBody, "description": "snapshot or configuration problem"},
}
from app.security import Actor, current_actor
from app.services import attachments as attachment_service
from app.services import contracts as contract_service

router = APIRouter(prefix="/api/sales", tags=["sales-contracts"])


def get_session(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_factory(request: Request):
    return request.app.state.session_factory


def _detail(contract: SalesContract) -> ContractOut:
    out = ContractOut.model_validate(contract)
    out.signer_mobile_masked = contract_service.mobile_mask(contract)
    return out


@router.post(
    "/quotes/{quote_id}/contract",
    response_model=ContractOut,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a draft contract from an approved, unexpired quote",
    responses=ERROR_RESPONSES,
)
def create_contract(
    quote_id: uuid.UUID,
    payload: GenerateContractRequest | None = Body(default=None),
    session: Session = Depends(get_session),
    factory=Depends(get_factory),
    actor: Actor = Depends(current_actor),
) -> ContractOut:
    body = payload.model_dump(exclude_none=True) if payload is not None else {}
    contract, _funnel = contract_service.generate_contract(session, factory, actor, quote_id, body)
    return _detail(contract)


@router.get(
    "/contracts",
    response_model=ContractListOut,
    summary="List contracts in the caller data scope",
    responses=ERROR_RESPONSES,
)
def list_contracts(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: str | None = Query(default=None, alias="status"),
    session: Session = Depends(get_session),
    actor: Actor = Depends(current_actor),
) -> ContractListOut:
    rows, total = contract_service.list_contracts(
        session, actor, limit=limit, offset=offset, status=status_filter
    )
    return ContractListOut(
        items=rows,  # type: ignore[arg-type]
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/contracts/{contract_id}",
    response_model=ContractOut,
    summary="Contract detail with masked signer mobile",
    responses=ERROR_RESPONSES,
)
def get_contract(
    contract_id: uuid.UUID,
    session: Session = Depends(get_session),
    actor: Actor = Depends(current_actor),
) -> ContractOut:
    return _detail(contract_service.get_contract(session, actor, contract_id))


@router.patch(
    "/contracts/{contract_id}",
    response_model=ContractOut,
    summary="Edit signer fields or the template of a draft contract",
    responses=ERROR_RESPONSES,
)
def patch_contract(
    contract_id: uuid.UUID,
    payload: PatchContractRequest | None = Body(default=None),
    session: Session = Depends(get_session),
    actor: Actor = Depends(current_actor),
) -> ContractOut:
    body = payload.model_dump(exclude_none=True) if payload is not None else {}
    contract = contract_service.patch_contract(session, actor, contract_id, body)
    return _detail(contract)


@router.post(
    "/contracts/{contract_id}/void",
    response_model=ContractOut,
    summary="Void a contract (supervisor or site owner, reason required)",
    responses=ERROR_RESPONSES,
)
def void_contract(
    contract_id: uuid.UUID,
    payload: VoidContractRequest | None = Body(default=None),
    session: Session = Depends(get_session),
    actor: Actor = Depends(current_actor),
) -> ContractOut:
    reason = None if payload is None else payload.reason
    contract = contract_service.void_contract(session, actor, contract_id, reason)
    return _detail(contract)


@router.get(
    "/contracts/{contract_id}/attachments",
    response_model=AttachmentListOut,
    summary="List attachments; view=signing_package hides superseded versions",
    responses=ERROR_RESPONSES,
)
def list_attachments(
    contract_id: uuid.UUID,
    view: str = Query(default="all"),
    session: Session = Depends(get_session),
    actor: Actor = Depends(current_actor),
) -> AttachmentListOut:
    rows = attachment_service.list_attachments(session, actor, contract_id, view)
    return AttachmentListOut(items=[AttachmentOut.model_validate(row) for row in rows], view=view)


@router.post(
    "/contracts/{contract_id}/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register an attachment version and supersede the previous one",
    responses=ERROR_RESPONSES,
)
def create_attachment(
    contract_id: uuid.UUID,
    payload: AttachmentCreate,
    session: Session = Depends(get_session),
    actor: Actor = Depends(current_actor),
) -> AttachmentOut:
    row = attachment_service.add_attachment(session, actor, contract_id, payload.model_dump())
    return AttachmentOut.model_validate(row)