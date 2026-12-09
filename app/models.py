"""SQLAlchemy 2.0 models for contracts, attachments and the stubbed upstream tables.

Every business table carries id (UUID), org_id, site_id, created_at, created_by,
updated_at and deleted_at (soft delete). Money is stored as integer cents.

The tables named org_sites / sales_leads / sales_quotes belong to neighbouring
tickets (site directory, lead funnel, quotation). They are recreated here as
explicit stubs so this ticket can run standalone; the integration point is
documented in README.md.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.clock import now_utc
from app.enums import (
    ATTACHMENT_TYPES,
    ATTACHMENT_VISIBILITIES,
    CONTRACT_STATUSES,
)


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    return column + " IN (" + ", ".join("'" + v + "'" for v in values) + ")"


CONTRACT_STATUS_CHECK = _in_clause("status", CONTRACT_STATUSES)
ATTACHMENT_TYPE_CHECK = _in_clause("type", ATTACHMENT_TYPES)
ATTACHMENT_VISIBILITY_CHECK = _in_clause("visibility", ATTACHMENT_VISIBILITIES)


class Base(DeclarativeBase):
    pass


def _new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OrgSite(Base):
    """Stub for the site directory ticket: only the code and timezone are needed."""

    __tablename__ = "org_sites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tz_offset_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=480)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )

    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_org_sites_org_code"),)


class SalesLead(Base):
    """Stub for the lead funnel ticket: only the stage machine is modelled."""

    __tablename__ = "sales_leads"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(16), nullable=False, default="quoting")
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    uscc: Mapped[str] = mapped_column(String(32), nullable=False)
    signer_name: Mapped[str] = mapped_column(String(80), nullable=False)
    signer_title: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("stage IN ('quoting', 'contracting', 'signed')", name="ck_sales_leads_stage"),
    )


class SalesQuote(Base):
    """Stub for the quotation ticket. calc_snapshot is the single source of truth."""

    __tablename__ = "sales_quotes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    quote_no: Mapped[str] = mapped_column(String(40), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    calc_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'sent', 'approved', 'accepted', 'rejected', 'expired')",
            name="ck_sales_quotes_status",
        ),
    )


class SalesContract(Base):
    __tablename__ = "sales_contracts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    contract_no: Mapped[str] = mapped_column(String(40), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    quote_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sales_quotes.id", ondelete="RESTRICT"), nullable=False
    )
    quote_revision: Mapped[int] = mapped_column(Integer, nullable=False)

    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    uscc: Mapped[str] = mapped_column(String(32), nullable=False)
    signer_name: Mapped[str] = mapped_column(String(80), nullable=False)
    signer_title: Mapped[str] = mapped_column(String(80), nullable=False)
    #: Encrypted at rest; the plaintext never reaches this column.
    signer_mobile_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    unit_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    term_months: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_cycle: Mapped[str] = mapped_column(String(16), nullable=False)

    final_monthly_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    free_days: Mapped[int] = mapped_column(Integer, nullable=False)
    contract_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    first_year_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    deposit_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    esign_flow_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("org_id", "contract_no", name="uq_sales_contracts_org_no"),
        Index(
            "uq_sales_contracts_quote_active",
            "quote_id",
            unique=True,
            postgresql_where=text("status <> 'void' AND deleted_at IS NULL"),
            sqlite_where=text("status <> 'void' AND deleted_at IS NULL"),
        ),
        Index("ix_sales_contracts_site_status", "site_id", "status"),
        CheckConstraint(CONTRACT_STATUS_CHECK, name="ck_sales_contracts_status"),
        CheckConstraint("term_months > 0", name="ck_sales_contracts_term"),
        CheckConstraint(
            "final_monthly_cents >= 0 AND free_days >= 0 AND contract_total_cents >= 0 "
            "AND first_year_amount_cents >= 0 AND deposit_cents >= 0",
            name="ck_sales_contracts_amounts",
        ),
        CheckConstraint(
            "status <> 'void' OR (void_reason IS NOT NULL AND length(trim(void_reason)) >= 2)",
            name="ck_sales_contracts_void_reason",
        ),
    )


class SalesContractAttachment(Base):
    __tablename__ = "sales_contract_attachments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sales_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False)
    file_key: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("contract_id", "type", "version", name="uq_attachments_contract_type_version"),
        CheckConstraint(
            ATTACHMENT_TYPE_CHECK,
            name="ck_attachments_type",
        ),
        CheckConstraint(
            ATTACHMENT_VISIBILITY_CHECK,
            name="ck_attachments_visibility",
        ),
        CheckConstraint("length(sha256) = 64", name="ck_attachments_sha256_len"),
        CheckConstraint("version >= 1", name="ck_attachments_version"),
    )


class SiteMonthCounter(Base):
    """Per (site, yyyymm) counter backing the HT-{site}-{yyyymm}-{seq} number."""

    __tablename__ = "site_month_counters"

    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    yyyymm: Mapped[str] = mapped_column(String(6), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    last_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc
    )

    __table_args__ = (CheckConstraint("last_seq >= 0", name="ck_site_month_counters_seq"),)


class FunnelOutbox(Base):
    """Outbox row for the lead stage transition, dispatched after commit."""

    __tablename__ = "funnel_outbox"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    contract_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now_utc
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('pending', 'done', 'failed')", name="ck_funnel_outbox_status"),
    )
