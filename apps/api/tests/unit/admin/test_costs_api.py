from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.security import get_current_user
from app.main import app
from app.models.call import Call
from app.models.organization import Organization
from app.models.provider_price import ProviderPrice
from app.models.provider_statement import ProviderStatement
from app.models.usage_cost import UsageCost
from app.models.user import User
from app.services.admin.costs import get_costs, get_statements_comparison
from app.services.costs.metered import reprice_usage_costs


@pytest.mark.asyncio
async def test_costs_totals_equal_sum_of_usage_costs(db_session):
    org = Organization(id=uuid4(), name="Clinic C1", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    now = datetime.now(UTC)
    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=now - timedelta(minutes=5),
        ended_at=now,
        duration_seconds=60,
        cost_status="final",
    )
    db_session.add_all([org, call])
    await db_session.flush()
    db_session.add_all(
        [
            UsageCost(
                call_id=call.id,
                org_id=org.id,
                occurred_at=now - timedelta(minutes=2),
                provider="twilio",
                component="telephony",
                sku="voice_call",
                unit="minute",
                quantity=Decimal("1"),
                amount=Decimal("0.015"),
                currency="USD",
                amount_usd=Decimal("0.015"),
                source="provider_reported",
                status="final",
                provider_ref="c-sum-1",
            ),
            UsageCost(
                call_id=call.id,
                org_id=org.id,
                occurred_at=now - timedelta(minutes=2),
                provider="gemini",
                component="llm",
                sku="g",
                unit="input_token",
                quantity=Decimal("1000"),
                unit_price_usd=Decimal("0.000001"),
                amount=Decimal("0.001"),
                currency="USD",
                amount_usd=Decimal("0.001"),
                source="metered",
                status="final",
                provider_ref="c-sum-2",
            ),
        ]
    )
    await db_session.commit()

    expected = float(
        await db_session.scalar(
            select(func.coalesce(func.sum(UsageCost.amount_usd), 0)).where(
                UsageCost.occurred_at >= now - timedelta(hours=24)
            )
        )
        or 0
    )
    res = await get_costs(db_session, "24h")
    assert res.actual_usd == pytest.approx(round(expected, 4))
    assert res.by_source.provider_reported >= 0.015
    assert res.by_source.metered >= 0.001


@pytest.mark.asyncio
async def test_reconciliation_variance_math(db_session):
    org = Organization(id=uuid4(), name="Clinic C2", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    now = datetime.now(UTC)
    m = now.date().replace(day=1)
    month_start_dt = datetime(m.year, m.month, 1, tzinfo=UTC)
    existing_gemini = float(
        await db_session.scalar(
            select(func.coalesce(func.sum(UsageCost.amount_usd), 0)).where(
                UsageCost.provider == "gemini", UsageCost.occurred_at >= month_start_dt
            )
        )
        or 0
    )
    db_session.add(
        UsageCost(
            org_id=org.id,
            occurred_at=now,
            provider="gemini",
            component="llm",
            sku="g",
            unit="input_token",
            quantity=Decimal("100"),
            amount_usd=Decimal("1.08"),
            source="metered",
            status="final",
            provider_ref=f"rec-{uuid4()}",
        )
    )
    db_session.add(
        ProviderStatement(
            provider="gemini",
            period_month=m,
            amount=Decimal("1.00"),
            currency="USD",
            amount_usd=Decimal("1.00"),
            source="manual",
        )
    )
    await db_session.commit()

    rows = await get_statements_comparison(db_session, months=1)
    row = next(r for r in rows if r.provider == "gemini" and r.period_month == m)
    expected_ledger = round(existing_gemini + 1.08, 4)
    assert row.ledger_usd == pytest.approx(expected_ledger)
    assert row.variance_usd == pytest.approx(round(expected_ledger - 1.00, 4))
    assert row.variance_pct == pytest.approx(round((expected_ledger - 1.00) / 1.00 * 100, 2))


@pytest.mark.asyncio
async def test_reprice_skips_provider_reported(db_session):
    actor = User(id=uuid4(), email="ad@example.com", full_name="Ad", is_active=True, is_platform_admin=True)
    db_session.add(actor)
    now = datetime.now(UTC)
    db_session.add(
        ProviderPrice(
            provider="twilio",
            sku="voice_call",
            unit="minute",
            unit_price_usd=Decimal("0.99"),
            tier="paid",
            effective_from=now - timedelta(days=1),
        )
    )
    rep = UsageCost(
        occurred_at=now,
        provider="twilio",
        component="telephony",
        sku="voice_call",
        unit="minute",
        quantity=Decimal("1"),
        amount_usd=Decimal("0.01"),
        source="provider_reported",
        status="final",
        provider_ref="skip-pr-1",
    )
    db_session.add(rep)
    await db_session.commit()

    res = await reprice_usage_costs(
        db_session, start_at=now - timedelta(hours=1), end_at=now + timedelta(hours=1), actor=actor, reason="Test skip"
    )
    assert res["repriced"] == 0
    await db_session.refresh(rep)
    assert float(rep.amount_usd) == pytest.approx(0.01)


def test_non_admin_gets_403_on_every_new_route():
    non_admin = User(
        id=uuid4(), email="doc@example.com", full_name="Doc", role="doctor", is_active=True, is_platform_admin=False
    )
    app.dependency_overrides[get_current_user] = lambda: non_admin
    try:
        client = TestClient(app)
        for path in ("/api/v1/admin/costs/prices", "/api/v1/admin/costs/statements", f"/api/v1/admin/inbox/{uuid4()}"):
            assert client.get(path).status_code == status.HTTP_403_FORBIDDEN
        for path, body in (
            (
                "/api/v1/admin/costs/prices",
                {
                    "provider": "gemini",
                    "sku": "x",
                    "unit": "input_token",
                    "unit_price_usd": 0.1,
                    "effective_from": datetime.now(UTC).isoformat(),
                    "reason": "test",
                },
            ),
            (
                "/api/v1/admin/costs/reprice",
                {"start_at": datetime.now(UTC).isoformat(), "end_at": datetime.now(UTC).isoformat(), "reason": "test"},
            ),
            (
                "/api/v1/admin/costs/statements",
                {
                    "provider": "gemini",
                    "period_month": "2026-12-01",
                    "amount": 1.0,
                    "currency": "USD",
                    "amount_usd": 1.0,
                    "reason": "test",
                },
            ),
            ("/api/v1/admin/costs/sync", {"reason": "test"}),
            (f"/api/v1/admin/inbox/{uuid4()}/messages", {"body": "hi", "internal": False}),
            ("/api/v1/admin/inbox/bulk", {"ids": [str(uuid4())], "status": "resolved", "reason": "test"}),
        ):
            assert client.post(path, json=body).status_code == status.HTTP_403_FORBIDDEN
    finally:
        app.dependency_overrides.pop(get_current_user, None)
