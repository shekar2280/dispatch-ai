from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models.call import Call
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.services.admin.costs import get_costs


@pytest.mark.asyncio
async def test_migration_applies_and_feedback_statuses_migrated(db):
    migrations_dir = Path(__file__).resolve().parents[4] / "supabase" / "migrations"
    sql_files = sorted(migrations_dir.glob("*.sql"))
    assert sql_files
    content = "\n".join(p.read_text(encoding="utf-8") for p in sql_files)
    assert "provider_prices" in content
    assert "usage_costs" in content
    assert "provider_statements" in content
    assert "feedback_messages" in content
    res = await db.execute(
        text(
            "select table_name from information_schema.tables where table_schema='public' and table_name in ('provider_prices','usage_costs','provider_statements','feedback_messages')"
        )
    )
    assert len(res.all()) == 4


@pytest.mark.asyncio
async def test_usage_costs_unique_constraint(db):
    now = datetime.now(UTC)
    db.add(
        UsageCost(
            occurred_at=now,
            provider="deepgram",
            component="stt",
            sku="nova-3",
            unit="audio_second",
            quantity=Decimal("10"),
            source="provider_reported",
            status="final",
            provider_ref="int-uq-1",
        )
    )
    await db.flush()
    db.add(
        UsageCost(
            occurred_at=now,
            provider="deepgram",
            component="stt",
            sku="nova-3",
            unit="audio_second",
            quantity=Decimal("10"),
            source="provider_reported",
            status="final",
            provider_ref="int-uq-1",
        )
    )
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


@pytest.mark.asyncio
async def test_costs_endpoint_on_seeded_data(db):
    org = Organization(id=uuid4(), name="Int Org", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db.add(org)
    await db.flush()
    call = Call(id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=datetime.now(UTC), cost_status="final")
    db.add(call)
    await db.flush()
    db.add(
        UsageCost(
            call_id=call.id,
            org_id=org.id,
            occurred_at=datetime.now(UTC),
            provider="gemini",
            component="llm",
            sku="gemini-3.5-flash-lite",
            unit="input_token",
            quantity=Decimal("1000"),
            amount_usd=Decimal("0.001"),
            source="metered",
            status="final",
            provider_ref=f"int-{uuid4()}",
        )
    )
    await db.flush()
    res = await get_costs(db, "24h")
    assert res.actual_usd >= 0.001
    await db.rollback()
