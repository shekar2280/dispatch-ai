from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.voice.handlers.clinic_tool_handler import _confirm_booking
from app.services.voice.language.localization import phrase
from app.services.voice.providers.router import DEGRADED_ROUTE, ProviderRoute, provider_router
from app.services.voice.session.confirmation import ConfirmationGate
from app.services.voice.session.prompts import get_system_prompt
from app.services.voice.session.tools import ClinicVoiceAgent


@pytest.mark.asyncio
async def test_english_voice_turn_booking_flow():
    org_id = uuid4()
    call_id = uuid4()
    doctor_id = uuid4()

    db = AsyncMock()
    db.execute.return_value = MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))))
    org_obj = MagicMock()
    org_obj.timezone = "Asia/Kolkata"
    org_obj.consultation_fee = 500
    org_obj.name = "City Health Clinic"
    org_obj.address = "123 Medical Center"
    org_obj.voice_settings = {}

    gate = ConfirmationGate()
    target_date = (datetime.now().date() + timedelta(days=2)).isoformat()
    proposal = {
        "first_name": "Ravi",
        "last_name": "Kumar",
        "slot_date": target_date,
        "slot_time": "10:30 AM",
        "doctor_name": "Dr. Sarah",
        "booking_mode": "appointment",
    }

    gate.observe("turn-1", "I would like an appointment with Dr. Sarah on Friday morning")
    gate.propose(proposal)
    assert gate.permits(proposal) is False

    readback_text = f"I have Ravi Kumar with Dr. Sarah on {target_date} at 10:30 AM. Shall I confirm that?"
    gate.readback("turn-2", readback_text, interrupted=False)

    gate.observe("turn-3", "Yes, that works, please confirm it.")
    assert gate.permits(proposal) is True

    fake_appt = SimpleNamespace(id=uuid4())
    doctor = SimpleNamespace(id=doctor_id, full_name="Dr. Sarah")
    with (
        patch(
            "app.services.voice.handlers.clinic_tool_handler.book_voice_appointment",
            new_callable=AsyncMock,
            return_value=fake_appt,
        ),
        patch(
            "app.services.voice.handlers.clinic_tool_handler._select_doctor",
            new_callable=AsyncMock,
            return_value=doctor,
        ),
    ):
        booking_args = {
            "first_name": "Ravi",
            "last_name": "Kumar",
            "slot_date": target_date,
            "slot_time": "10:30 AM",
            "doctor_name": "Dr. Sarah",
            "chief_complaint": "General consultation",
        }

        result = await _confirm_booking(
            booking_args,
            db,
            org_id,
            org_obj,
            "+919876543210",
            call_id,
        )

        assert result["status"] == "confirmed"
        assert result["patient_name"] == "Ravi Kumar"
        assert result["time"] == "10:30 AM"


def test_telugu_voice_turn_clock_time_normalization():
    prompt = get_system_prompt(
        clinic_name="శ్రీ క్లినిక్",
        tz_name="Asia/Kolkata",
        caller_name="రాజేష్",
        caller_phone="+919876543210",
        closure_notice=None,
        language="te",
    )

    assert "Write out every number, date, and clock time as spoken words in Telugu" in prompt
    assert "Never use digits, English numbers, or English AM or PM" in prompt

    gate = ConfirmationGate()
    target_date = (datetime.now().date() + timedelta(days=1)).isoformat()
    proposal = {
        "first_name": "Rajesh",
        "last_name": "Venkatesh",
        "slot_date": target_date,
        "slot_time": "6:00 PM",
        "doctor_name": "Dr. Ramesh",
        "booking_mode": "appointment",
    }
    gate.propose(proposal)

    spoken_readback = f"డాక్టర్ రమేష్‌తో {target_date} రోజున 6:00 PM సమయానికి Rajesh Venkatesh అపాయింట్‌మెంట్ కన్ఫర్మ్ చేయమంటారా?"
    gate.readback("turn-1", spoken_readback, interrupted=False)

    gate.observe("turn-2", "అవును")
    assert gate.permits(proposal) is True


def test_greeting_is_configured_interruptible_and_barge_in_cancels_proposal():
    gate = ConfirmationGate()
    proposal = {
        "first_name": "Ananya",
        "last_name": "Roy",
        "slot_date": "2026-11-20",
        "slot_time": "02:00 PM",
        "doctor_name": "Dr. Sarah",
        "booking_mode": "appointment",
    }
    gate.propose(proposal)

    gate.readback("turn-1", "Shall I book Ananya Roy for 2:00 PM on November 20 with Dr. Sarah?", interrupted=True)
    gate.observe("turn-2", "Yes, sure.")
    assert gate.permits(proposal) is False

    gate.readback("turn-3", "Shall I book Ananya Roy for 2:00 PM on November 20 with Dr. Sarah?", interrupted=False)
    gate.observe("turn-4", "Yes, sure.")
    assert gate.permits(proposal) is True


@pytest.mark.asyncio
async def test_provider_budget_refusal_triggers_fallback_or_graceful_recovery():
    from livekit.agents import llm
    from livekit.agents.voice import Agent

    agent = ClinicVoiceAgent("Clinic receptionist", uuid4(), "+919876543210")
    context = llm.ChatContext()
    context.add_message(role="user", content="What are clinic hours?")

    with (
        patch(
            "app.services.voice.providers.budget.reserve_llm",
            new_callable=AsyncMock,
            side_effect=HTTPException(429, "Rate limit exceeded"),
        ),
        patch.object(provider_router, "select_route", return_value=DEGRADED_ROUTE),
        patch.object(provider_router, "next_route", return_value=None),
    ):
        replies = [chunk async for chunk in agent.llm_node(context, [], None)]
        assert len(replies) == 1
        assert replies[0] == phrase("busy", "en")
        assert agent.workflow.service_unavailable is True

    fallback_agent = ClinicVoiceAgent("Clinic receptionist", uuid4(), "+919876543210")
    primary_route = ProviderRoute(
        provider="groq", model="openai/gpt-oss-120b", api_key="test-groq-key", is_fallback=False, degraded=False
    )
    fallback_route = ProviderRoute(
        provider="gemini", model="gemini-3.1-flash-lite", api_key="test-gemini-key", is_fallback=True, degraded=False
    )

    async def mock_llm_stream(*args, **kwargs):
        yield "Our clinic is open from 9 AM to 6 PM."

    call_count = 0

    async def mock_reserve_llm(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise HTTPException(429, "Primary rate limit exceeded")
        return SimpleNamespace(key="test-res", units=100, settled=False, window_start=None)

    with (
        patch("app.services.voice.providers.budget.reserve_llm", side_effect=mock_reserve_llm),
        patch.object(provider_router, "select_route", return_value=primary_route),
        patch.object(provider_router, "next_route", return_value=fallback_route),
        patch("app.services.voice.providers.circuit_breaker.circuit_breaker.record_failure") as mock_record_failure,
        patch.object(Agent.default, "llm_node", mock_llm_stream),
    ):
        replies = [chunk async for chunk in fallback_agent.llm_node(context, [], None)]
        assert mock_record_failure.called
        assert (fallback_agent.provider, fallback_agent.model) == ("gemini", "gemini-3.1-flash-lite")
        assert replies == ["Our clinic is open from 9 AM to 6 PM."]


@pytest.mark.asyncio
async def test_tool_database_failure_prevents_false_success():
    org_id = uuid4()
    call_id = uuid4()
    db = AsyncMock()
    db.execute.return_value = MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))))

    org_obj = MagicMock()
    org_obj.timezone = "Asia/Kolkata"
    org_obj.consultation_fee = 500
    org_obj.name = "Test Clinic"
    org_obj.address = "123 Medical Center"
    org_obj.voice_settings = {}

    with (
        patch(
            "app.services.voice.handlers.clinic_tool_handler.book_voice_appointment",
            new_callable=AsyncMock,
            side_effect=RuntimeError("Database connection lost"),
        ),
        patch(
            "app.services.voice.handlers.clinic_tool_handler._select_doctor",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        target_date = (datetime.now().date() + timedelta(days=2)).isoformat()
        args = {
            "first_name": "Sneha",
            "last_name": "Patel",
            "slot_date": target_date,
            "slot_time": "11:00 AM",
            "doctor_name": "Dr. Sarah",
            "chief_complaint": "Consultation",
        }

        result = await _confirm_booking(args, db, org_id, org_obj, "+919876543210", call_id)
        assert result["status"] == "error"
        assert "Database connection lost" in result["message"]
