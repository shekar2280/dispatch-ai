from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.models.call import Call
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.services.costs.call_status import recompute_call_cost_status


@pytest.mark.asyncio
async def test_final_partial_pending_rules(db_session):
    org = Organization(id=uuid4(), name="Clinic CS", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="+919000000010",
        twilio_call_sid="CA_cs_1",
        started_at=datetime.now(UTC),
        telemetry={},
    )
    db_session.add_all([org, call])
    await db_session.commit()

    assert await recompute_call_cost_status(db_session, call) == "pending"

    now = datetime.now(UTC)
    db_session.add(
        UsageCost(
            call_id=call.id,
            org_id=org.id,
            occurred_at=now,
            provider="gemini",
            component="llm",
            sku="g",
            unit="input_token",
            quantity=Decimal("10"),
            source="metered",
            status="final",
            provider_ref="cs-1",
        )
    )
    await db_session.commit()
    assert await recompute_call_cost_status(db_session, call) == "partial"

    for comp, prov in (("agent", "livekit"), ("telephony", "twilio"), ("sip", "twilio")):
        db_session.add(
            UsageCost(
                call_id=call.id,
                org_id=org.id,
                occurred_at=now,
                provider=prov,
                component=comp,
                sku="s",
                unit="minute",
                quantity=Decimal("1"),
                source="metered",
                status="final",
                provider_ref=f"cs-{comp}",
            )
        )
    await db_session.commit()
    assert await recompute_call_cost_status(db_session, call) == "final"
