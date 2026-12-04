"""Latency guards for voice tools: progress cues repeat while waiting, slow reads
return a graceful busy result, and write tools are never cancelled mid-flight."""

import asyncio
import json

import pytest

from app.services.voice.session import filler as tools  # legacy alias — filler module


class _FakeSession:
    def __init__(self):
        self.said: list[str] = []

    def say(self, text, **_kwargs):
        self.said.append(text)
        return None


class _FakeAgent:
    def __init__(self, language="te"):
        self.session = _FakeSession()
        self.language = language


@pytest.fixture
def fast_timers(monkeypatch):
    monkeypatch.setattr(tools, "FILLER_FIRST_DELAY_SECONDS", 0.01)
    monkeypatch.setattr(tools, "FILLER_REPEAT_SECONDS", 0.01)


async def test_progress_cue_repeats_while_tool_is_slow(fast_timers):
    @tools.with_delayed_voice_filler("search_doctor_slots", read_only=True)
    async def slow(agent):
        await asyncio.sleep(0.2)
        return {"ok": True}

    agent = _FakeAgent()
    result = await slow(agent)

    assert result == {"ok": True}
    assert len(agent.session.said) >= 2, "filler should repeat during a long wait"
    assert all(text.strip() for text in agent.session.said)


async def test_no_cue_when_tool_is_fast(monkeypatch):
    monkeypatch.setattr(tools, "FILLER_FIRST_DELAY_SECONDS", 0.5)

    @tools.with_delayed_voice_filler("lookup_clinic_faq", read_only=True)
    async def fast(agent):
        return "answer"

    agent = _FakeAgent()
    assert await fast(agent) == "answer"
    assert agent.session.said == []


async def test_slow_read_tool_returns_busy_result(fast_timers, monkeypatch):
    monkeypatch.setattr(tools, "SLOW_READ_TOOL_TIMEOUT_SECONDS", 0.05)
    cancelled = asyncio.Event()

    @tools.with_delayed_voice_filler("search_doctor_slots", read_only=True)
    async def never_finishes(agent):
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    result = json.loads(await never_finishes(_FakeAgent()))

    assert result["status"] == "busy"
    assert result["tool"] == "search_doctor_slots"
    assert "Do not invent slots" in result["message"]
    assert cancelled.is_set()


async def test_write_tool_is_not_cancelled_by_read_deadline(fast_timers, monkeypatch):
    monkeypatch.setattr(tools, "SLOW_READ_TOOL_TIMEOUT_SECONDS", 0.01)
    finished = asyncio.Event()

    @tools.with_delayed_voice_filler("confirm_appointment_booking")
    async def commit(agent):
        await asyncio.sleep(0.1)
        finished.set()
        return "booked"

    assert await commit(_FakeAgent()) == "booked"
    assert finished.is_set(), "a commit must run to completion"
