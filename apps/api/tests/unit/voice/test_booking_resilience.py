import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from livekit.agents import llm
from livekit.agents.types import FlushSentinel

from app.services.voice.session import tools as tools_module
from app.services.voice.session.tools import ClinicVoiceAgent
from app.services.voice.workflow.spoken import booking_failed_reply, booking_handoff_reply, retry_reply
from app.services.voice.workflow.state import WorkflowStage

BOOKED = {"status": "confirmed", "appointment_id": "appt-1", "patient_name": "Rohan Joshi"}


def _agent(language="en"):
    agent = ClinicVoiceAgent("Apex Clinic", language=language)
    agent.org_id = uuid4()
    agent.call_session_id = uuid4()
    agent.workflow_stage = "booking_confirmation"
    agent.confirmation.propose(
        {
            "first_name": "Rohan",
            "last_name": "Joshi",
            "slot_date": "2026-12-02",
            "slot_time": "6:30 PM",
            "doctor_name": "the doctor",
            "chief_complaint": "",
            "booking_mode": "appointment",
        }
    )
    agent.confirmation.readback("e1", "Just to confirm: Rohan Joshi, today at 6:30 PM. Shall I book it?")
    agent.confirmation.observe("e2", "Yes.")
    return agent


def _db_ctx(agent):
    db = AsyncMock()
    db.scalar = AsyncMock(return_value=SimpleNamespace(org_id=agent.org_id, ended_at=None))
    ctx = AsyncMock()
    ctx.__aenter__.return_value = db
    ctx.__aexit__.return_value = None
    return ctx


async def _reply(agent, execute, appointment_ids=(None,)):
    chat_ctx = llm.ChatContext()
    chat_ctx.items.append(SimpleNamespace(role="user", text_content="Yes."))
    with (
        patch.object(tools_module, "AsyncSessionLocal", return_value=_db_ctx(agent)),
        patch.object(agent, "_call_appointment_id", AsyncMock(side_effect=list(appointment_ids))),
        patch.object(tools_module, "execute_tool_call", execute),
        patch("app.services.voice.providers.budget.reserve_llm", AsyncMock()),
    ):
        return [chunk async for chunk in agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice="auto"))]


def _text(chunks):
    return [c for c in chunks if not isinstance(c, FlushSentinel)]


@pytest.mark.asyncio
async def test_plain_yes_books_instead_of_crashing():
    agent = _agent()
    execute = AsyncMock(return_value=BOOKED)

    chunks = await _reply(agent, execute)

    assert len(chunks) == 1
    assert "booked" in chunks[0]
    assert agent.outcome_tracker["call_outcome"] == "appointment_booked"
    execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_slow_booking_speaks_flushed_filler_before_result():
    agent = _agent()

    async def slow(**_):
        await asyncio.sleep(0.15)
        return BOOKED

    with patch("app.services.voice.session.filler.FILLER_FIRST_DELAY_SECONDS", 0.05):
        chunks = await _reply(agent, AsyncMock(side_effect=slow))

    assert isinstance(chunks[1], FlushSentinel)
    assert chunks[0].strip()
    assert "booked" in chunks[-1]


@pytest.mark.asyncio
async def test_crash_retries_once_with_a_different_filler():
    agent = _agent()
    execute = AsyncMock(side_effect=[RuntimeError("db connection reset"), BOOKED])

    chunks = await _reply(agent, execute, appointment_ids=(None, None))

    text = _text(chunks)
    assert text[0].strip() == retry_reply("en")
    assert "booked" in text[-1]
    assert execute.await_count == 2


@pytest.mark.asyncio
async def test_retry_does_not_double_book_when_first_attempt_committed():
    agent = _agent()
    execute = AsyncMock(side_effect=RuntimeError("timeout after commit"))

    chunks = await _reply(agent, execute, appointment_ids=(None, "appt-9"))

    assert execute.await_count == 1
    assert "booked" in _text(chunks)[-1].lower()
    assert agent.workflow.pending_cancellation_appointment_id == "appt-9"


@pytest.mark.asyncio
async def test_repeated_failure_hands_off_and_flags_call_for_callback():
    agent = _agent()
    execute = AsyncMock(side_effect=RuntimeError("database down"))

    chunks = await _reply(agent, execute, appointment_ids=(None, None))

    assert _text(chunks)[-1] == booking_handoff_reply("en")
    assert agent.outcome_tracker["call_outcome"] == "booking_failed"
    assert "Call back Rohan Joshi" in agent.outcome_tracker["chief_complaint"]
    assert agent.confirmation.proposal is None
    assert execute.await_count == 2


@pytest.mark.asyncio
async def test_slot_taken_is_not_retried():
    agent = _agent()
    execute = AsyncMock(return_value={"status": "error", "message": "409: That slot was just taken."})

    chunks = await _reply(agent, execute)

    assert chunks == [booking_failed_reply("en")]
    assert execute.await_count == 1


@pytest.mark.asyncio
async def test_hindi_booking_crash_recovers_in_hindi():
    agent = _agent(language="hi")
    agent.confirmation.observe("e2", "हाँ")
    execute = AsyncMock(side_effect=[RuntimeError("boom"), BOOKED])

    chat_ctx = llm.ChatContext()
    chat_ctx.items.append(SimpleNamespace(role="user", text_content="हाँ"))
    with (
        patch.object(tools_module, "AsyncSessionLocal", return_value=_db_ctx(agent)),
        patch.object(agent, "_call_appointment_id", AsyncMock(return_value=None)),
        patch.object(tools_module, "execute_tool_call", execute),
        patch("app.services.voice.providers.budget.reserve_llm", AsyncMock()),
    ):
        chunks = [c async for c in agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice="auto"))]

    text = _text(chunks)
    assert text[0].strip() == retry_reply("hi")
    assert "बुक" in text[-1]


@pytest.mark.asyncio
async def test_unexpected_crash_in_reply_is_never_silent():
    agent = _agent()

    async def broken(*_args, **_kwargs):
        raise RuntimeError("unexpected")
        yield

    with patch.object(agent, "_llm_node_impl", broken):
        chunks = [c async for c in agent.llm_node(llm.ChatContext(), [], SimpleNamespace(tool_choice="auto"))]

    assert len(chunks) == 1
    assert "repeat" in chunks[0]


@pytest.mark.asyncio
async def test_caller_talking_over_a_slow_booking_never_double_books():
    agent = _agent()
    release = asyncio.Event()

    async def slow(**_):
        await release.wait()
        return BOOKED

    execute = AsyncMock(side_effect=slow)
    chat_ctx = llm.ChatContext()
    chat_ctx.items.append(SimpleNamespace(role="user", text_content="Yes."))
    with (
        patch.object(tools_module, "AsyncSessionLocal", return_value=_db_ctx(agent)),
        patch.object(agent, "_call_appointment_id", AsyncMock(return_value=None)),
        patch.object(tools_module, "execute_tool_call", execute),
        patch("app.services.voice.providers.budget.reserve_llm", AsyncMock()),
        patch("app.services.voice.session.filler.FILLER_FIRST_DELAY_SECONDS", 0.01),
    ):
        first_turn = agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice="auto"))
        assert (await first_turn.__anext__()).strip()
        await first_turn.aclose()

        agent.confirmation.observe("e3", "Yes yes.")
        again = llm.ChatContext()
        again.items.append(SimpleNamespace(role="user", text_content="Hello? Yes yes."))
        release.set()
        chunks = [c async for c in agent.llm_node(again, [], SimpleNamespace(tool_choice="auto"))]

    assert "booked" in _text(chunks)[-1]
    assert execute.await_count == 1
    assert agent._booking_job is None


def _cancel_agent():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.org_id = uuid4()
    agent.workflow.stage = WorkflowStage.CANCEL_CONFIRMATION
    agent.workflow.pending_cancellation_appointment_id = str(uuid4())
    return agent


async def _say(agent, text):
    chat_ctx = llm.ChatContext()
    chat_ctx.items.append(SimpleNamespace(role="user", text_content=text))
    with patch("app.services.voice.providers.budget.reserve_llm", AsyncMock()):
        return [c async for c in agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice="auto"))]


@pytest.mark.asyncio
async def test_cancel_crash_is_retried():
    agent = _cancel_agent()
    cancel = AsyncMock(side_effect=[RuntimeError("db reset"), '{"status": "cancelled"}'])
    with (
        patch.object(agent, "cancel_appointment", cancel),
        patch.object(agent, "_appointment_is_cancelled", AsyncMock(return_value=False)),
    ):
        chunks = await _say(agent, "Yes")

    text = _text(chunks)
    assert text[0].strip() == retry_reply("en")
    assert "has been cancelled" in text[-1]
    assert cancel.await_count == 2


@pytest.mark.asyncio
async def test_cancel_that_committed_before_crashing_is_not_reported_as_failed():
    agent = _cancel_agent()
    cancel = AsyncMock(side_effect=RuntimeError("timeout after commit"))
    with (
        patch.object(agent, "cancel_appointment", cancel),
        patch.object(agent, "_appointment_is_cancelled", AsyncMock(return_value=True)),
    ):
        chunks = await _say(agent, "Yes")

    assert "has been cancelled" in _text(chunks)[-1]
    assert cancel.await_count == 1


@pytest.mark.asyncio
async def test_cancel_failing_twice_flags_call_for_follow_up():
    agent = _cancel_agent()
    cancel = AsyncMock(return_value='{"status": "error", "message": "db down"}')
    with (
        patch.object(agent, "cancel_appointment", cancel),
        patch.object(agent, "_appointment_is_cancelled", AsyncMock(return_value=False)),
    ):
        chunks = await _say(agent, "Yes")

    assert "could not cancel" in _text(chunks)[-1]
    assert agent.outcome_tracker["call_outcome"] == "cancellation_failed"


@pytest.mark.asyncio
async def test_identity_system_error_is_not_reported_as_unknown_patient():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.workflow_stage = "identity_lookup"
    verify = AsyncMock(side_effect=RuntimeError("db down"))
    with patch.object(agent, "verify_patient_identity", verify):
        chunks = await _say(agent, "Rohan Joshi")

    text = _text(chunks)
    assert "could not locate" not in text[-1]
    assert "trouble" in text[-1]
    assert verify.await_count == 2


@pytest.mark.asyncio
async def test_unknown_patient_is_not_retried():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.workflow_stage = "identity_lookup"
    verify = AsyncMock(return_value='{"verified": false}')
    with patch.object(agent, "verify_patient_identity", verify):
        chunks = await _say(agent, "Rohan Joshi")

    assert "could not locate" in chunks[-1]
    assert verify.await_count == 1


@pytest.mark.asyncio
async def test_slow_faq_speaks_filler_and_never_reads_raw_errors():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.workflow_stage = "intake"

    async def slow(**_):
        await asyncio.sleep(0.1)
        return {"status": "unavailable", "message": "Clinic configuration is unavailable."}

    with (
        patch.object(tools_module, "AsyncSessionLocal", return_value=_db_ctx(agent)),
        patch.object(tools_module, "execute_tool_call", AsyncMock(side_effect=slow)),
        patch("app.services.voice.session.filler.FILLER_FIRST_DELAY_SECONDS", 0.02),
    ):
        chunks = await _say(agent, "What are your hours?")

    assert isinstance(chunks[1], FlushSentinel)
    assert chunks[-1] == tools_module.FAQ_FALLBACK_ANSWER


@pytest.mark.asyncio
async def test_tts_budget_is_settled_to_characters_actually_spoken():
    agent = ClinicVoiceAgent("Apex Clinic")
    reservation = object()
    settle = AsyncMock()

    async def fake_default_tts(_agent, text, _settings):
        async for _ in text:
            pass
        yield b"frame"

    async def words():
        yield "Done. You're booked."

    with (
        patch("app.services.voice.providers.budget.reserve_budget", AsyncMock(return_value=reservation)) as reserve,
        patch("app.services.voice.providers.budget.settle_llm", settle),
        patch.object(tools_module.Agent.default, "tts_node", fake_default_tts),
    ):
        frames = [f async for f in agent.tts_node(words(), None)]

    assert frames == [b"frame"]
    assert reserve.await_args.args[1] == tools_module.TTS_SEGMENT_MAX_CHARS
    settle.assert_awaited_once_with(reservation, len("Done. You're booked."))


@pytest.mark.asyncio
async def test_tts_budget_refusal_ends_call_cleanly_instead_of_crashing():
    agent = ClinicVoiceAgent("Apex Clinic")

    async def words():
        yield "hello"

    with patch(
        "app.services.voice.providers.budget.reserve_budget", AsyncMock(side_effect=RuntimeError("429 exhausted"))
    ):
        frames = [f async for f in agent.tts_node(words(), None)]

    assert frames == []
    assert agent.workflow.service_unavailable is True
    assert agent.workflow.failure_reason == "tts_budget_exhausted"


@pytest.mark.asyncio
async def test_one_backend_failure_keeps_the_call_open():
    agent = _agent()
    await _reply(agent, AsyncMock(side_effect=RuntimeError("database down")), appointment_ids=(None, None))
    assert agent.workflow.consecutive_backend_failures == 1
    assert agent.workflow.service_unavailable is False


@pytest.mark.asyncio
async def test_two_backend_failures_in_a_row_end_the_call_when_no_staff():
    agent = _agent()
    agent.workflow.consecutive_backend_failures = 1
    await _reply(agent, AsyncMock(side_effect=RuntimeError("database down")), appointment_ids=(None, None))
    assert agent.workflow.service_unavailable is True
    assert agent.workflow.failure_reason == "backend_unavailable"


@pytest.mark.asyncio
async def test_backend_success_resets_failure_streak():
    agent = _agent()
    agent.workflow.consecutive_backend_failures = 1
    await agent._record_backend_outcome(True)
    assert agent.workflow.consecutive_backend_failures == 0


@pytest.mark.asyncio
async def test_backend_failure_streak_transfers_when_staff_present():
    agent = _agent()
    agent.workflow.consecutive_backend_failures = 1
    with patch.object(agent, "_transfer_to_staff", AsyncMock(return_value=True)):
        await agent._record_backend_outcome(False)
    assert agent.workflow.service_unavailable is False
