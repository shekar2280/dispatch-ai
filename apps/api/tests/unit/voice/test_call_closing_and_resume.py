import time
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from livekit.agents import llm

from app.services.voice.language.localization import phrase
from app.services.voice.session.tools import ClinicVoiceAgent
from app.services.voice.workflow import recovery
from app.services.voice.workflow.closing import asks_anything_else, is_closing_reply, is_explicit_goodbye
from app.services.voice.workflow.spoken import booked_reply, booking_handoff_reply
from app.services.voice.workflow.state import WorkflowStage

LANGS = ["en", "hi", "mr", "bn", "ta", "te", "kn", "gu"]

DECLINES = {
    "en": ["No.", "No thanks", "Nothing else, thank you!", "That's all", "I'm good, thanks", "nope bye", "not really"],
    "hi": ["नहीं", "नहीं, धन्यवाद", "बस इतना ही", "nahi ji bas", "कुछ नहीं, शुक्रिया"],
    "mr": ["नाही", "नाही, धन्यवाद", "बस, एवढंच", "नको"],
    "bn": ["না", "না, ধন্যবাদ", "আর কিছু না", "ব্যস"],
    "ta": ["இல்லை", "இல்லை, நன்றி", "அவ்வளவுதான்", "வேண்டாம் நன்றி"],
    "te": ["లేదు", "లేదు, ధన్యవాదాలు", "అంతే", "ఏమీ లేదు"],
    "kn": ["ಇಲ್ಲ", "ಇಲ್ಲ, ಧನ್ಯವಾದ", "ಅಷ್ಟೇ", "ಸಾಕು"],
    "gu": ["ના", "ના, આભાર", "બસ", "કંઈ નહીં"],
}

NOT_CLOSING = [
    "No, I want to book for my wife",
    "no wait",
    "no, what time do you close?",
    "okay",
    "Yes",
    "Hello?",
    "Rohan Joshi",
    "thanks, can I also ask about fees",
    "नहीं, कल का समय चाहिए",
    "இல்லை, நாளைக்கு வேண்டும்",
    "",
]


@pytest.mark.parametrize(("lang", "text"), [(lang, text) for lang, texts in DECLINES.items() for text in texts])
def test_declines_in_every_language_close_the_call(lang, text):
    assert is_closing_reply(text)


@pytest.mark.parametrize("text", NOT_CLOSING)
def test_follow_up_requests_never_close_the_call(text):
    assert not is_closing_reply(text)


def test_only_explicit_goodbyes_close_without_an_anything_else_question():
    assert is_explicit_goodbye("bye")
    assert is_explicit_goodbye("Okay, that's all, thank you")
    assert is_explicit_goodbye("अलविदा")
    assert not is_explicit_goodbye("No")
    assert not is_explicit_goodbye("thank you")
    assert not is_explicit_goodbye("ধন্যবাদ")


@pytest.mark.parametrize("lang", LANGS)
def test_every_anything_else_prompt_we_speak_is_detected(lang):
    booked = booked_reply(
        {
            "patient_name": "R",
            "slot_date": (date.today() + timedelta(days=1)).isoformat(),
            "slot_time": "6:30 PM",
            "booking_mode": "appointment",
        },
        lang,
        "Asia/Kolkata",
    )
    assert booked and asks_anything_else(booked)
    assert asks_anything_else(phrase("already_booked", lang, time="6:30 PM", doctor="D"))
    assert asks_anything_else(booking_handoff_reply(lang))
    assert not asks_anything_else(phrase("goodbye", lang))


def test_readback_question_is_not_an_anything_else_question():
    assert not asks_anything_else("Just to confirm: Rohan Joshi, today at 6:30 PM. Shall I book it?")


async def _reply(agent, text):
    chat_ctx = llm.ChatContext()
    chat_ctx.items.append(SimpleNamespace(role="user", text_content=text))
    with patch("app.services.voice.providers.budget.reserve_llm", AsyncMock()):
        return [c async for c in agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice="auto"))]


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", LANGS)
async def test_decline_after_anything_else_says_goodbye_and_requests_hangup(lang):
    agent = ClinicVoiceAgent("Apex Clinic", language=lang)
    agent.workflow.awaiting_anything_else = True

    chunks = await _reply(agent, DECLINES[lang][1])

    assert agent.workflow.hangup_requested is True
    assert agent.workflow.call_completed is True
    assert agent.outcome_tracker["call_outcome"] == "completed"
    expected = phrase("goodbye", lang) if lang != "en" else "Thank you for calling. Have a wonderful day. Goodbye."
    assert chunks == [expected]


@pytest.mark.asyncio
async def test_plain_no_without_anything_else_question_does_not_hang_up():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.workflow.awaiting_anything_else = False
    agent.workflow.stage = WorkflowStage.BOOKING_CONFIRMATION
    agent.confirmation.propose({"first_name": "R", "last_name": "J", "slot_date": "2026-12-03", "slot_time": "6 PM"})

    await _reply(agent, "No")

    assert agent.workflow.hangup_requested is False


@pytest.mark.asyncio
async def test_booking_outcome_is_kept_when_caller_says_goodbye():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.outcome_tracker["call_outcome"] = "appointment_booked"
    agent.workflow.awaiting_anything_else = True

    await _reply(agent, "no thanks bye")

    assert agent.outcome_tracker["call_outcome"] == "appointment_booked"
    assert agent.workflow.hangup_requested is True


@pytest.mark.asyncio
async def test_goodbye_waits_while_a_booking_is_still_saving():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.workflow.awaiting_anything_else = True
    agent._booking_job = {"proposal": {}, "prior": None, "attempt": 0, "task": None, "deadline": 0.0}

    assert agent._is_closing_turn("no thanks") is False


def test_interrupted_goodbye_reopens_the_call():
    agent = ClinicVoiceAgent("Apex Clinic")
    agent._request_hangup()
    agent._cancel_hangup()
    assert agent.workflow.hangup_requested is False
    assert agent.workflow.call_completed is False


class FakeRedis:
    def __init__(self):
        self.store = {}
        self.ttl = {}

    async def set(self, key, value, ex=None):
        self.store[key] = value
        self.ttl[key] = ex

    async def get(self, key):
        return self.store.get(key)

    async def delete(self, key):
        self.store.pop(key, None)


def _mid_booking_agent():
    agent = ClinicVoiceAgent("Apex Clinic", language="hi")
    agent.org_id = uuid4()
    agent.call_session_id = uuid4()
    agent.workflow.caller_name = "Rohan Joshi"
    agent.workflow.target_date = "2026-12-03"
    agent.workflow.target_time = "6:30 PM"
    agent.confirmation.propose(
        {
            "first_name": "Rohan",
            "last_name": "Joshi",
            "slot_date": "2026-12-03",
            "slot_time": "6:30 PM",
            "doctor_name": "",
            "chief_complaint": "",
            "booking_mode": "appointment",
        }
    )
    return agent


@pytest.mark.asyncio
async def test_dropped_call_is_kept_for_30_minutes_without_raw_phone_in_key():
    redis = FakeRedis()
    agent = _mid_booking_agent()
    with patch.object(recovery, "_client", AsyncMock(return_value=redis)):
        await recovery.persist_call_end(agent, agent.org_id, "+919876543215", "caller_disconnected")
        ctx = await recovery.load_recovery_context(agent.org_id, "+919876543215")

    (key,) = redis.store
    assert "9876543215" not in key
    assert redis.ttl[key] == 1800
    assert ctx.proposal["first_name"] == "Rohan"
    assert ctx.language == "hi"


@pytest.mark.asyncio
async def test_completed_call_clears_resume_state():
    redis = FakeRedis()
    agent = _mid_booking_agent()
    with patch.object(recovery, "_client", AsyncMock(return_value=redis)):
        await recovery.persist_call_end(agent, agent.org_id, "+919876543215", "caller_disconnected")
        agent.workflow.call_completed = True
        await recovery.persist_call_end(agent, agent.org_id, "+919876543215", "completed")
    assert redis.store == {}


@pytest.mark.asyncio
async def test_call_with_no_progress_is_not_kept():
    redis = FakeRedis()
    agent = ClinicVoiceAgent("Apex Clinic")
    agent.org_id = uuid4()
    with patch.object(recovery, "_client", AsyncMock(return_value=redis)):
        await recovery.persist_call_end(agent, agent.org_id, "+919876543215", "caller_disconnected")
    assert redis.store == {}


@pytest.mark.asyncio
async def test_expired_or_placeholder_resume_state_is_ignored():
    redis = FakeRedis()
    agent = _mid_booking_agent()
    snapshot = recovery.build_snapshot(agent)
    snapshot["saved_at"] = time.time() - 1801
    with patch.object(recovery, "_client", AsyncMock(return_value=redis)):
        await recovery.save_resume_state(agent.org_id, "+919876543215", snapshot)
        assert await recovery.load_recovery_context(agent.org_id, "+919876543215") is None
        assert await recovery.save_resume_state(agent.org_id, "+1000000000", snapshot) is False


def _recovering_agent(ctx_kwargs, language="en"):
    agent = ClinicVoiceAgent("Apex Clinic", language=language)
    agent.org_id = uuid4()
    agent.caller_phone = "+919876543215"
    agent.clinic_tz = "Asia/Kolkata"
    agent.recovery_context = recovery.RecoveryContext(original_call_id="c1", saved_at=time.time(), **ctx_kwargs)
    agent.workflow.transition_to(WorkflowStage.RECOVERY)
    return agent


@pytest.mark.asyncio
async def test_resume_yes_reads_back_the_unfinished_booking():
    proposal = {
        "first_name": "Rohan",
        "last_name": "Joshi",
        "slot_date": "2026-12-03",
        "slot_time": "6:30 PM",
        "doctor_name": "",
        "chief_complaint": "",
        "booking_mode": "appointment",
    }
    agent = _recovering_agent({"proposal": proposal, "target_date": "2026-12-03"})
    with patch.object(recovery, "_client", AsyncMock(return_value=FakeRedis())):
        ask_chunks = await _reply(agent, "Yes please")
        assert agent.workflow.awaiting_resume_name is True
        assert ask_chunks
        chunks = await _reply(agent, "Rohan Joshi")

    assert "Rohan Joshi" in chunks[-1]
    assert agent.workflow.stage == WorkflowStage.BOOKING_CONFIRMATION
    assert agent.confirmation.proposal == proposal


@pytest.mark.asyncio
async def test_resume_after_booking_was_confirmed_reports_it():
    agent = _recovering_agent(
        {
            "caller_name": "Rohan Joshi",
            "has_committed_appointment": True,
            "appointment_time": "6:30 PM",
            "appointment_id": "a1",
        },
        language="kn",
    )
    with patch.object(recovery, "_client", AsyncMock(return_value=FakeRedis())):
        await _reply(agent, "ಹೌದು")
        chunks = await _reply(agent, "Rohan Joshi")

    assert "6:30 PM" in chunks[-1]
    assert agent.workflow.booking_confirmed is True


@pytest.mark.asyncio
async def test_resume_no_starts_fresh_and_clears_state():
    redis = FakeRedis()
    agent = _recovering_agent({"target_date": "2026-12-03"})
    redis.store[recovery._resume_key(agent.org_id, agent.caller_phone)] = "{}"
    with patch.object(recovery, "_client", AsyncMock(return_value=redis)):
        chunks = await _reply(agent, "No, start fresh")

    assert chunks == [phrase("fresh", "en")]
    assert redis.store == {}
    assert agent.workflow.stage == WorkflowStage.INTAKE


@pytest.mark.asyncio
async def test_resume_words_like_know_are_not_read_as_no():
    agent = _recovering_agent({"has_committed_appointment": True, "appointment_time": "6:30 PM"})
    with patch.object(recovery, "_client", AsyncMock(return_value=FakeRedis())):
        await _reply(agent, "yes I know")

    assert agent.workflow.awaiting_resume_name is True


@pytest.mark.parametrize(
    ("tracker", "spoke", "expected"),
    [
        ("appointment_booked", True, "booking"),
        ("emergency_deflected", True, "emergency"),
        ("transferred_to_staff", True, "transferred"),
        ("booking_failed", True, "other"),
        ("completed", True, "inquiry"),
        ("inquiry", False, None),
        (None, True, None),
    ],
)
def test_agent_outcomes_map_to_call_outcomes(tracker, spoke, expected):
    from app.services.voice.lifecycle import call_outcome_for

    assert call_outcome_for(tracker, spoke) == expected
