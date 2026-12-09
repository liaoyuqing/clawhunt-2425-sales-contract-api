"""Shared fixtures data. Every party, company and unit here is fictitious."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from app.models import OrgSite, SalesLead, SalesQuote

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
ORG2_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
SITE_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")
SITE2_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")

BASE_NOW = datetime(2026, 12, 9, 2, 0, tzinfo=timezone.utc)

UNIT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
UNIT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"

ACTOR_SALES = "actor-sales-1"
ACTOR_SALES_2 = "actor-sales-2"
ACTOR_SUPERVISOR = "actor-supervisor-1"
ACTOR_SITE_OWNER = "actor-owner-site1"
ACTOR_SITE_OWNER_2 = "actor-owner-site2"
ACTOR_ADMIN = "actor-admin-1"


def headers(
    role: str = "sales",
    actor_id: str = ACTOR_SALES,
    org_id: uuid.UUID = ORG_ID,
    site_id: uuid.UUID | None = SITE_ID,
) -> dict[str, str]:
    values = {"X-Actor-Id": actor_id, "X-Actor-Role": role, "X-Actor-Org": str(org_id)}
    if site_id is not None:
        values["X-Actor-Site"] = str(site_id)
    return values


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_snapshot(**overrides: Any) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "final_monthly_cents": 1_234_500,
        "free_days": 15,
        "contract_total_cents": 14_814_000,
        "first_year_amount_cents": 7_407_000,
        "deposit_cents": 2_469_000,
        "unit_ids": [UNIT_A, UNIT_B],
        "start_date": "2026-12-01",
        "end_date": "2028-11-30",
        "term_months": 24,
        "payment_cycle": "quarterly",
        "company_name": "示例未来科技（虚构）有限公司",
        "uscc": "91310000MA1FL0XX2N",
        "signer_name": "示例联系人",
        "signer_title": "行政负责人",
        "signer_mobile": "13800012345",
        "template_id": "tpl-standard-v3",
        "template_version": 3,
    }
    snapshot.update(overrides)
    return snapshot


def seed_quote(
    api: Any,
    *,
    quote_status: str = "approved",
    valid_until: datetime | None = None,
    snapshot: dict[str, Any] | None = None,
    lead_stage: str = "quoting",
    revision: int = 3,
    site_id: uuid.UUID = SITE_ID,
    site_code: str = "SITE01",
    org_id: uuid.UUID = ORG_ID,
    site_name: str = "示例会所 A（虚构）",
) -> dict[str, uuid.UUID]:
    with api.factory() as session:
        site = session.get(OrgSite, site_id)
        if site is None:
            session.add(
                OrgSite(
                    id=site_id,
                    org_id=org_id,
                    code=site_code,
                    name=site_name,
                    tz_offset_minutes=480,
                )
            )
            session.flush()
        lead = SalesLead(
            org_id=org_id,
            site_id=site_id,
            stage=lead_stage,
            company_name="示例未来科技（虚构）有限公司",
            uscc="91310000MA1FL0XX2N",
            signer_name="示例联系人",
            signer_title="行政负责人",
        )
        session.add(lead)
        session.flush()
        quote = SalesQuote(
            org_id=org_id,
            site_id=site_id,
            lead_id=lead.id,
            quote_no="BJ-2026-0001",
            revision=revision,
            status=quote_status,
            valid_until=valid_until,
            calc_snapshot=snapshot if snapshot is not None else make_snapshot(),
        )
        session.add(quote)
        session.commit()
        return {"quote_id": quote.id, "lead_id": lead.id, "site_id": site_id, "org_id": org_id}
