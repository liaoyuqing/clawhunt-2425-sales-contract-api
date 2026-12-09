"""Contract generation, listing, patching and voiding."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import clock
from app.crypto import encrypt_mobile, mask_mobile
from app.db import is_postgres
from app.enums import CONTRACT_STATUSES, USABLE_QUOTE_STATUSES, VOIDABLE_STATUSES, ContractStatus
from app.errors import ApiError
from app.models import OrgSite, SalesContract, SalesLead, SalesQuote
from app.security import Actor, can_void, scope_clause
from app.services import funnel
from app.services.numbering import next_contract_no
from app.snapshot import FROZEN_FIELDS, SnapshotError, USCC_PATTERN, extract_frozen

LOGGER = logging.getLogger(__name__)

#: Body keys accepted by POST /quotes/{qid}/contract.
GENERATE_FIELDS: tuple[str, ...] = (
    "company_name",
    "uscc",
    "signer_name",
    "signer_title",
    "signer_mobile",
    "template_id",
    "template_version",
)

#: Body keys accepted by PATCH /contracts/{cid}. Money and lease keys are absent
#: on purpose: they are refused with 422 before anything else is checked.
PATCH_FIELDS: tuple[str, ...] = (
    "signer_name",
    "signer_title",
    "signer_mobile",
    "template_id",
    "template_version",
)


def _aware(value: datetime) -> datetime:
    """SQLite drops tzinfo; treat stored naive values as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _constraint_name(exc: IntegrityError) -> str:
    return str(getattr(exc, "orig", exc))


def _is_quote_conflict(message: str) -> bool:
    """PostgreSQL reports the index name, SQLite reports table.column pairs."""
    return "uq_sales_contracts_quote_active" in message or "sales_contracts.quote_id" in message


def _is_number_conflict(message: str) -> bool:
    return "uq_sales_contracts_org_no" in message or "sales_contracts.contract_no" in message


def _get_quote(session: Session, quote_id: uuid.UUID, actor: Actor) -> SalesQuote:
    quote = session.execute(
        select(SalesQuote).where(
            SalesQuote.id == quote_id,
            SalesQuote.org_id == actor.org_id,
            SalesQuote.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if quote is None:
        raise ApiError(404, "not_found", "quote not found")
    return quote


def get_contract(session: Session, actor: Actor, contract_id: uuid.UUID) -> SalesContract:
    contract = session.execute(
        select(SalesContract).where(SalesContract.id == contract_id, scope_clause(actor))
    ).scalar_one_or_none()
    if contract is None:
        raise ApiError(404, "not_found", "contract not found")
    return contract


def _active_contract_for_quote(session: Session, quote_id: uuid.UUID) -> SalesContract | None:
    return session.execute(
        select(SalesContract).where(
            SalesContract.quote_id == quote_id,
            SalesContract.status != ContractStatus.VOID.value,
            SalesContract.deleted_at.is_(None),
        )
    ).scalars().first()


def _assert_quote_usable(quote: SalesQuote, now: datetime) -> None:
    """Availability is checked before duplicate detection on purpose.

    An expired quote that already has a contract must answer 422 (the quote is
    unusable) rather than 409 (which would describe the duplicate instead).
    """
    if quote.status not in USABLE_QUOTE_STATUSES:
        raise ApiError(
            422,
            "quote_not_available",
            "quote status does not allow contract generation",
            details=[{"field": "status", "actual": quote.status}],
        )
    if quote.valid_until is not None and _aware(quote.valid_until) < now:
        raise ApiError(
            422,
            "quote_expired",
            "quote is expired and cannot produce a contract",
            details=[{"field": "valid_until", "actual": _aware(quote.valid_until).isoformat()}],
        )


def _pick(
    body: dict[str, Any], snapshot: dict[str, Any], lead: SalesLead | None, key: str
) -> Any:
    if body.get(key) is not None:
        return body[key]
    if snapshot.get(key) is not None:
        return snapshot[key]
    if lead is not None:
        return getattr(lead, key, None)
    return None


def _required(value: Any, field: str) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ApiError(
            422,
            "missing_field",
            "required contract field is missing",
            details=[{"field": field, "type": "missing"}],
        )
    return value.strip() if isinstance(value, str) else value


def generate_contract(
    session: Session,
    factory: sessionmaker[Session],
    actor: Actor,
    quote_id: uuid.UUID,
    body: dict[str, Any],
) -> tuple[SalesContract, dict[str, Any]]:
    unknown = sorted(key for key in body if key not in GENERATE_FIELDS)
    if unknown:
        raise ApiError(
            422,
            "unknown_field",
            "request contains fields that are not accepted on generation",
            details=[{"field": key, "loc": ["body", key]} for key in unknown],
        )

    quote = _get_quote(session, quote_id, actor)
    now = clock.now_utc()
    _assert_quote_usable(quote, now)

    existing = _active_contract_for_quote(session, quote_id)
    if existing is not None:
        raise ApiError(
            409,
            "contract_already_exists",
            "an active contract already exists for this quote",
            details=[{"contract_id": str(existing.id), "contract_no": existing.contract_no}],
        )

    snapshot = dict(quote.calc_snapshot or {})
    try:
        frozen = extract_frozen(snapshot)
    except SnapshotError as exc:
        raise ApiError(
            500,
            "snapshot_incomplete",
            "quote calc_snapshot cannot seed a contract",
            details=[{"missing": exc.missing, "invalid": exc.invalid}],
        ) from exc

    lead = session.get(SalesLead, quote.lead_id)
    site = session.get(OrgSite, quote.site_id)
    if site is None:
        raise ApiError(500, "site_missing", "site directory entry is missing for this quote")

    company_name = _required(_pick(body, snapshot, lead, "company_name"), "company_name")
    uscc = str(_required(_pick(body, snapshot, lead, "uscc"), "uscc")).upper()
    if not USCC_PATTERN.match(uscc):
        raise ApiError(
            422,
            "invalid_uscc",
            "uscc must be an 18-character unified social credit code",
            details=[{"field": "uscc"}],
        )
    signer_name = _required(_pick(body, snapshot, lead, "signer_name"), "signer_name")
    signer_title = _required(_pick(body, snapshot, lead, "signer_title"), "signer_title")
    template_id = _required(_pick(body, snapshot, None, "template_id"), "template_id")
    template_version = _pick(body, snapshot, None, "template_version") or 1
    if not isinstance(template_version, int) or template_version < 1:
        raise ApiError(422, "invalid_template_version", "template_version must be >= 1")
    signer_mobile = _pick(body, snapshot, None, "signer_mobile")
    if signer_mobile is not None and not isinstance(signer_mobile, str):
        raise ApiError(422, "invalid_signer_mobile", "signer_mobile must be a string")

    contract: SalesContract | None = None
    for attempt in (1, 2):
        try:
            contract_no = next_contract_no(session, site, now)
            contract = SalesContract(
                org_id=quote.org_id,
                site_id=quote.site_id,
                contract_no=contract_no,
                lead_id=quote.lead_id,
                quote_id=quote.id,
                quote_revision=quote.revision,
                company_name=company_name,
                uscc=uscc,
                signer_name=signer_name,
                signer_title=signer_title,
                signer_mobile_enc=encrypt_mobile(signer_mobile) if signer_mobile else None,
                template_id=template_id,
                template_version=template_version,
                status=ContractStatus.DRAFT.value,
                created_by=actor.actor_id,
                **frozen,
            )
            session.add(contract)
            session.flush()
            if lead is not None:
                funnel.enqueue_contract_created(session, contract.id, lead)
            session.commit()
            break
        except IntegrityError as exc:
            session.rollback()
            name = _constraint_name(exc)
            if _is_quote_conflict(name):
                race = _active_contract_for_quote(session, quote_id)
                details = [] if race is None else [{"contract_id": str(race.id), "contract_no": race.contract_no}]
                raise ApiError(
                    409,
                    "contract_already_exists",
                    "an active contract already exists for this quote",
                    details=details,
                ) from exc
            if _is_number_conflict(name) and attempt == 1:
                continue
            raise
    if contract is None:
        raise ApiError(409, "contract_no_conflict", "contract number allocation kept colliding")

    try:
        funnel_result = funnel.dispatch_contract_created(factory, contract.id)
    except Exception:  # pragma: no cover - side effect must not fail the request
        LOGGER.exception("funnel dispatch deferred for contract %s", contract.id)
        funnel_result = {"outcome": "deferred"}
    return contract, funnel_result


def list_contracts(
    session: Session,
    actor: Actor,
    *,
    limit: int,
    offset: int,
    status: str | None,
) -> tuple[list[SalesContract], int]:
    conditions = [scope_clause(actor)]
    if status is not None:
        if status not in CONTRACT_STATUSES:
            raise ApiError(
                422,
                "invalid_status",
                "status filter is not a contract status",
                details=[{"field": "status", "allowed": list(CONTRACT_STATUSES)}],
            )
        conditions.append(SalesContract.status == status)

    total = session.scalar(select(func.count()).select_from(SalesContract).where(*conditions)) or 0
    rows = session.execute(
        select(SalesContract)
        .where(*conditions)
        .order_by(SalesContract.created_at.desc(), SalesContract.id)
        .offset(offset)
        .limit(limit)
    ).scalars().all()
    return list(rows), int(total)


def patch_contract(
    session: Session, actor: Actor, contract_id: uuid.UUID, payload: dict[str, Any]
) -> SalesContract:
    contract = get_contract(session, actor, contract_id)
    if not isinstance(payload, dict):
        raise ApiError(422, "invalid_body", "body must be a JSON object")

    frozen = [key for key in FROZEN_FIELDS if key in payload]
    if frozen:
        raise ApiError(
            422,
            "immutable_field",
            "money and lease terms are copied from the quote and cannot be edited",
            details=[
                {"field": key, "loc": ["body", key], "type": "immutable_field"}
                for key in frozen
            ],
        )

    unknown = [key for key in payload if key not in PATCH_FIELDS]
    if unknown:
        raise ApiError(
            422,
            "unknown_field",
            "field is not editable",
            details=[{"field": key, "loc": ["body", key], "type": "unknown_field"} for key in unknown],
        )

    if not payload:
        raise ApiError(422, "empty_patch", "at least one editable field is required")

    if contract.status != ContractStatus.DRAFT.value:
        raise ApiError(
            409,
            "contract_not_draft",
            "only a draft contract can be patched",
            details=[{"status": contract.status}],
        )

    if "signer_name" in payload:
        contract.signer_name = _text(payload["signer_name"], "signer_name", 80)
    if "signer_title" in payload:
        contract.signer_title = _text(payload["signer_title"], "signer_title", 80)
    if "signer_mobile" in payload:
        mobile = _text(payload["signer_mobile"], "signer_mobile", 32)
        contract.signer_mobile_enc = encrypt_mobile(mobile)
    if "template_id" in payload:
        contract.template_id = _text(payload["template_id"], "template_id", 64)
    if "template_version" in payload:
        version = payload["template_version"]
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ApiError(422, "invalid_template_version", "template_version must be an integer >= 1")
        contract.template_version = version

    session.commit()
    return contract


def _text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ApiError(422, "invalid_field", field + " must be a string", details=[{"field": field}])
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        raise ApiError(
            422,
            "invalid_field",
            field + " must be a non-empty string of at most " + str(max_length) + " characters",
            details=[{"field": field}],
        )
    return cleaned


def void_contract(
    session: Session, actor: Actor, contract_id: uuid.UUID, reason: Any
) -> SalesContract:
    if not isinstance(reason, str):
        raise ApiError(422, "void_reason_required", "void reason is required")
    cleaned = reason.strip()
    if len(cleaned) < 2 or len(cleaned) > 200:
        raise ApiError(
            422,
            "void_reason_invalid",
            "void reason must be 2 to 200 characters after trimming",
            details=[{"field": "reason", "actual_length": len(cleaned)}],
        )

    contract = get_contract(session, actor, contract_id)
    if not can_void(actor, contract):
        raise ApiError(403, "forbidden_role", "only a supervisor or the site owner may void a contract")
    if contract.status not in VOIDABLE_STATUSES:
        raise ApiError(
            409,
            "contract_not_voidable",
            "contract status is terminal and cannot be voided",
            details=[{"status": contract.status}],
        )

    contract.status = ContractStatus.VOID.value
    contract.void_reason = cleaned
    session.commit()
    return contract


def mobile_mask(contract: SalesContract) -> str | None:
    from app.crypto import decrypt_mobile

    return mask_mobile(decrypt_mobile(contract.signer_mobile_enc))
