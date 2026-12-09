"""Lead stage transition delivered through an outbox after the contract commit.

Writing the transition inside the contract transaction would roll the stage back
with a failed contract; writing it before the commit would advance the funnel for
a contract that never exists. The outbox row is committed with the contract and
dispatched afterwards; the dispatch is idempotent per contract_id.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.clock import now_utc
from app.db import is_postgres
from app.enums import LeadStage
from app.models import FunnelOutbox, SalesLead

EVENT_CONTRACT_CREATED = "lead.contract_created"


def enqueue_contract_created(session: Session, contract_id: uuid.UUID, lead: SalesLead) -> FunnelOutbox:
    row = FunnelOutbox(
        org_id=lead.org_id,
        site_id=lead.site_id,
        event_type=EVENT_CONTRACT_CREATED,
        contract_id=contract_id,
        lead_id=lead.id,
        payload={"contract_id": str(contract_id), "trigger": "system"},
        status="pending",
    )
    session.add(row)
    return row


def dispatch_contract_created(factory: sessionmaker[Session], contract_id: uuid.UUID) -> dict[str, Any]:
    """Apply the pending transition once. Returns a small machine-readable report."""
    with factory() as session:
        statement = select(FunnelOutbox).where(
            FunnelOutbox.contract_id == contract_id,
            FunnelOutbox.event_type == EVENT_CONTRACT_CREATED,
        )
        outbox = session.execute(statement).scalars().first()
        if outbox is None:
            return {"outcome": "no_event"}
        if outbox.status == "done":
            return {"outcome": "already_done"}

        lead_statement = select(SalesLead).where(SalesLead.id == outbox.lead_id)
        if is_postgres(session):
            lead_statement = lead_statement.with_for_update()
        lead = session.execute(lead_statement).scalar_one_or_none()
        outbox.attempts += 1
        if lead is None:
            outbox.status = "failed"
            session.commit()
            return {"outcome": "lead_missing"}

        if lead.stage == LeadStage.QUOTING.value:
            lead.stage = LeadStage.CONTRACTING.value
            outcome = "advanced"
        else:
            outcome = "skipped"
        outbox.status = "done"
        outbox.processed_at = now_utc()
        outbox.payload = {**outbox.payload, "trigger": "system", "outcome": outcome}
        session.commit()
        return {"outcome": outcome, "lead_stage": lead.stage}
