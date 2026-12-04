import json
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.services.voice.session.tools import ClinicVoiceAgent
from app.services.voice.workflow.closing import asks_anything_else
from app.services.voice.workflow.names import is_placeholder_name, names_match
from app.services.voice.workflow.recovery import RecoveryContext, build_recovery_greeting
from app.services.voice.workflow.router import classify_existing_choice
from app.services.voice.workflow.spoken import (
    ask_new_time_reply,
    ask_patient_name_reply,
    existing_appointment_reply,
    keep_existing_reply,
    resume_ask_name_reply,
)
from app.services.voice.workflow.state import WorkflowStage


def _make_agent(language: str = "en", caller_phone: str = "+919876543210") -> ClinicVoiceAgent:
    agent = ClinicVoiceAgent(
        system_prompt="test",
        org_id=uuid4(),
        caller_phone=caller_phone,
        language=language,
    )
    agent.call_session_id = uuid4()
    agent.clinic_tz = "Asia/Kolkata"
    agent.clinic_name = "Care Clinic"
    return agent


def _mock_session_cm():
    db = AsyncMock()
    db.scalar = AsyncMock(return_value=SimpleNamespace(org_id=None, ended_at=None, patient_id=None))
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=db)
    cm.__aexit__ = AsyncMock(return_value=False)
    return db, cm


def _user_ctx(text: str):
    item = SimpleNamespace(role="user", text_content=text)
    return SimpleNamespace(
        items=[item],
        to_dict=lambda: {},
        copy=lambda: SimpleNamespace(truncate=lambda **kw: SimpleNamespace(items=[item], to_dict=lambda: {})),
    )


async def _collect_reply(agent: ClinicVoiceAgent, text: str) -> str:
    chunks = []
    async for chunk in agent._llm_node_impl(_user_ctx(text), [], None):
        if isinstance(chunk, str):
            chunks.append(chunk)
    return "".join(chunks)


@pytest.mark.parametrize(
    "first, last, expected",
    [
        ("Unknown", "Unknown", True),
        ("Caller", "X", True),
        ("Patient", "Patient", True),
        ("Sir", "Madam", True),
        ("Me", "Myself", True),
        ("Rohan", "Joshi", False),
        ("Li", "Na", False),
    ],
)
def test_is_placeholder_name(first, last, expected):
    assert is_placeholder_name(first, last) is expected


@pytest.mark.asyncio
async def test_prepare_appointment_booking_rejects_placeholder_name():
    agent = _make_agent()
    res = json.loads(
        await agent.prepare_appointment_booking(
            first_name="Unknown",
            last_name="Unknown",
            slot_date="2026-12-03",
            slot_time="10:00 AM",
        )
    )
    assert res["status"] == "name_required"
    assert agent.confirmation.proposal is None


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["en", "hi"])
async def test_slot_selection_asks_name_even_if_caller_name_was_set(lang):
    agent = _make_agent(language=lang)
    agent.workflow.caller_name = "Rohan Joshi"
    agent.outcome_tracker["caller_name"] = "Rohan Joshi"
    agent.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    agent.workflow.last_slot_search = {
        "date": tomorrow,
        "doctor": "Dr. Rao",
        "offers": [{"time": "10:00 AM", "label": "10:00 AM"}],
    }
    reply = await _collect_reply(agent, "10 AM")
    assert reply == ask_patient_name_reply(lang)
    assert agent.workflow.stage == WorkflowStage.BOOKING_DETAILS


@pytest.mark.asyncio
async def test_mark_booking_confirmed_clears_booking_patient_name():
    agent = _make_agent()
    agent.workflow.booking_patient_name = "Rohan Joshi"
    agent._mark_booking_confirmed(
        patient_name="Rohan Joshi",
        slot_date="2026-12-03",
        slot_time="10:00 AM",
        doctor_name="Dr. Rao",
        chief_complaint="Fever",
        booking_mode="appointment",
        appointment_id=str(uuid4()),
    )
    assert agent.workflow.booking_patient_name is None
    agent.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
    agent.workflow.last_slot_search = {
        "date": "2026-12-04",
        "doctor": "Dr. Rao",
        "offers": [{"time": "11:00 AM", "label": "11:00 AM"}],
    }
    reply = await _collect_reply(agent, "11 AM")
    assert reply == ask_patient_name_reply("en")


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
async def test_existing_appointment_found_announces_without_proposing(lang):
    agent = _make_agent(language=lang)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    agent.workflow.transition_to(WorkflowStage.BOOKING_DETAILS)
    agent.workflow.selected_slot_time = "11:00 AM"
    agent.workflow.last_slot_search = {"date": tomorrow, "doctor": "Dr. Rao"}

    lookup_result = {
        "status": "found",
        "patient_id": str(uuid4()),
        "patient_name": "Rohan Joshi",
        "appointment_id": str(uuid4()),
        "slot_date": tomorrow,
        "slot_time": "10:00 AM",
        "more_count": 0,
    }
    db, cm = _mock_session_cm()
    db.scalar = AsyncMock(return_value=SimpleNamespace(org_id=agent.org_id, ended_at=None))

    with (
        patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm),
        patch("app.services.voice.session.tools.execute_tool_call", new=AsyncMock(return_value=lookup_result)),
    ):
        reply = await _collect_reply(agent, "Rohan Joshi")

    assert agent.confirmation.proposal is None
    assert agent.workflow.pending_existing_choice is not None
    assert reply == existing_appointment_reply(lookup_result, lang, agent.clinic_tz)


def test_existing_appointment_more_count_included():
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    reply = existing_appointment_reply(
        {
            "patient_name": "Rohan Joshi",
            "slot_date": tomorrow,
            "slot_time": "10:00 AM",
            "more_count": 2,
        },
        "en",
        "Asia/Kolkata",
    )
    assert "and 2 more" in reply


@pytest.mark.asyncio
async def test_different_family_member_books_normally_without_mentioning_others():
    agent = _make_agent(language="en")
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    agent.workflow.transition_to(WorkflowStage.BOOKING_DETAILS)
    agent.workflow.selected_slot_time = "11:00 AM"
    agent.workflow.last_slot_search = {"date": tomorrow, "doctor": "Dr. Rao"}

    db, cm = _mock_session_cm()
    db.scalar = AsyncMock(return_value=SimpleNamespace(org_id=agent.org_id, ended_at=None))

    with (
        patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm),
        patch("app.services.voice.session.tools.execute_tool_call", new=AsyncMock(return_value={"status": "none"})),
    ):
        reply = await _collect_reply(agent, "Priya Joshi")

    assert agent.workflow.pending_existing_choice is None
    assert agent.confirmation.proposal is not None
    assert "Priya Joshi" in reply
    assert "already have an appointment" not in reply


@pytest.mark.asyncio
@pytest.mark.parametrize("lang, utterance", [("en", "book another one"), ("hi", "एक और")])
async def test_existing_choice_another_proposes_and_does_not_recheck(lang, utterance):
    agent = _make_agent(language=lang)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    payload = {
        "first_name": "Rohan",
        "last_name": "Joshi",
        "slot_date": tomorrow,
        "slot_time": "11:00 AM",
        "doctor_name": "Dr. Rao",
        "chief_complaint": "",
        "booking_mode": "appointment",
    }
    agent.workflow.existing_checked_names.append("rohan joshi")
    agent.workflow.pending_existing_choice = {
        "status": "found",
        "patient_id": str(uuid4()),
        "patient_name": "Rohan Joshi",
        "appointment_id": str(uuid4()),
        "slot_date": tomorrow,
        "slot_time": "10:00 AM",
        "more_count": 0,
        "payload": payload,
    }
    reply = await _collect_reply(agent, utterance)
    assert agent.workflow.pending_existing_choice is None
    assert agent.confirmation.proposal == payload
    assert agent.workflow.stage == WorkflowStage.BOOKING_CONFIRMATION
    assert "Rohan Joshi" in reply

    db, cm = _mock_session_cm()
    db.scalar = AsyncMock(return_value=SimpleNamespace(org_id=agent.org_id, ended_at=None))
    exec_mock = AsyncMock()
    with (
        patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm),
        patch("app.services.voice.session.tools.execute_tool_call", new=exec_mock),
    ):
        await agent.prepare_appointment_booking("Rohan", "Joshi", tomorrow, "12:00 PM")
    exec_mock.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("lang, utterance", [("en", "change it"), ("hi", "समय बदल दो"), ("te", "మార్చండి")])
async def test_existing_choice_change_sets_reschedule_and_marks_verified(lang, utterance):
    agent = _make_agent(language=lang)
    patient_id = str(uuid4())
    appt_id = str(uuid4())
    call_obj = SimpleNamespace(org_id=agent.org_id, patient_id=None)
    db, cm = _mock_session_cm()
    db.scalar = AsyncMock(return_value=call_obj)

    agent.workflow.pending_existing_choice = {
        "status": "found",
        "patient_id": patient_id,
        "patient_name": "Rohan Joshi",
        "appointment_id": appt_id,
        "slot_date": "2026-12-03",
        "slot_time": "10:00 AM",
        "more_count": 0,
        "payload": {},
    }
    with patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm):
        reply = await _collect_reply(agent, utterance)

    assert reply == ask_new_time_reply(lang)
    assert agent.workflow.reschedule_target_appointment_id == appt_id
    assert agent.workflow.intent == "reschedule"
    assert agent.workflow.stage == WorkflowStage.SLOT_SELECTION
    assert str(call_obj.patient_id) == patient_id


@pytest.mark.asyncio
@pytest.mark.parametrize("lang, utterance", [("en", "keep it"), ("kn", "ಇರಲಿ")])
async def test_existing_choice_keep_and_following_no_requests_hangup(lang, utterance):
    agent = _make_agent(language=lang)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    details = {
        "status": "found",
        "patient_id": str(uuid4()),
        "patient_name": "Rohan Joshi",
        "appointment_id": str(uuid4()),
        "slot_date": tomorrow,
        "slot_time": "10:00 AM",
        "more_count": 0,
        "payload": {},
    }
    agent.workflow.pending_existing_choice = details
    reply = await _collect_reply(agent, utterance)
    assert reply == keep_existing_reply(details, lang, agent.clinic_tz)
    assert asks_anything_else(reply) is True

    await _collect_reply(agent, "No thanks")
    assert agent.workflow.hangup_requested is True


@pytest.mark.asyncio
async def test_existing_choice_unclear_reasks_once_then_falls_through():
    agent = _make_agent(language="en")
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    details = {
        "status": "found",
        "patient_id": str(uuid4()),
        "patient_name": "Rohan Joshi",
        "appointment_id": str(uuid4()),
        "slot_date": tomorrow,
        "slot_time": "10:00 AM",
        "more_count": 0,
        "payload": {},
    }
    agent.workflow.pending_existing_choice = details
    reply1 = await _collect_reply(agent, "umm what")
    assert reply1 == existing_appointment_reply(details, "en", agent.clinic_tz)
    assert agent.workflow.pending_existing_choice is not None

    with patch("app.services.voice.providers.budget.reserve_llm", side_effect=RuntimeError("budget_stop")):
        with pytest.raises(RuntimeError, match="budget_stop"):
            await _collect_reply(agent, "still unsure")
    assert agent.workflow.pending_existing_choice is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("no, change it", "change"),
        ("reschedule", "change"),
        ("समय बदल दो", "change"),
        ("वेळ बदला", "change"),
        ("সময় বদলান", "change"),
        ("நேரத்தை மாற்று", "change"),
        ("సమయం మార్చండి", "change"),
        ("ಸಮಯ ಬದಲಿಸಿ", "change"),
        ("સમય બદલો", "change"),
        ("book another one", "another"),
        ("एक और बुक करो", "another"),
        ("आणखी एक", "another"),
        ("আরেকটা বুক করুন", "another"),
        ("இன்னொன்று", "another"),
        ("ఇంకొకటి", "another"),
        ("ಇನ್ನೊಂದು", "another"),
        ("બીજી બુક કરો", "another"),
        ("keep it", "keep"),
        ("रहने दो", "keep"),
        ("राहू द्या", "keep"),
        ("থাক", "keep"),
        ("இருக்கட்டும்", "keep"),
        ("ఉంచండి", "keep"),
        ("ಇರಲಿ", "keep"),
        ("રહેવા દો", "keep"),
        ("maybe", None),
    ],
)
def test_classify_existing_choice_all_languages_and_precedence(text, expected):
    assert classify_existing_choice(text) == expected


@pytest.mark.asyncio
async def test_recovery_hides_details_until_matching_name():
    agent = _make_agent(language="en")
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    proposal = {
        "first_name": "Rohan",
        "last_name": "Joshi",
        "slot_date": tomorrow,
        "slot_time": "10:00 AM",
        "doctor_name": "Dr. Rao",
        "booking_mode": "appointment",
    }
    ctx_committed = RecoveryContext(
        original_call_id=str(uuid4()),
        saved_at=0.0,
        caller_name="Rohan Joshi",
        proposal=proposal,
        has_committed_appointment=True,
    )
    greeting = build_recovery_greeting("Care Clinic", ctx_committed, "en")
    assert "confirmed" not in greeting.lower()
    assert "disconnected" in greeting.lower()

    ctx = RecoveryContext(
        original_call_id=str(uuid4()),
        saved_at=0.0,
        caller_name="Rohan Joshi",
        proposal=proposal,
        has_committed_appointment=False,
    )
    agent.recovery_context = ctx
    agent.workflow.transition_to(WorkflowStage.RECOVERY)

    with patch("app.services.voice.workflow.recovery.clear_resume_state", new=AsyncMock()):
        ask_name = await _collect_reply(agent, "yes")
        assert ask_name == resume_ask_name_reply("en")
        assert agent.workflow.awaiting_resume_name is True

        resumed = await _collect_reply(agent, "Rohan Joshy")
        assert "Rohan Joshi" in resumed
        assert agent.confirmation.proposal == proposal

        agent2 = _make_agent(language="en")
        agent2.recovery_context = ctx
        agent2.workflow.transition_to(WorkflowStage.RECOVERY)
        await _collect_reply(agent2, "yes")
        fresh = await _collect_reply(agent2, "Priya Sharma")
        assert "Rohan" not in fresh
        assert "10:00" not in fresh
        assert "fresh" in fresh.lower()


def test_names_match():
    assert names_match("Rohan Joshi", "Rohan Joshy") is True
    assert names_match("Rohan Joshi", "Priya Joshi") is False


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["en", "hi"])
async def test_existing_choice_change_carries_the_agreed_slot(lang):
    from app.services.voice.session.prompts import build_state_summary
    from app.services.voice.workflow.spoken import confirm_move_reply

    agent = _make_agent(language=lang)
    appt_id = str(uuid4())
    call_obj = SimpleNamespace(org_id=agent.org_id, patient_id=None)
    db, cm = _mock_session_cm()
    db.scalar = AsyncMock(return_value=call_obj)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    choice = {
        "status": "found",
        "patient_id": str(uuid4()),
        "patient_name": "Sanjay Sahu",
        "appointment_id": appt_id,
        "slot_date": tomorrow,
        "slot_time": "10:30 AM",
        "more_count": 0,
        "payload": {"first_name": "Sanjay", "last_name": "Sahoo", "slot_date": tomorrow, "slot_time": "6:30 PM"},
    }
    agent.workflow.pending_existing_choice = dict(choice)
    with patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm):
        reply = await _collect_reply(agent, "change it" if lang == "en" else "समय बदल दो")

    expected = confirm_move_reply(choice, {"slot_date": tomorrow, "slot_time": "6:30 PM"}, lang, agent.clinic_tz)
    assert expected and reply == expected
    assert reply != ask_new_time_reply(lang)
    assert agent.workflow.reschedule_target_appointment_id == appt_id
    assert agent.workflow.reschedule_new_slot == {"slot_date": tomorrow, "slot_time": "6:30 PM"}
    summary = build_state_summary(agent.workflow, agent.confirmation, {})
    assert f"reschedule_new_slot={tomorrow} 6:30 PM" in summary


def _agent_with_agreed_move(lang: str = "en"):
    agent = _make_agent(language=lang)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    agent.workflow.reschedule_target_appointment_id = str(uuid4())
    agent.workflow.intent = "reschedule"
    agent.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
    agent.workflow.reschedule_new_slot = {"slot_date": tomorrow, "slot_time": "6:30 PM"}
    return agent, tomorrow


@pytest.mark.asyncio
async def test_yes_to_agreed_move_reschedules_without_asking_again():
    from app.services.voice.workflow.spoken import moved_reply

    agent, tomorrow = _agent_with_agreed_move()
    target = agent.workflow.reschedule_target_appointment_id
    db, cm = _mock_session_cm()
    exec_mock = AsyncMock(return_value={"status": "success"})
    with (
        patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm),
        patch("app.services.voice.session.tools.execute_tool_call", exec_mock),
        patch.object(agent, "_publish_room_tool", AsyncMock()),
    ):
        reply = await _collect_reply(agent, "yes")

    args = exec_mock.await_args.kwargs["arguments"]
    assert exec_mock.await_args.kwargs["tool_name"] == "reschedule_appointment"
    assert args["appointment_id"] == target
    assert (args["new_date"], args["new_time"]) == (tomorrow, "6:30 PM")
    assert reply == moved_reply({"slot_date": tomorrow, "slot_time": "6:30 PM"}, "en", agent.clinic_tz)
    assert agent.workflow.reschedule_new_slot is None
    assert agent.workflow.reschedule_target_appointment_id is None
    assert agent.outcome_tracker["call_outcome"] == "appointment_rescheduled"


@pytest.mark.asyncio
async def test_no_to_agreed_move_asks_for_a_new_time():
    agent, _ = _agent_with_agreed_move()
    exec_mock = AsyncMock()
    with patch("app.services.voice.session.tools.execute_tool_call", exec_mock):
        reply = await _collect_reply(agent, "no")
    assert reply == ask_new_time_reply("en")
    exec_mock.assert_not_awaited()
    assert agent.workflow.reschedule_new_slot is None
    assert agent.workflow.reschedule_target_appointment_id is not None


@pytest.mark.asyncio
async def test_failed_agreed_move_says_so_and_keeps_target():
    from app.services.voice.workflow.spoken import booking_failed_reply

    agent, _ = _agent_with_agreed_move()
    db, cm = _mock_session_cm()
    with (
        patch("app.services.voice.session.tools.AsyncSessionLocal", return_value=cm),
        patch(
            "app.services.voice.session.tools.execute_tool_call",
            AsyncMock(return_value={"status": "error", "message": "slot taken"}),
        ),
    ):
        reply = await _collect_reply(agent, "yes")
    assert reply == booking_failed_reply("en")
    assert agent.workflow.reschedule_target_appointment_id is not None
