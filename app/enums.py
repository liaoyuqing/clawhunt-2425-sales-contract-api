"""Enumerations that are persisted as short strings with CHECK constraints."""

from __future__ import annotations

from enum import StrEnum


class ContractStatus(StrEnum):
    DRAFT = "draft"
    SIGNING = "signing"
    SIGNED = "signed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    VOID = "void"


CONTRACT_STATUSES: tuple[str, ...] = tuple(s.value for s in ContractStatus)

#: Statuses a contract may still be voided from. A signed contract is terminal:
#: voiding it needs a separate legal process, so the API refuses with 409.
VOIDABLE_STATUSES: frozenset[str] = frozenset(
    {
        ContractStatus.DRAFT.value,
        ContractStatus.SIGNING.value,
        ContractStatus.REJECTED.value,
        ContractStatus.EXPIRED.value,
    }
)

#: Quote statuses that may produce a contract.
USABLE_QUOTE_STATUSES: frozenset[str] = frozenset({"approved", "sent", "accepted"})


class AttachmentType(StrEnum):
    CONTRACT_PDF = "contract_pdf"
    SIGNED_PDF = "signed_pdf"
    APPROVAL_RECORD = "approval_record"
    QUOTE_PDF = "quote_pdf"
    OTHER = "other"


ATTACHMENT_TYPES: tuple[str, ...] = tuple(t.value for t in AttachmentType)


class AttachmentVisibility(StrEnum):
    INTERNAL = "internal"
    SIGNING_PACKAGE = "signing_package"


ATTACHMENT_VISIBILITIES: tuple[str, ...] = tuple(v.value for v in AttachmentVisibility)


class LeadStage(StrEnum):
    QUOTING = "quoting"
    CONTRACTING = "contracting"
    SIGNED = "signed"


class ActorRole(StrEnum):
    ADMIN = "admin"
    SUPERVISOR = "supervisor"
    SITE_OWNER = "site_owner"
    SALES = "sales"


class DataScope(StrEnum):
    ORG = "org"
    SITE = "site"
    SELF = "self"
