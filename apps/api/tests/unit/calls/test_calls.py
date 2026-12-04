from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.models.call import Call
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.services.billing.voice_quota import allowance_snapshot, settle_call_usage


@pytest.mark.asyncio
async def test_call_quota_charged_once_idempotency(db_session):
    org_id = uuid4()
    call_id = uuid4()

    org = Organization(id=org_id, name="Voice Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=60,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call = Call(
        id=call_id,
        org_id=org_id,
        caller_phone="+919876543210",
        started_at=datetime.now(UTC),
        transcript=[],
    )
    db_session.add_all([org, sub, call])
    await db_session.commit()

    charged_first = await settle_call_usage(db_session, call_id, duration_seconds=120)
    assert charged_first == 120
    await db_session.refresh(sub)
    assert sub.voice_seconds_used == 120

    charged_second = await settle_call_usage(db_session, call_id, duration_seconds=120)
    assert charged_second == 0
    await db_session.refresh(sub)
    assert sub.voice_seconds_used == 120


@pytest.mark.asyncio
async def test_terminate_call_decrements_quota_end_to_end(db_session, monkeypatch):
    from contextlib import asynccontextmanager

    from app.services.voice import lifecycle

    org_id = uuid4()
    call_id = uuid4()
    org = Organization(id=org_id, name="Trial Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=15,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call = Call(
        id=call_id,
        org_id=org_id,
        caller_phone="+919876543210",
        started_at=datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
        transcript=[],
    )
    db_session.add_all([org, sub, call])
    await db_session.commit()

    @asynccontextmanager
    async def _fake_session_scope():
        yield db_session

    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", lambda: _fake_session_scope())

    async def _noop_transcript(*args, **kwargs):
        return None

    monkeypatch.setattr(lifecycle, "finalize_call_transcript", _noop_transcript)

    await lifecycle.terminate_call(call_id, org_id, reason="completed", summary="done")

    await db_session.refresh(sub)
    await db_session.refresh(call)
    assert call.ended_at is not None
    assert call.duration_seconds is not None and call.duration_seconds > 0
    assert call.billed_seconds == 300
    assert sub.voice_seconds_used == call.billed_seconds


@pytest.mark.asyncio
async def test_allowance_snapshot_subtracts_live_call_holds(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Hold Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=10,
        voice_seconds_used=120,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    live_call = Call(
        id=uuid4(),
        org_id=org_id,
        caller_phone="+919876543230",
        started_at=datetime.now(UTC),
        reserved_seconds=300,
        transcript=[],
    )
    db_session.add_all([org, sub, live_call])
    await db_session.commit()

    snapshot = await allowance_snapshot(db_session, org_id)

    assert snapshot["limit_seconds"] == 600
    assert snapshot["used_seconds"] == 120
    assert snapshot["reserved_seconds"] == 300
    assert snapshot["remaining_seconds"] == 180
    assert snapshot["max_call_seconds"] == 180


@pytest.mark.asyncio
async def test_allowance_snapshot_blocks_inactive_subscription_and_never_resets(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Lapsed Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="starter",
        status="past_due",
        voice_minutes=5,
        voice_seconds_used=300,
        period_ends_at=datetime.now(UTC) - timedelta(days=1),
    )
    db_session.add_all([org, sub])
    await db_session.commit()

    snapshot = await allowance_snapshot(db_session, org_id)

    assert snapshot["used_seconds"] == 300
    assert snapshot["remaining_seconds"] == 0
    assert snapshot["max_call_seconds"] == 0
    await db_session.refresh(sub)
    assert sub.voice_seconds_used == 300
