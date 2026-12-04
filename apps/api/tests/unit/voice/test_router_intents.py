import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.voice.workflow.router import match_emergency, match_late_arrival


def test_match_emergency_detects_pediatric_pregnancy_seizure_and_dv_phrases():
    assert match_emergency("my baby is not breathing") is True
    assert match_emergency("she is having a seizure right now") is True
    assert match_emergency("pregnancy complications and pain") is True
    assert match_emergency("experiencing domestic violence") is True
    assert match_emergency("child swallowed cleaner poisoning") is True
    assert match_emergency("I want to book an appointment tomorrow") is False


@pytest.mark.asyncio
async def test_guard_timeout_speaks_closing_notice_before_stopping():
    from app.services.voice.session.session import _speak_and_stop_on_guard_timeout

    say_mock = AsyncMock()
    session_mock = SimpleNamespace(say=say_mock)
    stop_time = asyncio.Event()
    await _speak_and_stop_on_guard_timeout(session_mock, stop_time, "time_limit")
    assert stop_time.is_set()
    assert say_mock.await_count == 1

    stop_idle = asyncio.Event()
    await _speak_and_stop_on_guard_timeout(session_mock, stop_idle, "idle_timeout")
    assert stop_idle.is_set()
    assert say_mock.await_count == 2


def test_match_late_arrival_recognizes_running_late_phrases():
    assert match_late_arrival("I'm running late by 10 minutes") is True
    assert match_late_arrival("I will be late for my appointment") is True
    assert match_late_arrival("stuck in traffic, delayed") is True
    assert match_late_arrival("cancel my appointment") is False


@pytest.mark.asyncio
async def test_guard_timeout_notice_is_spoken_in_call_language():
    from app.services.voice.language.localization import END_NOTICES
    from app.services.voice.session.session import _speak_and_stop_on_guard_timeout

    say_mock = AsyncMock()
    await _speak_and_stop_on_guard_timeout(SimpleNamespace(say=say_mock), asyncio.Event(), "idle_timeout", "te")
    assert say_mock.await_args.args[0] == END_NOTICES["te"]["idle"]


def test_end_notices_cover_every_offered_language():
    from app.services.voice.language.localization import END_NOTICES

    for lang in ("en", "hi", "bn", "gu", "kn", "mr", "ta", "te"):
        assert set(END_NOTICES[lang]) == {"time_limit", "idle", "technical_transfer", "technical_end"}
