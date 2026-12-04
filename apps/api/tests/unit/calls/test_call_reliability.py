import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.voice.lifecycle import terminate_call
from app.services.voice.session.confirmation import ConfirmationGate
from app.services.voice.session.tools import ClinicVoiceAgent


class MockCall:
    def __init__(self, call_id, org_id, **kwargs):
        self.id = call_id
        self.org_id = org_id
        self.room_name = kwargs.get("room_name", f"room_{call_id}")
        self.provider_call_sid = kwargs.get("provider_call_sid", f"sid_{call_id}")
        self.media_terminated_at = kwargs.get("media_terminated_at")
        self.end_time = kwargs.get("end_time")
        self.end_reason = kwargs.get("end_reason")
        self.provider_started_at = kwargs.get("provider_started_at")
        self.admission_expires_at = kwargs.get("admission_expires_at")
        self.deadline_at = kwargs.get("deadline_at")
        self.call_status = kwargs.get("call_status", "in_progress")
        self.call_outcome = kwargs.get("call_outcome", "in_progress")
        self.duration_seconds = kwargs.get("duration_seconds", 0)
        self.started_at = kwargs.get("started_at", kwargs.get("provider_started_at"))
        self.ended_at = kwargs.get("ended_at", kwargs.get("end_time"))
        self.telemetry_summary = kwargs.get("telemetry_summary", {})
        self.recording_status = kwargs.get("recording_status", "disabled")
        self.recording_storage_path = kwargs.get("recording_storage_path")


class MockAsyncDbSession:
    def __init__(self, calls_map=None):
        self.calls_map = calls_map or {}
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    async def get(self, model, ident):
        return self.calls_map.get(ident)

    async def scalars(self, query):
        items = list(self.calls_map.values())
        res = MagicMock()
        res.all.return_value = items
        return res

    async def scalar(self, query):
        return None

    async def commit(self):
        self.committed = True

    async def refresh(self, obj):
        return obj

    async def execute(self, stmt, *args, **kwargs):
        from sqlalchemy.sql.dml import Update

        from app.models.call import Call as CallModel

        result = MagicMock()
        if isinstance(stmt, Update) and getattr(stmt.table, "name", None) == CallModel.__tablename__:
            values = {c.name: v.value for c, v in stmt._values.items() if hasattr(v, "value")}
            for call in self.calls_map.values():
                if getattr(call, "ended_at", None) is not None:
                    continue
                for key, val in values.items():
                    setattr(call, key, val)
                result.first = MagicMock(return_value=(call.org_id, call.duration_seconds))
                return result
        result.first = MagicMock(return_value=None)
        return result


def test_interruption_barge_in_cancels_proposal():
    gate = ConfirmationGate()
    proposal = {
        "first_name": "David",
        "last_name": "Miller",
        "slot_date": "2026-10-22",
        "slot_time": "03:00 PM",
        "doctor_name": "Dr. Sunita Rao",
        "booking_mode": "appointment",
    }
    gate.propose(proposal)
    gate.readback("turn-1", "Shall I book David Miller with Dr. Sunita on October 22 at 3 PM?", interrupted=True)
    gate.observe("turn-2", "Yes, please.")
    assert gate.permits(proposal) is False

    gate.readback("turn-3", "Shall I book David Miller with Dr. Sunita on October 22 at 3 PM?", interrupted=False)
    gate.observe("turn-4", "Yes, that is correct.")
    assert gate.permits(proposal) is True


@pytest.mark.asyncio
async def test_graceful_call_termination_and_duration_accounting():
    call_id = uuid.uuid4()
    org_id = uuid.uuid4()
    started_at = datetime.now(UTC) - timedelta(seconds=45)

    call = MockCall(
        call_id=call_id,
        org_id=org_id,
        started_at=started_at,
    )
    mock_db = MockAsyncDbSession({call_id: call})

    with (
        patch("app.services.voice.lifecycle.AsyncSessionLocal", return_value=mock_db),
        patch("app.services.voice.lifecycle._cleanup_livekit", new_callable=AsyncMock) as mock_lk,
        patch("app.services.voice.observability.call_logger.finalize_call_transcript", new_callable=AsyncMock),
    ):
        mock_lk.return_value = True
        await terminate_call(call_id, org_id, "caller_hung_up")

        assert call.ended_at is not None
        assert call.duration_seconds >= 44
        assert mock_db.committed is True


@pytest.mark.asyncio
async def test_transient_provider_error_recovery():
    agent = ClinicVoiceAgent(system_prompt="Test Prompt")
    chat_ctx = MagicMock()
    chat_ctx.to_dict.return_value = {"messages": []}

    with patch("livekit.agents.voice.Agent.default.llm_node") as mock_node:

        async def failing_node(*args, **kwargs):
            raise ConnectionResetError("Remote cloud provider reset connection")
            yield "chunk"

        mock_node.side_effect = failing_node
        with patch("app.services.voice.providers.budget.reserve_llm", new_callable=AsyncMock):
            chunks = []
            async for chunk in agent.llm_node(chat_ctx, [], None):
                chunks.append(chunk)

            assert len(chunks) == 1
            assert "Pardon me" in chunks[0]
            assert agent.state["service_unavailable"] is True
