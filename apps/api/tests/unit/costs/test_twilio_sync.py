from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.call import Call
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.services.costs.twilio_sync import sync_twilio_costs


@pytest.mark.asyncio
async def test_negative_price_stored_as_absolute(db_session, monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC_test")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "tok_test")
    org = Organization(id=uuid4(), name="Clinic T1", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    ended = datetime.now(UTC) - timedelta(minutes=10)
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="+919000000001",
        started_at=ended - timedelta(seconds=90),
        ended_at=ended,
        duration_seconds=90,
        twilio_call_sid="CA_neg_1",
        cost_status="pending",
    )
    db_session.add_all([org, call])
    await db_session.commit()

    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200, json={"sid": "CA_neg_1", "price": "-0.0255", "price_unit": "usd", "duration": "90"}
        )
    )
    async with httpx.AsyncClient(transport=transport) as client:
        n = await sync_twilio_costs(db_session, http_client=client)
    assert n == 1
    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "CA_neg_1"))
    assert float(row.amount) == pytest.approx(0.0255)
    assert float(row.amount_usd) == pytest.approx(0.0255)
    assert row.status == "final"


@pytest.mark.asyncio
async def test_null_price_backs_off_then_marks_unavailable_after_48h(db_session, monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC_test")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "tok_test")
    org = Organization(id=uuid4(), name="Clinic T2", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    ended_recent = datetime.now(UTC) - timedelta(minutes=10)
    ended_old = datetime.now(UTC) - timedelta(hours=50)
    c_recent = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="+919000000002",
        started_at=ended_recent - timedelta(seconds=60),
        ended_at=ended_recent,
        duration_seconds=60,
        twilio_call_sid="CA_null_1",
        cost_status="pending",
    )
    c_old = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="+919000000003",
        started_at=ended_old - timedelta(seconds=60),
        ended_at=ended_old,
        duration_seconds=60,
        twilio_call_sid="CA_null_2",
        cost_status="pending",
    )
    db_session.add_all([org, c_recent, c_old])
    await db_session.commit()

    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"price": None, "price_unit": "usd", "duration": "60"})
    )
    async with httpx.AsyncClient(transport=transport) as client:
        await sync_twilio_costs(db_session, http_client=client)

    r_recent = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "CA_null_1"))
    r_old = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "CA_null_2"))
    assert r_recent.status == "pending"
    assert r_recent.attempts == 1
    assert r_old.status == "unavailable"


@pytest.mark.asyncio
async def test_non_usd_without_fx_leaves_usd_null_and_warns(db_session, monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC_test")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "tok_test")
    org = Organization(id=uuid4(), name="Clinic T3", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    ended = datetime.now(UTC) - timedelta(minutes=10)
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="+919000000004",
        started_at=ended - timedelta(seconds=60),
        ended_at=ended,
        duration_seconds=60,
        twilio_call_sid="CA_eur_1",
        cost_status="pending",
    )
    db_session.add_all([org, call])
    await db_session.commit()

    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"price": "-0.05", "price_unit": "eur", "duration": "60"})
    )
    async with httpx.AsyncClient(transport=transport) as client:
        await sync_twilio_costs(db_session, http_client=client)

    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "CA_eur_1"))
    assert float(row.amount) == pytest.approx(0.05)
    assert row.currency == "EUR"
    assert row.amount_usd is None
    assert row.raw["fx_missing"] is True


@pytest.mark.asyncio
async def test_simulator_calls_are_not_applicable(db_session, monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC_test")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "tok_test")
    org = Organization(id=uuid4(), name="Clinic T4", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    ended = datetime.now(UTC) - timedelta(minutes=10)
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=ended - timedelta(seconds=60),
        ended_at=ended,
        duration_seconds=60,
        cost_status="not_applicable",
    )
    db_session.add_all([org, call])
    await db_session.commit()

    transport = httpx.MockTransport(lambda req: pytest.fail("Twilio should not be called for simulator"))
    async with httpx.AsyncClient(transport=transport) as client:
        n = await sync_twilio_costs(db_session, call_id=call.id, http_client=client)
    assert n == 0


@pytest.mark.asyncio
async def test_settled_partial_calls_do_not_block_new_calls(db_session, monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC_test")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "tok_test")
    org = Organization(id=uuid4(), name="Clinic T9", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    base = datetime.now(UTC) - timedelta(hours=5)
    for i in range(105):
        ended = base + timedelta(seconds=i)
        sid = f"CA_settled_{i}"
        db_session.add(
            Call(
                id=uuid4(),
                org_id=org.id,
                caller_phone="+919000000009",
                started_at=ended - timedelta(seconds=30),
                ended_at=ended,
                duration_seconds=30,
                twilio_call_sid=sid,
                cost_status="partial",
            )
        )
        db_session.add(
            UsageCost(
                org_id=org.id,
                occurred_at=ended,
                provider="twilio",
                component="telephony",
                sku="voice_call",
                unit="minute",
                quantity=0.5,
                source="provider_reported",
                status="final",
                provider_ref=sid,
            )
        )
    fresh_end = datetime.now(UTC) - timedelta(minutes=10)
    db_session.add(
        Call(
            id=uuid4(),
            org_id=org.id,
            caller_phone="+919000000010",
            started_at=fresh_end - timedelta(seconds=60),
            ended_at=fresh_end,
            duration_seconds=60,
            twilio_call_sid="CA_fresh",
            cost_status="pending",
        )
    )
    await db_session.commit()

    fetched: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        fetched.append(req.url.path)
        return httpx.Response(200, json={"sid": "CA_fresh", "price": "-0.01", "price_unit": "usd", "duration": "60"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        n = await sync_twilio_costs(db_session, http_client=client)
    assert n == 1
    assert len(fetched) == 1 and fetched[0].endswith("/Calls/CA_fresh.json")
