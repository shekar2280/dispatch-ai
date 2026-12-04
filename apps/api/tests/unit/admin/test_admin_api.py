from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.security import get_current_user
from app.main import app
from app.models.admin_action import AdminAction
from app.models.call import Call
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.models.user import User
from app.schemas.admin import ClinicActionRequest
from app.services.admin import common
from app.services.admin.calls import get_call_detail, list_calls
from app.services.admin.clinics import apply_clinic_action, clinic_state, setup_checks
from app.services.admin.quality import get_voice_quality

ADMIN_GETS = [
    "/api/v1/admin/command-center",
    "/api/v1/admin/health",
    "/api/v1/admin/calls",
    f"/api/v1/admin/calls/{uuid4()}",
    "/api/v1/admin/clinics",
    "/api/v1/admin/clinics/funnel",
    f"/api/v1/admin/clinics/{uuid4()}",
    "/api/v1/admin/voice-quality",
    "/api/v1/admin/costs",
    "/api/v1/admin/inbox",
    "/api/v1/admin/inbox/unread",
    "/api/v1/admin/audit",
    "/api/v1/admin/data",
    "/api/v1/admin/search?q=clinic",
]
ADMIN_WRITES = [
    ("post", "/api/v1/admin/health/circuits/deepgram/reset", {"reason": "test"}),
    ("post", f"/api/v1/admin/clinics/{uuid4()}/actions", {"action": "grant_minutes", "reason": "x", "minutes": 5}),
    ("patch", f"/api/v1/admin/inbox/{uuid4()}", {"status": "resolved"}),
    ("patch", "/api/v1/admin/subscriptions/adjust-voice-minutes", {"email": "a@b.co", "voice_minutes": 5}),
]


def _user(platform_admin: bool) -> User:
    return User(
        id=uuid4(),
        email="person@example.com",
        full_name="Person",
        role=None if platform_admin else "doctor",
        is_active=True,
        is_platform_admin=platform_admin,
    )


@pytest.fixture
def clinic_user_client():
    app.dependency_overrides[get_current_user] = lambda: _user(False)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_clinic_users_cannot_read_admin_routes(clinic_user_client, path):
    assert clinic_user_client.get(path).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_WRITES)
def test_clinic_users_cannot_write_admin_routes(clinic_user_client, method, path, body):
    response = getattr(clinic_user_client, method)(path, json=body)
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_window_buckets_cover_range_with_previous_period():
    now = datetime(2026, 12, 3, 10, 30, tzinfo=UTC)
    day = common.window("24h", now)
    assert day.bucket == "hour"
    assert len(day.buckets()) == 25
    assert day.end - day.start == day.start - day.prev_start == timedelta(hours=24)
    week = common.window("7d", now)
    assert week.bucket == "day"
    assert week.buckets()[0] == datetime(2026, 11, 26, tzinfo=UTC)
    assert len(week.buckets()) == 8


def _call(**overrides) -> Call:
    values = {
        "id": uuid4(),
        "org_id": uuid4(),
        "caller_phone": "+919876500000",
        "started_at": datetime.now(UTC) - timedelta(minutes=5),
        "ended_at": datetime.now(UTC),
        "duration_seconds": 120,
        "billed_seconds": 120,
        "transcript": [],
    }
    values.update(overrides)
    return Call(**values)


def test_flag_reasons_explain_why_a_call_is_flagged():
    assert common.flag_reasons(_call(end_reason="completed", outcome="booking")) == []
    assert common.flag_reasons(_call(end_reason="tts_failure")) == ["system_failure"]
    assert common.flag_reasons(_call(end_reason="idle_timeout", outcome="other")) == [
        "conversation_issue",
        "task_failed",
    ]
    slow = _call(
        end_reason="completed",
        telemetry={"turns": [{"total_latency_ms": 2500}], "provider_errors": [{"category": "timeout"}]},
    )
    assert common.flag_reasons(slow) == ["slow_turns", "provider_errors"]


def _org(**overrides) -> Organization:
    org_id = uuid4()
    values = {
        "id": org_id,
        "name": "Sunrise Clinic",
        "timezone": "Asia/Kolkata",
        "currency_code": "INR",
        "country_code": "IN",
        "inbound_voice_number": f"+91{org_id.int % 10**10:010d}",
        "weekly_hours": {"1": [["09:00", "17:00"]]},
        "created_at": datetime.now(UTC) - timedelta(days=90),
    }
    values.update(overrides)
    return Organization(**values)


def _sub(org_id, **overrides) -> Subscription:
    values = {
        "org_id": org_id,
        "plan": "free",
        "status": "active",
        "voice_minutes": 15,
        "voice_seconds_used": 0,
        "period_ends_at": datetime.now(UTC) + timedelta(days=30),
    }
    values.update(overrides)
    return Subscription(**values)


def test_setup_checks_name_every_blocker():
    now = datetime.now(UTC)
    org = _org(inbound_voice_number=None, weekly_hours={})
    sub = _sub(org.id, voice_seconds_used=15 * 60, status="past_due")
    expired = SimpleNamespace(expires_at=now - timedelta(days=1))
    checks = {c.key: c for c in setup_checks(org, sub, 0, [expired], now)}
    assert {k for k, c in checks.items() if not c.ok} == {
        "voice_number",
        "weekly_hours",
        "doctor",
        "subscription",
        "minutes",
        "invitations",
    }
    assert checks["invitations"].blocking is False
    healthy = setup_checks(_org(), _sub(org.id), 1, [], now)
    assert all(c.ok for c in healthy)


def test_clinic_state_rules():
    now = datetime.now(UTC)
    org = _org()
    assert clinic_state(org, now - timedelta(days=2), None, now) == "active"
    assert clinic_state(org, now - timedelta(days=10), None, now) == "quiet"
    assert clinic_state(org, now - timedelta(days=45), now - timedelta(days=40), now) == "dormant"
    assert clinic_state(org, now - timedelta(days=45), now - timedelta(days=3), now) == "quiet"
    assert clinic_state(_org(created_at=now - timedelta(days=3)), None, None, now) == "setting_up"
    assert clinic_state(_org(purge_after=now + timedelta(days=5)), now, None, now) == "deleting"


async def _seed(db_session):
    org = _org()
    db_session.add_all([org, _sub(org.id)])
    turns = [
        {"speech_id": f"s{i}", "llm_latency_ms": 300 + i * 10, "total_latency_ms": 800 + i * 100} for i in range(10)
    ]
    calls = [
        _call(
            org_id=org.id,
            outcome="booking",
            end_reason="completed",
            telemetry={
                "turns": turns,
                "llm_requests": [{"provider": "gemini", "model": "flash", "latency_ms": 400, "prompt_tokens": 10}],
            },
        ),
        _call(org_id=org.id, outcome=None, end_reason="stt_failure", duration_seconds=8, billed_seconds=8),
        _call(org_id=org.id, started_at=datetime.now(UTC) - timedelta(days=12), outcome="inquiry"),
    ]
    db_session.add_all(calls)
    await db_session.commit()
    return org, calls


@pytest.mark.asyncio
async def test_list_calls_filters_flagged_and_range(db_session):
    org, calls = await _seed(db_session)

    week = await list_calls(db_session, range_key="7d", org_id=org.id)
    assert week.total == 2
    flagged = await list_calls(db_session, range_key="7d", org_id=org.id, flagged=True)
    assert [row.id for row in flagged.items] == [calls[1].id]
    assert flagged.items[0].flags == ["system_failure"]
    month = await list_calls(db_session, range_key="30d", org_id=org.id)
    assert month.total == 3


@pytest.mark.asyncio
async def test_call_detail_exposes_turn_latencies_and_cost(db_session):
    _, calls = await _seed(db_session)

    detail = await get_call_detail(db_session, calls[0].id)

    assert detail.has_telemetry is True
    assert len(detail.latency_turns) == 10
    assert detail.worst_turn_ms == 1700
    assert detail.llm_requests[0].model == "flash"
    assert detail.latency_targets_ms["total_latency_ms"] == 1100
    assert detail.cost_status == "pending"
    assert detail.cost_lines == []


@pytest.mark.asyncio
async def test_voice_quality_uses_stored_turns(db_session):
    await _seed(db_session)

    quality = await get_voice_quality(db_session, "7d")

    total = quality.stages["total_latency_ms"]
    assert total.samples >= 10
    assert total.p50 is not None and total.p95 is not None
    assert quality.calls_with_telemetry >= 1
    assert any(m.model == "flash" for m in quality.models)
    assert any(r["reason"] == "stt_failure" and r["kind"] == "system" for r in quality.end_reasons)


@pytest.mark.asyncio
async def test_grant_minutes_adds_to_allowance_and_writes_audit(db_session, monkeypatch):
    org, _ = await _seed(db_session)
    actor = _user(True)
    db_session.add(actor)
    await db_session.commit()

    req = ClinicActionRequest(action="grant_minutes", minutes=30, reason="Pilot extension")
    await apply_clinic_action(db_session, org.id, req, actor)

    sub = await db_session.get(Subscription, org.id)
    assert sub.voice_minutes == 45
    entry = (await db_session.scalars(select(AdminAction).where(AdminAction.org_id == org.id))).first()
    assert entry.action == "grant_minutes"
    assert entry.reason == "Pilot extension"
    assert entry.before == {"voice_minutes": 15}
    assert entry.after == {"voice_minutes": 45, "granted": 30}
    assert entry.actor_email == actor.email
