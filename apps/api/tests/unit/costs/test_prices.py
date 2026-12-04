from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.admin_action import AdminAction
from app.models.call import Call
from app.models.organization import Organization
from app.models.provider_price import ProviderPrice
from app.models.usage_cost import UsageCost
from app.models.user import User
from app.services.costs.metered import record_call_usage, reprice_usage_costs
from app.services.costs.prices import price_for, upsert_price


@pytest.mark.asyncio
async def test_price_for_picks_row_in_effect_at_call_time(db_session):
    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 3, 0, 0, tzinfo=UTC)
    p1 = ProviderPrice(
        provider="gemini",
        sku="gemini-3.5-flash-lite",
        unit="input_token",
        unit_price_usd=Decimal("0.0000001"),
        effective_from=t0,
        effective_to=t1,
    )
    p2 = ProviderPrice(
        provider="gemini",
        sku="gemini-3.5-flash-lite",
        unit="input_token",
        unit_price_usd=Decimal("0.0000002"),
        effective_from=t1,
        effective_to=None,
    )
    db_session.add_all([p1, p2])
    await db_session.commit()

    got_old = await price_for(db_session, "gemini", "gemini-3.5-flash-lite", "input_token", t0 + timedelta(hours=12))
    got_new = await price_for(db_session, "gemini", "gemini-3.5-flash-lite", "input_token", t2)
    assert got_old.id == p1.id
    assert got_new.id == p2.id


@pytest.mark.asyncio
async def test_upsert_price_closes_previous_row_and_audits(db_session):
    actor = User(id=uuid4(), email="admin@example.com", full_name="Admin", is_active=True, is_platform_admin=True)
    db_session.add(actor)
    await db_session.commit()

    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    first = await upsert_price(
        db_session,
        provider="groq",
        sku="llama-3.3-70b",
        unit="input_token",
        unit_price_usd=0.0000005,
        tier="paid",
        included_per_month=0,
        effective_from=t0,
        source_url="https://groq.com/pricing",
        note=None,
        actor=actor,
        reason="Initial Groq price",
    )
    second = await upsert_price(
        db_session,
        provider="groq",
        sku="llama-3.3-70b",
        unit="input_token",
        unit_price_usd=0.0000006,
        tier="paid",
        included_per_month=0,
        effective_from=t1,
        source_url="https://groq.com/pricing",
        note=None,
        actor=actor,
        reason="Updated Groq price",
    )
    await db_session.refresh(first)
    assert first.effective_to.replace(tzinfo=UTC) == t1
    assert second.effective_to is None
    audits = (await db_session.scalars(select(AdminAction).where(AdminAction.action == "upsert_provider_price"))).all()
    assert len(audits) >= 2


@pytest.mark.asyncio
async def test_price_change_does_not_alter_past_rows_until_reprice(db_session):
    actor = User(id=uuid4(), email="admin2@example.com", full_name="Admin2", is_active=True, is_platform_admin=True)
    org = Organization(id=uuid4(), name="Clinic P", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add_all([actor, org])
    await db_session.commit()

    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    await upsert_price(
        db_session,
        provider="gemini",
        sku="gemini-2.5-flash",
        unit="input_token",
        unit_price_usd=0.000001,
        tier="paid",
        included_per_month=0,
        effective_from=t0,
        source_url=None,
        note=None,
        actor=actor,
        reason="Initial price",
    )
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=t0 + timedelta(hours=1),
        ended_at=t0 + timedelta(hours=1, minutes=1),
        duration_seconds=60,
        telemetry={
            "llm_requests": [
                {
                    "request_id": "r-p-1",
                    "provider": "gemini",
                    "model": "gemini-2.5-flash",
                    "prompt_tokens": 1000,
                    "completion_tokens": 0,
                }
            ]
        },
    )
    db_session.add(call)
    await db_session.commit()
    await record_call_usage(db_session, call)

    row = await db_session.scalar(select(UsageCost).where(UsageCost.call_id == call.id, UsageCost.component == "llm"))
    assert float(row.amount_usd) == pytest.approx(0.001)

    await upsert_price(
        db_session,
        provider="gemini",
        sku="gemini-2.5-flash",
        unit="input_token",
        unit_price_usd=0.000002,
        tier="paid",
        included_per_month=0,
        effective_from=t0,
        source_url=None,
        note=None,
        actor=actor,
        reason="Fix price from t0",
    )
    await db_session.refresh(row)
    assert float(row.amount_usd) == pytest.approx(0.001)

    await reprice_usage_costs(db_session, start_at=t0, end_at=t1, actor=actor, reason="Apply corrected price")
    await db_session.refresh(row)
    assert float(row.amount_usd) == pytest.approx(0.002)
