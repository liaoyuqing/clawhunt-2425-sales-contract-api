"""Request and response models. They double as the OpenAPI component schemas."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ContractBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    site_id: UUID
    contract_no: str
    lead_id: UUID
    quote_id: UUID
    quote_revision: int
    company_name: str
    uscc: str
    unit_ids: list[str]
    start_date: date
    end_date: date
    term_months: int
    payment_cycle: str
    final_monthly_cents: int
    free_days: int
    contract_total_cents: int
    first_year_amount_cents: int
    deposit_cents: int
    template_id: str
    template_version: int
    status: str
    esign_flow_id: str | None = None
    signed_at: datetime | None = None
    void_reason: str | None = None
    created_at: datetime
    created_by: str | None = None


class ContractOut(ContractBase):
    """Detail view: signer identity is present, the mobile number only as a mask."""

    signer_name: str
    signer_title: str
    signer_mobile_masked: str | None = None


class ContractListOut(BaseModel):
    items: list[ContractBase]
    total: int
    limit: int
    offset: int


class GenerateContractRequest(BaseModel):
    """Optional overrides; money and lease terms always come from the quote."""

    company_name: str | None = Field(default=None, max_length=200)
    uscc: str | None = Field(default=None, max_length=32)
    signer_name: str | None = Field(default=None, max_length=80)
    signer_title: str | None = Field(default=None, max_length=80)
    signer_mobile: str | None = Field(default=None, max_length=32)
    template_id: str | None = Field(default=None, max_length=64)
    template_version: int | None = Field(default=None, ge=1)


class PatchContractRequest(BaseModel):
    """Editable fields only. The ten frozen fields are refused with 422."""

    model_config = ConfigDict(extra="allow")

    signer_name: str | None = Field(default=None, max_length=80)
    signer_title: str | None = Field(default=None, max_length=80)
    signer_mobile: str | None = Field(default=None, max_length=32)
    template_id: str | None = Field(default=None, max_length=64)
    template_version: int | None = Field(default=None, ge=1)


class VoidContractRequest(BaseModel):
    """Reason is validated in the service so the 422 body carries a stable code."""

    reason: str | None = Field(default=None, description="2-200 characters after trimming")


class AttachmentCreate(BaseModel):
    type: str
    visibility: str
    file_key: str = Field(min_length=1, max_length=512)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contract_id: UUID
    type: str
    visibility: str
    file_key: str
    sha256: str
    version: int
    superseded_at: datetime | None = None
    created_at: datetime


class AttachmentListOut(BaseModel):
    items: list[AttachmentOut]
    view: str


class ErrorBody(BaseModel):
    detail: str
    code: str
    details: list[dict] = Field(default_factory=list)
