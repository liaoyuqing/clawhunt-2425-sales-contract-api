"""Lead stage advance: outbox committed with the contract, dispatched afterwards."""

from __future__ import annotations

from sqlalchemy import delete, select

from app.models import FunnelOutbox, SalesContract, SalesLead
from app.services import contracts as contract_service
from tests.helpers import headers, seed_quote


def post_contract(api, quote_id):
    return api.client.post(
        "/api/sales/quotes/" + str(quote_id) + "/contract", json={}, headers=headers()
    )


def test_quoting_lead_advances_to_contracting(api):
    ids = seed_quote(api)
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 201, response.text
    with api.factory() as session:
        lead = session.get(SalesLead, ids["lead_id"])
        assert lead.stage == "contracting"
        outbox = session.execute(select(FunnelOutbox)).scalars().one()
        assert outbox.status == "done"
        assert outbox.event_type == "lead.contract_created"
        assert outbox.payload["trigger"] == "system"
        assert outbox.payload["outcome"] == "advanced"


def test_lead_already_contracting_is_not_regressed(api):
    ids = seed_quote(api, lead_stage="contracting")
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 201, response.text
    with api.factory() as session:
        lead = session.get(SalesLead, ids["lead_id"])
        assert lead.stage == "contracting"
        outbox = session.execute(select(FunnelOutbox)).scalars().one()
        assert outbox.payload["outcome"] == "skipped"


def test_failed_contract_leaves_lead_and_outbox_untouched(api, monkeypatch):
    ids = seed_quote(api)
    first = post_contract(api, ids["quote_id"])
    assert first.status_code == 201, first.text

    with api.factory() as session:
        lead = session.get(SalesLead, ids["lead_id"])
        lead.stage = "quoting"
        session.execute(delete(FunnelOutbox))
        session.commit()

    monkeypatch.setattr(contract_service, "_active_contract_for_quote", lambda session, quote_id: None)
    second = post_contract(api, ids["quote_id"])
    assert second.status_code == 409, second.text

    with api.factory() as session:
        lead = session.get(SalesLead, ids["lead_id"])
        assert lead.stage == "quoting"
        assert session.execute(select(FunnelOutbox)).scalars().all() == []
        assert session.query(SalesContract).count() == 1


def test_expired_quote_does_not_add_an_outbox_row(api):
    ids = seed_quote(api)
    with api.factory() as session:
        from app.models import SalesQuote
        from datetime import datetime, timedelta, timezone

        quote = session.get(SalesQuote, ids["quote_id"])
        quote.valid_until = datetime.now(timezone.utc) - timedelta(days=2)
        session.commit()
    response = post_contract(api, ids["quote_id"])
    assert response.status_code == 422
    with api.factory() as session:
        assert session.execute(select(FunnelOutbox)).scalars().all() == []
        assert session.get(SalesLead, ids["lead_id"]).stage == "quoting"
