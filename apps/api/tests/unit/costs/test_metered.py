from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.call import Call
from app.models.organization import Organization
from app.models.provider_price import ProviderPrice
from app.models.usage_cost import UsageCost
from app.services.costs.metered import allocate_included_monthly_units, record_call_usage


@pytest.mark.asyncio
async def test_llm_rows_use_exact_tokens_per_kind(db_session):
    org = Organization(id=uuid4(), name="Clinic M1", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    for unit, price in (
        ("input_token", "0.000001"),
        ("cached_input_token", "0.00000025"),
        ("output_token", "0.000004"),
        ("thinking_token", "0.000002"),
    ):
        db_session.add(
            ProviderPrice(
                provider="gemini",
                sku="gemini-exact",
                unit=unit,
                unit_price_usd=Decimal(price),
                tier="paid",
                effective_from=t0 - timedelta(days=1),
            )
        )
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=t0,
        ended_at=t0 + timedelta(seconds=60),
        duration_seconds=60,
        telemetry={
            "llm_requests": [
                {
                    "request_id": "req-exact-1",
                    "provider": "gemini",
                    "model": "gemini-exact",
                    "prompt_tokens": 1000,
                    "cached_tokens": 400,
                    "completion_tokens": 200,
                    "thinking_tokens": 100,
                }
            ]
        },
    )
    db_session.add(call)
    await db_session.commit()

    await record_call_usage(db_session, call)
    rows = (
        await db_session.scalars(select(UsageCost).where(UsageCost.call_id == call.id, UsageCost.component == "llm"))
    ).all()
    by_unit = {r.unit: r for r in rows}
    assert float(by_unit["input_token"].quantity) == 600
    assert float(by_unit["cached_input_token"].quantity) == 400
    assert float(by_unit["output_token"].quantity) == 200
    assert float(by_unit["thinking_token"].quantity) == 100
    assert float(by_unit["input_token"].amount_usd) == pytest.approx(0.0006)
    assert float(by_unit["cached_input_token"].amount_usd) == pytest.approx(0.0001)
    assert float(by_unit["output_token"].amount_usd) == pytest.approx(0.0008)
    assert float(by_unit["thinking_token"].amount_usd) == pytest.approx(0.0002)


@pytest.mark.asyncio
async def test_free_tier_is_zero_with_list_value(db_session):
    org = Organization(id=uuid4(), name="Clinic M2", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    db_session.add_all(
        [
            ProviderPrice(
                provider="gemini",
                sku="gemini-free-test",
                unit="input_token",
                unit_price_usd=Decimal("0"),
                tier="free",
                effective_from=t0 - timedelta(days=1),
            ),
            ProviderPrice(
                provider="gemini",
                sku="gemini-free-test",
                unit="input_token",
                unit_price_usd=Decimal("0.000001"),
                tier="paid",
                effective_from=t0 - timedelta(days=1),
            ),
        ]
    )
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=t0,
        ended_at=t0 + timedelta(seconds=30),
        duration_seconds=30,
        telemetry={
            "llm_requests": [
                {
                    "request_id": "req-free-1",
                    "provider": "gemini",
                    "model": "gemini-free-test",
                    "prompt_tokens": 500,
                    "completion_tokens": 0,
                }
            ]
        },
    )
    db_session.add(call)
    await db_session.commit()

    await record_call_usage(db_session, call)
    row = await db_session.scalar(select(UsageCost).where(UsageCost.call_id == call.id, UsageCost.component == "llm"))
    assert float(row.amount_usd) == 0.0
    assert row.raw["list_value_usd"] == pytest.approx(0.0005)


@pytest.mark.asyncio
async def test_included_per_month_allocates_in_time_order(db_session):
    org = Organization(id=uuid4(), name="Clinic M3", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    month_start = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    price = ProviderPrice(
        provider="livekit",
        sku="inc_agent",
        unit="minute",
        unit_price_usd=Decimal("0.01"),
        included_per_month=Decimal("10"),
        tier="paid",
        effective_from=month_start,
    )
    db_session.add(price)
    await db_session.flush()
    r1 = UsageCost(
        org_id=org.id,
        occurred_at=month_start + timedelta(hours=1),
        provider="livekit",
        component="agent",
        sku="inc_agent",
        unit="minute",
        quantity=Decimal("6"),
        unit_price_usd=Decimal("0.01"),
        amount_usd=Decimal("0.06"),
        source="metered",
        status="final",
        provider_ref="inc-1",
        price_id=price.id,
    )
    r2 = UsageCost(
        org_id=org.id,
        occurred_at=month_start + timedelta(hours=2),
        provider="livekit",
        component="agent",
        sku="inc_agent",
        unit="minute",
        quantity=Decimal("7"),
        unit_price_usd=Decimal("0.01"),
        amount_usd=Decimal("0.07"),
        source="metered",
        status="final",
        provider_ref="inc-2",
        price_id=price.id,
    )
    db_session.add_all([r1, r2])
    await db_session.commit()

    await allocate_included_monthly_units(db_session, month_start)
    await db_session.refresh(r1)
    await db_session.refresh(r2)
    assert float(r1.amount_usd) == 0.0
    assert float(r2.amount_usd) == pytest.approx(0.03)


@pytest.mark.asyncio
async def test_new_model_without_price_is_unpriced_not_estimated(db_session):
    org = Organization(id=uuid4(), name="Clinic M4", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=t0,
        ended_at=t0 + timedelta(seconds=30),
        duration_seconds=30,
        telemetry={
            "llm_requests": [
                {
                    "request_id": "req-unp-1",
                    "provider": "gemini",
                    "model": "gemini-brand-new",
                    "prompt_tokens": 500,
                    "completion_tokens": 100,
                }
            ]
        },
    )
    db_session.add(call)
    await db_session.commit()

    await record_call_usage(db_session, call)
    row = await db_session.scalar(select(UsageCost).where(UsageCost.call_id == call.id, UsageCost.component == "llm"))
    assert row.source == "unpriced"
    assert row.amount_usd is None


@pytest.mark.asyncio
async def test_record_call_usage_failure_never_blocks_settlement(db_session, monkeypatch):
    org = Organization(id=uuid4(), name="Clinic M5", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    call = Call(id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=datetime.now(UTC))
    db_session.add(call)
    await db_session.commit()

    async def boom(*args, **kwargs):
        raise RuntimeError("db error")

    monkeypatch.setattr("app.services.costs.metered.price_for", boom)
    call.telemetry = {
        "llm_requests": [{"request_id": "req-boom", "provider": "gemini", "model": "x", "prompt_tokens": 10}]
    }
    res = await record_call_usage(db_session, call)
    assert res == 0


@pytest.mark.asyncio
async def test_rerun_is_idempotent_on_provider_ref(db_session):
    org = Organization(id=uuid4(), name="Clinic M6", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=t0,
        ended_at=t0 + timedelta(seconds=60),
        duration_seconds=60,
        telemetry={
            "llm_requests": [
                {
                    "request_id": "req-idem-1",
                    "provider": "groq",
                    "model": "llama-3.3",
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                }
            ]
        },
    )
    db_session.add(call)
    await db_session.commit()

    first = await record_call_usage(db_session, call)
    second = await record_call_usage(db_session, call)
    assert first > 0
    assert second == 0
    rows = (await db_session.scalars(select(UsageCost).where(UsageCost.call_id == call.id))).all()
    assert len(rows) == 3
