from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.call import Call
from app.models.organization import Organization
from app.services.voice.lifecycle import end_call_lifecycle
from app.services.voice.observability.telemetry import VoiceTelemetry


def test_each_quality_event_type_is_recorded_once():
    tel = VoiceTelemetry()
    events = [
        "low_stt_confidence",
        "false_interruption",
        "repeat_request",
        "tool_error",
        "model_fallback",
        "long_silence",
    ]
    for ev in events:
        tel.record_quality_event(ev, {"sample": True})
        tel.record_quality_event(ev, {"sample": True})
    recorded = [e["type"] for e in tel.payload()["quality_events"]]
    assert recorded == events


@pytest.mark.asyncio
async def test_language_persisted_and_restricted_to_offered_set(db_session, monkeypatch):
    org = Organization(id=uuid4(), name="Clinic Lang", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    call = Call(id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=datetime.now(UTC))
    db_session.add_all([org, call])
    await db_session.commit()

    class _Ctx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr("app.services.voice.lifecycle.AsyncSessionLocal", lambda: _Ctx())

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr("app.services.voice.lifecycle.settle_call_usage", noop)
    monkeypatch.setattr("app.services.voice.lifecycle.finalize_call_transcript", noop)
    monkeypatch.setattr("app.services.voice.lifecycle._persist_call_diagnostics", noop)

    await end_call_lifecycle(call.id, 30, language="hi")
    await db_session.refresh(call)
    assert call.language == "hi"

    await end_call_lifecycle(call.id, 30, language="fr")
    await db_session.refresh(call)
    assert call.language == "hi"
