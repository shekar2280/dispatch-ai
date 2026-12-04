from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import NAMESPACE_OID, uuid4, uuid5

import pytest
from fastapi import HTTPException as HTTPExceptionT
from httpx import ASGITransport, AsyncClient

from app.core.security import get_current_tenant_org, get_current_user
from app.core.voice_admission import admit_voice_call
from app.main import app
from app.models.call import Call
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.services.billing.voice_quota import settle_call_usage
from app.services.telephony import call_session as call_session_service
from app.services.telephony import tokens as tokens_service
from app.services.voice import lifecycle as lifecycle_service


@pytest.fixture
def auth_org_id():
    org_id = uuid4()
    user = SimpleNamespace(id=uuid4(), org_id=org_id, is_active=True, role="doctor", is_platform_admin=False)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_current_tenant_org] = lambda: org_id
    yield org_id
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_current_tenant_org, None)


def _session_factory(db_session):
    @asynccontextmanager
    async def _scope():
        yield db_session

    return lambda: _scope()


@pytest.mark.asyncio
async def test_legacy_voice_calls_simulator_end_returns_404(auth_org_id):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/voice/calls/call_abc123/simulator-end",
            json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
        )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_non_uuid_call_id_returns_422_and_does_not_kill_active_call(auth_org_id, db_session, monkeypatch):
    org = Organization(id=auth_org_id, name="Clinic A", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=auth_org_id,
        plan="trial",
        status="active",
        voice_minutes=60,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    active_call = Call(
        id=uuid4(),
        org_id=auth_org_id,
        caller_phone="+919876543210",
        started_at=datetime.now(UTC) - timedelta(seconds=15),
        transcript=[],
    )
    db_session.add_all([org, sub, active_call])
    await db_session.commit()

    monkeypatch.setattr(call_session_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle_service, "finalize_call_transcript", AsyncMock(return_value=None))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/calls/call_not_a_uuid/simulator-end",
            json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
        )

    assert resp.status_code == 422
    await db_session.refresh(active_call)
    assert active_call.ended_at is None


@pytest.mark.asyncio
async def test_missing_or_cross_tenant_call_id_returns_404_without_touching_other_calls(
    auth_org_id, db_session, monkeypatch
):
    other_org_id = uuid4()
    org_a = Organization(
        id=auth_org_id, name="Clinic A", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    org_b = Organization(
        id=other_org_id, name="Clinic B", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    call_b_in_org_a = Call(
        id=uuid4(),
        org_id=auth_org_id,
        caller_phone="+919876543211",
        started_at=datetime.now(UTC) - timedelta(seconds=20),
        transcript=[],
    )
    call_in_org_b = Call(
        id=uuid4(),
        org_id=other_org_id,
        caller_phone="+919876543212",
        started_at=datetime.now(UTC) - timedelta(seconds=20),
        transcript=[],
    )
    db_session.add_all([org_a, org_b, call_b_in_org_a, call_in_org_b])
    await db_session.commit()

    monkeypatch.setattr(call_session_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle_service, "finalize_call_transcript", AsyncMock(return_value=None))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing_resp = await client.post(
            f"/api/v1/calls/{uuid4()}/simulator-end",
            json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
        )
        cross_tenant_resp = await client.post(
            f"/api/v1/calls/{call_in_org_b.id}/simulator-end",
            json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
        )

    assert missing_resp.status_code == 404
    assert cross_tenant_resp.status_code == 404
    await db_session.refresh(call_b_in_org_a)
    await db_session.refresh(call_in_org_b)
    assert call_b_in_org_a.ended_at is None
    assert call_in_org_b.ended_at is None


@pytest.mark.asyncio
async def test_already_settled_call_returns_already_settled_true_without_double_billing(
    auth_org_id, db_session, monkeypatch
):
    org = Organization(
        id=auth_org_id, name="Billing Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    sub = Subscription(
        org_id=auth_org_id,
        plan="trial",
        status="active",
        voice_minutes=60,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call_a = Call(
        id=uuid4(),
        org_id=auth_org_id,
        caller_phone="+919876543213",
        started_at=datetime.now(UTC) - timedelta(seconds=42),
        transcript=[],
    )
    db_session.add_all([org, sub, call_a])
    await db_session.commit()

    monkeypatch.setattr(call_session_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle_service, "finalize_call_transcript", AsyncMock(return_value=None))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first_resp = await client.post(
            f"/api/v1/calls/{call_a.id}/simulator-end",
            json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
        )
        assert first_resp.status_code == 200
        first_body = first_resp.json()
        assert first_body["status"] == "recorded"
        assert first_body["call_id"] == str(call_a.id)
        assert first_body["already_settled"] is False

        await db_session.refresh(sub)
        used_after_first = sub.voice_seconds_used
        assert used_after_first > 0

        second_resp = await client.post(
            f"/api/v1/calls/{call_a.id}/simulator-end",
            json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
        )
        assert second_resp.status_code == 200
        second_body = second_resp.json()
        assert second_body["status"] == "recorded"
        assert second_body["call_id"] == str(call_a.id)
        assert second_body["already_settled"] is True

        await db_session.refresh(sub)
        assert sub.voice_seconds_used == used_after_first


@pytest.mark.asyncio
async def test_settle_call_usage_is_atomic_on_ended_at_is_null(db_session):
    org_id = uuid4()
    call_id = uuid4()
    org = Organization(id=org_id, name="Atomic Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=60,
        voice_seconds_used=10,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call = Call(
        id=call_id,
        org_id=org_id,
        caller_phone="+919876543214",
        started_at=datetime.now(UTC) - timedelta(seconds=25),
        transcript=[],
    )
    db_session.add_all([org, sub, call])
    await db_session.commit()

    charged_first = await settle_call_usage(db_session, call_id, 25)
    charged_second = await settle_call_usage(db_session, call_id, 25)

    assert charged_first == 25
    assert charged_second == 0
    await db_session.refresh(sub)
    assert sub.voice_seconds_used == 35


@pytest.mark.asyncio
async def test_call_connecting_ws_broadcast_includes_call_id(db_session, monkeypatch):
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="WS Clinic",
        phone="+919876543200",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
    )
    db_session.add(org)
    await db_session.commit()

    broadcast_mock = AsyncMock()
    monkeypatch.setattr(tokens_service, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(tokens_service.ws_manager, "broadcast_to_org", broadcast_mock)

    with (
        patch("app.core.voice_admission.admit_voice_call", AsyncMock(return_value=120)),
        patch("app.services.clinic.config.get_cached_clinic_context", AsyncMock(return_value={})),
    ):
        resp = await tokens_service.generate_livekit_token(
            phone_number="+919876543215",
            caller_name="Test Caller",
            override_closed=True,
            org_id=str(org_id),
            call_mode="receptionist",
        )

    assert resp.call_id is not None
    broadcast_mock.assert_awaited_once()
    sent_org_id, payload = broadcast_mock.await_args.args
    assert sent_org_id == str(org_id)
    assert payload["event"] == "CALL_CONNECTING"
    assert payload["call_id"] == resp.call_id


@pytest.mark.asyncio
async def test_admit_voice_call_atomic_inserts_call_and_returns_budget(db_session):
    org_id = uuid4()
    call_id = uuid4()
    org = Organization(
        id=org_id, name="Atomic Admission Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=10,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add_all([org, sub])
    await db_session.commit()

    budget = await admit_voice_call(db_session, org_id, call_id, "+919876543215")

    assert budget == 300
    row = await db_session.get(Call, call_id)
    assert row is not None
    assert row.ended_at is None
    assert row.org_id == org_id


@pytest.mark.asyncio
async def test_admit_voice_call_rejects_quota_depleted_with_402(db_session):
    org_id = uuid4()
    org = Organization(
        id=org_id, name="Depleted Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=1,
        voice_seconds_used=60,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add_all([org, sub])
    await db_session.commit()

    with pytest.raises(HTTPExceptionT) as excinfo:
        await admit_voice_call(db_session, org_id, uuid4(), "+919876543216")
    assert excinfo.value.status_code == 402
    assert excinfo.value.headers.get("X-Admission-Reason") == "quota_depleted"


@pytest.mark.asyncio
async def test_admit_voice_call_rejects_org_cap_with_429(db_session, monkeypatch):
    from app.core import voice_admission

    monkeypatch.setattr(voice_admission.settings, "VOICE_MAX_CONCURRENT_CALLS_PER_ORG", 1)
    monkeypatch.setattr(voice_admission.settings, "VOICE_MAX_CONCURRENT_CALLS_GLOBAL", 500)

    org_id = uuid4()
    org = Organization(id=org_id, name="Cap Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=60,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    active_call = Call(
        id=uuid4(),
        org_id=org_id,
        caller_phone="+919876543217",
        started_at=datetime.now(UTC),
        transcript=[],
    )
    db_session.add_all([org, sub, active_call])
    await db_session.commit()

    with pytest.raises(HTTPExceptionT) as excinfo:
        await admit_voice_call(db_session, org_id, uuid4(), "+919876543218")
    assert excinfo.value.status_code == 429
    assert excinfo.value.headers.get("X-Admission-Reason") == "org_capacity_exceeded"


@pytest.mark.asyncio
async def test_settle_call_usage_bills_at_most_the_max_call_when_no_reservation(db_session, monkeypatch):
    from app.services.billing import voice_quota

    monkeypatch.setattr(voice_quota.settings, "VOICE_MAX_CALL_SECONDS", 300)

    org_id = uuid4()
    call_id = uuid4()
    org = Organization(
        id=org_id, name="Runaway Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=600,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call = Call(
        id=call_id,
        org_id=org_id,
        caller_phone="+919876543219",
        started_at=datetime.now(UTC) - timedelta(hours=6),
        transcript=[],
    )
    db_session.add_all([org, sub, call])
    await db_session.commit()

    charged = await settle_call_usage(db_session, call_id, 6 * 3600)

    assert charged == 300
    await db_session.refresh(sub)
    await db_session.refresh(call)
    assert sub.voice_seconds_used == 300
    assert call.duration_seconds == 600
    assert call.billed_seconds == 300


@pytest.mark.asyncio
async def test_settle_call_usage_never_bills_past_the_reservation(db_session):
    org_id = uuid4()
    call_id = uuid4()
    org = Organization(id=org_id, name="Hold Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=10,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call = Call(
        id=call_id,
        org_id=org_id,
        caller_phone="+919876543240",
        started_at=datetime.now(UTC) - timedelta(seconds=140),
        reserved_seconds=90,
        transcript=[],
    )
    db_session.add_all([org, sub, call])
    await db_session.commit()

    charged = await settle_call_usage(db_session, call_id, 140)

    assert charged == 90
    await db_session.refresh(sub)
    assert sub.voice_seconds_used == 90


async def _seed_subscription(db_session, *, voice_minutes, used=0, status="active", period_ends_at=None):
    org_id = uuid4()
    org = Organization(id=org_id, name="Quota Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="starter",
        status=status,
        voice_minutes=voice_minutes,
        voice_seconds_used=used,
        period_ends_at=period_ends_at or datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add_all([org, sub])
    await db_session.commit()
    return org_id, sub


@pytest.mark.asyncio
async def test_concurrent_admissions_share_the_remaining_allowance(db_session):
    org_id, _ = await _seed_subscription(db_session, voice_minutes=6)

    first = await admit_voice_call(db_session, org_id, uuid4(), "+919876543241")
    second = await admit_voice_call(db_session, org_id, uuid4(), "+919876543242")
    with pytest.raises(HTTPExceptionT) as excinfo:
        await admit_voice_call(db_session, org_id, uuid4(), "+919876543243")

    assert first == 300
    assert second == 60
    assert excinfo.value.status_code == 402
    assert excinfo.value.headers.get("X-Admission-Reason") == "quota_depleted"


@pytest.mark.asyncio
async def test_admission_rejects_when_less_than_minimum_call_remains(db_session):
    org_id, _ = await _seed_subscription(db_session, voice_minutes=1, used=45)

    with pytest.raises(HTTPExceptionT) as excinfo:
        await admit_voice_call(db_session, org_id, uuid4(), "+919876543244")

    assert excinfo.value.status_code == 402


@pytest.mark.asyncio
async def test_admission_rejects_inactive_subscription(db_session):
    org_id, _ = await _seed_subscription(db_session, voice_minutes=60, status="cancelled")

    with pytest.raises(HTTPExceptionT) as excinfo:
        await admit_voice_call(db_session, org_id, uuid4(), "+919876543245")

    assert excinfo.value.status_code == 402
    assert excinfo.value.headers.get("X-Admission-Reason") == "subscription_inactive"


@pytest.mark.asyncio
@pytest.mark.parametrize("plan", ["free", "starter", "pro"])
async def test_minutes_are_one_time_and_never_reset(db_session, plan):
    org_id, sub = await _seed_subscription(
        db_session, voice_minutes=15, used=900, period_ends_at=datetime.now(UTC) - timedelta(days=60)
    )
    sub.plan = plan
    await db_session.commit()

    with pytest.raises(HTTPExceptionT) as excinfo:
        await admit_voice_call(db_session, org_id, uuid4(), "+919876543250")

    assert excinfo.value.status_code == 402
    await db_session.refresh(sub)
    assert sub.voice_seconds_used == 900


@pytest.mark.asyncio
async def test_activate_call_requires_an_admitted_reservation(db_session, monkeypatch):
    from app.services.voice import lifecycle

    org_id, _ = await _seed_subscription(db_session, voice_minutes=10)
    admitted_id = uuid4()
    await admit_voice_call(db_session, org_id, admitted_id, "+919876543247")
    unadmitted = Call(id=uuid4(), org_id=org_id, caller_phone="+919876543248", transcript=[])
    db_session.add(unadmitted)
    await db_session.commit()
    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", _session_factory(db_session))

    deadline = await lifecycle.activate_call(admitted_id)
    admitted = await db_session.get(Call, admitted_id)
    started_at = admitted.started_at.replace(tzinfo=UTC) if admitted.started_at.tzinfo is None else admitted.started_at
    assert deadline == started_at + timedelta(seconds=300)
    with pytest.raises(ValueError):
        await lifecycle.activate_call(unadmitted.id)


@pytest.mark.asyncio
async def test_twilio_completed_status_bills_the_call(db_session, monkeypatch):
    from app.services.telephony import twilio

    org_id, sub = await _seed_subscription(db_session, voice_minutes=10)
    call_sid = "CA_billing_test"
    call_id = uuid5(NAMESPACE_OID, call_sid)
    await admit_voice_call(db_session, org_id, call_id, "+919876543249")
    monkeypatch.setattr(twilio.ws_manager, "broadcast_to_org", AsyncMock())

    await twilio.handle_twilio_status(
        CallSid=call_sid,
        CallStatus="completed",
        CallDuration="75",
        session_factory=_session_factory(db_session),
    )

    await db_session.refresh(sub)
    call = await db_session.get(Call, call_id)
    await db_session.refresh(call)
    assert call.ended_at is not None
    assert call.billed_seconds == 75
    assert sub.voice_seconds_used == 75


@pytest.mark.asyncio
async def test_reconcile_stale_db_calls_closes_orphans_and_cleans_livekit_rooms(db_session, monkeypatch):
    from app.services.voice import lifecycle

    org_id = uuid4()
    stale_id = uuid4()
    fresh_id = uuid4()
    org = Organization(id=org_id, name="Sweep Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    sub = Subscription(
        org_id=org_id,
        plan="trial",
        status="active",
        voice_minutes=60,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    stale_call = Call(
        id=stale_id,
        org_id=org_id,
        caller_phone="+919876543220",
        started_at=datetime.now(UTC) - timedelta(seconds=600),
        transcript=[],
    )
    fresh_call = Call(
        id=fresh_id,
        org_id=org_id,
        caller_phone="+919876543221",
        started_at=datetime.now(UTC) - timedelta(seconds=10),
        transcript=[],
    )
    db_session.add_all([org, sub, stale_call, fresh_call])
    await db_session.commit()

    cleanup_mock = AsyncMock()
    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle, "_cleanup_livekit", cleanup_mock)
    monkeypatch.setattr(lifecycle.settings, "VOICE_MAX_CALL_SECONDS", 300)

    reconciled = await lifecycle.reconcile_stale_db_calls()

    assert reconciled == 1
    await db_session.refresh(stale_call)
    await db_session.refresh(fresh_call)
    assert stale_call.ended_at is not None
    assert stale_call.duration_seconds == 300
    assert fresh_call.ended_at is None
    cleanup_mock.assert_awaited_once_with(f"call_{stale_id.hex}")


@pytest.mark.asyncio
async def test_end_simulator_call_cleans_up_livekit_room(db_session, monkeypatch):
    from unittest.mock import MagicMock

    from app.services.telephony import call_session
    from app.services.voice import lifecycle

    auth_org_id = uuid4()
    call_id = uuid4()
    org = Organization(
        id=auth_org_id, name="Room Cleanup Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    sub = Subscription(
        org_id=auth_org_id,
        plan="trial",
        status="active",
        voice_minutes=30,
        voice_seconds_used=0,
        period_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    call = Call(
        id=call_id,
        org_id=auth_org_id,
        caller_phone="+919876543222",
        started_at=datetime.now(UTC) - timedelta(seconds=15),
        transcript=[],
    )
    db_session.add_all([org, sub, call])
    await db_session.commit()

    cleanup_mock = AsyncMock()
    monkeypatch.setattr(call_session, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle, "_cleanup_livekit", cleanup_mock)

    app.dependency_overrides[get_current_tenant_org] = lambda: auth_org_id
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4(), org_id=auth_org_id)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/calls/{call_id}/simulator-end",
                json={"org_id": str(auth_org_id), "call_outcome": "caller_abandoned"},
            )
    finally:
        app.dependency_overrides.pop(get_current_tenant_org, None)
        app.dependency_overrides.pop(get_current_user, None)
    assert resp.status_code == 200
    cleanup_mock.assert_awaited_once_with(f"call_{call_id.hex}")


@pytest.mark.asyncio
async def test_health_liveness_does_not_hit_db_or_redis(monkeypatch):
    import app.core.database as db_mod
    from app.services.infra.redis_cache import redis_service

    def fail_db(*args, **kwargs):
        raise AssertionError("Liveness /health must not query DB")

    async def fail_redis(*args, **kwargs):
        raise AssertionError("Liveness /health must not ping Redis")

    monkeypatch.setattr(db_mod, "AsyncSessionLocal", fail_db)
    monkeypatch.setattr(redis_service, "get_client", fail_redis)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_health_ready_returns_503_when_dependencies_fail(monkeypatch):
    import app.core.database as db_mod
    from app.services.infra.redis_cache import redis_service

    def fail_db(*args, **kwargs):
        raise RuntimeError("db down")

    async def fail_redis(*args, **kwargs):
        raise RuntimeError("redis down")

    monkeypatch.setattr(db_mod, "AsyncSessionLocal", fail_db)
    monkeypatch.setattr(redis_service, "get_client", fail_redis)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"] == {"database": False, "redis": False}


@pytest.mark.asyncio
async def test_voice_session_silence_limit_and_llm_retry_constants():
    from app.services.voice.session import session as voice_session

    assert voice_session.SILENCE_IDLE_TIMEOUT_SECONDS == 15
    assert voice_session.LLM_CONNECT_MAX_RETRY >= 1


@pytest.mark.asyncio
async def test_fatal_provider_error_speaks_notice_and_attempts_transfer():
    import asyncio

    from app.services.voice.session.session import _notify_and_end_on_provider_error

    say_mock = AsyncMock()
    session_mock = SimpleNamespace(say=say_mock)
    agent_mock = SimpleNamespace(_transfer_to_staff=AsyncMock(return_value=False))
    stop_event = asyncio.Event()

    await _notify_and_end_on_provider_error(
        session=session_mock,
        agent=agent_mock,
        stop=stop_event,
        end_reason="provider_unavailable",
    )

    say_mock.assert_awaited_once()
    agent_mock._transfer_to_staff.assert_awaited_once_with("provider_unavailable")
    assert stop_event.is_set()


@pytest.mark.asyncio
async def test_terminate_call_persists_telemetry_and_end_reason(db_session, monkeypatch):
    from app.services.voice import lifecycle

    org_id = uuid4()
    call_id = uuid4()
    db_session.add_all(
        [
            Organization(
                id=org_id, name="Telemetry Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
            ),
            Subscription(
                org_id=org_id,
                plan="free",
                status="active",
                voice_minutes=15,
                voice_seconds_used=0,
                period_ends_at=datetime.now(UTC) + timedelta(days=30),
            ),
            Call(
                id=call_id,
                org_id=org_id,
                caller_phone="+919876543230",
                started_at=datetime.now(UTC) - timedelta(seconds=42),
                reserved_seconds=300,
                transcript=[],
            ),
        ]
    )
    await db_session.commit()
    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle, "finalize_call_transcript", AsyncMock(return_value=None))
    telemetry = {
        "turns": [{"speech_id": "s1", "llm_latency_ms": 420, "total_latency_ms": 980}],
        "llm_requests": [{"model": "gemini-2.5-flash", "latency_ms": 410, "when": datetime.now(UTC)}],
        "quality_events": [],
        "prompt_tokens": 1200,
        "completion_tokens": 80,
    }

    await lifecycle.terminate_call(call_id, org_id, "provider_limit", telemetry=telemetry, outcome="booking")

    call = await db_session.get(Call, call_id)
    await db_session.refresh(call)
    assert call.ended_at is not None
    assert call.end_reason == "provider_limit"
    assert call.telemetry["turns"][0]["total_latency_ms"] == 980
    assert isinstance(call.telemetry["llm_requests"][0]["when"], str)
    assert call.outcome == "booking"


@pytest.mark.asyncio
async def test_agent_end_reason_replaces_browser_reported_reason(db_session, monkeypatch):
    from app.services.voice import lifecycle

    org_id = uuid4()
    call_id = uuid4()
    db_session.add_all(
        [
            Organization(
                id=org_id, name="Simulator Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
            ),
            Subscription(
                org_id=org_id,
                plan="free",
                status="active",
                voice_minutes=15,
                voice_seconds_used=0,
                period_ends_at=datetime.now(UTC) + timedelta(days=30),
            ),
            Call(
                id=call_id,
                org_id=org_id,
                caller_phone="simulator",
                started_at=datetime.now(UTC) - timedelta(seconds=30),
                reserved_seconds=300,
                transcript=[],
            ),
        ]
    )
    await db_session.commit()
    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle, "finalize_call_transcript", AsyncMock(return_value=None))

    await lifecycle.terminate_call(call_id, org_id, "caller_abandoned")
    await lifecycle.terminate_call(call_id, org_id, "tts_failure", telemetry={"turns": [], "quality_events": []})
    await lifecycle.terminate_call(call_id, org_id, "caller_abandoned")

    call = await db_session.get(Call, call_id)
    await db_session.refresh(call)
    assert call.end_reason == "tts_failure"
    assert call.telemetry == {"turns": [], "quality_events": []}


@pytest.mark.asyncio
async def test_reconciled_call_records_allowance_end_reason(db_session, monkeypatch):
    from app.services.voice import lifecycle

    org_id = uuid4()
    call_id = uuid4()
    db_session.add_all(
        [
            Organization(
                id=org_id, name="Window Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
            ),
            Subscription(
                org_id=org_id,
                plan="free",
                status="active",
                voice_minutes=15,
                voice_seconds_used=0,
                period_ends_at=datetime.now(UTC) + timedelta(days=30),
            ),
            Call(
                id=call_id,
                org_id=org_id,
                caller_phone="+919876543231",
                started_at=datetime.now(UTC) - timedelta(seconds=900),
                transcript=[],
            ),
        ]
    )
    await db_session.commit()
    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", _session_factory(db_session))
    monkeypatch.setattr(lifecycle, "_cleanup_livekit", AsyncMock())
    monkeypatch.setattr(lifecycle.settings, "VOICE_MAX_CALL_SECONDS", 300)

    await lifecycle.reconcile_stale_db_calls()

    call = await db_session.get(Call, call_id)
    await db_session.refresh(call)
    assert call.end_reason == "allowance_window_closed"
    assert call.telemetry is None
