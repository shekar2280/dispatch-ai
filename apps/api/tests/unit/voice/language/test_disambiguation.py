from __future__ import annotations

import types

import pytest

from app.services.voice.language.disambiguation import (
    SUPPORTED_LANGUAGES,
    DisambigState,
    LanguageDisambigCoordinator,
    language_change_request,
    languages_named,
    match_language_choice,
    should_trigger_disambiguation,
)
from app.services.voice.language.localization import (
    DISAMBIG_PROMPTS,
    SWITCH_ACKS,
    disambig_prompt_key,
    disambig_prompt_text,
    switch_ack_text,
)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Hindi", "hi"),
        ("I want hindi please", "hi"),
        ("English", "en"),
        ("Please speak in English", "en"),
        ("Tamil", "ta"),
        ("thamil", "ta"),
        ("canada", "kn"),
        ("Kannada please", "kn"),
        ("Telugu", "te"),
        ("telegu", "te"),
        ("Marathi", "mr"),
        ("Bengali", "bn"),
        ("bangla", "bn"),
        ("Gujarati", "gu"),
        ("gujrati", "gu"),
        ("SPEAK IN HINDI", "hi"),
        ("in english please", "en"),
        ("हिंदी", "hi"),
        ("हिन्दी में", "hi"),
        ("தமிழ்", "ta"),
        ("తెలుగు", "te"),
        ("ಕನ್ನಡ", "kn"),
        ("ગુજરાતી", "gu"),
        ("বাংলা", "bn"),
        ("ఇంగ్లీష్‌లో", "en"),
        ("ஆங்கிலத்தில்", "en"),
        ("इंग्रजीत", "en"),
    ],
)
def test_match_language_choice_positive(text: str, expected: str) -> None:
    assert match_language_choice(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "I want to book an appointment",
        "doctor please",
        "hello there",
        "yes",
        "no",
        "urdu",
        "sinhala",
        "aaaa",
        "the englishman arrived",
    ],
)
def test_match_language_choice_negative(text: str) -> None:
    assert match_language_choice(text) is None


def test_match_language_choice_respects_supported_subset() -> None:
    restricted = frozenset({"en", "hi"})
    assert match_language_choice("Tamil", supported=restricted) is None
    assert match_language_choice("Hindi", supported=restricted) == "hi"


def test_languages_named_keeps_spoken_order() -> None:
    assert languages_named("I don't know Telugu, speak English") == ["te", "en"]


@pytest.mark.parametrize(
    "current,text,expected",
    [
        ("te", "ఇంగ్లీష్ లో మాట్లాడండి", "en"),
        ("te", "హిందీలో మాట్లాడండి", "hi"),
        ("te", "English please", "en"),
        ("ta", "ஆங்கிலத்தில் பேசுங்க", "en"),
        ("ta", "இந்தியில் பேசுங்கள்", "hi"),
        ("kn", "ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಮಾತನಾಡಿ", "en"),
        ("kn", "ಹಿಂದಿಯಲ್ಲಿ ಮಾತಾಡಿ", "hi"),
        ("bn", "ইংরেজিতে বলুন", "en"),
        ("bn", "হিন্দিতে কথা বলুন", "hi"),
        ("gu", "અંગ્રેજીમાં વાત કરો", "en"),
        ("gu", "હિન્દીમાં બોલો", "hi"),
        ("mr", "इंग्रजीत बोला", "en"),
        ("mr", "हिंदीत बोला", "hi"),
        ("hi", "इंग्लिश में बात करो", "en"),
        ("hi", "English mein baat karo", "en"),
        ("en", "Can you speak in Hindi?", "hi"),
        ("en", "Hindi please", "hi"),
        ("te", "I don't know Telugu, speak English", "en"),
    ],
)
def test_language_change_request_in_every_offered_language(current: str, text: str, expected: str) -> None:
    assert language_change_request(text, current) == expected


@pytest.mark.parametrize(
    "current,text",
    [
        ("te", "తెలుగు"),
        ("te", "నాకు రేపు అపాయింట్‌మెంట్ కావాలి"),
        ("en", "Is the doctor from Tamil Nadu available for my checkup tomorrow"),
        ("en", "speak Hindi or Tamil"),
        ("en", ""),
    ],
)
def test_language_change_request_ignores_non_requests(current: str, text: str) -> None:
    assert language_change_request(text, current) is None


def _agent(**attrs):
    stub = types.SimpleNamespace()
    stub.last_stt_confidence = None
    stub.disambiguation_attempted = False
    for key, value in attrs.items():
        setattr(stub, key, value)
    return stub


def test_trigger_requires_nonempty_text() -> None:
    agent = _agent(last_stt_confidence=0.3)
    assert should_trigger_disambiguation(agent, low_threshold=0.5, text="") is False
    assert should_trigger_disambiguation(agent, low_threshold=0.5, text="   ") is False


def test_trigger_requires_known_confidence() -> None:
    agent = _agent(last_stt_confidence=None)
    assert should_trigger_disambiguation(agent, low_threshold=0.5, text="hello") is False


def test_trigger_fires_below_threshold() -> None:
    agent = _agent(last_stt_confidence=0.25)
    assert should_trigger_disambiguation(agent, low_threshold=0.5, text="hello") is True


def test_trigger_does_not_fire_above_threshold() -> None:
    agent = _agent(last_stt_confidence=0.81)
    assert should_trigger_disambiguation(agent, low_threshold=0.5, text="hello") is False


def test_trigger_once_per_call() -> None:
    agent = _agent(last_stt_confidence=0.2, disambiguation_attempted=True)
    assert should_trigger_disambiguation(agent, low_threshold=0.5, text="hello") is False


def test_disambig_prompt_offers_primary_and_fallbacks_for_every_language() -> None:
    for code in SUPPORTED_LANGUAGES:
        text = disambig_prompt_text(code)
        assert "English" in text
        if code != "en":
            assert "Hindi" in text


def test_disambig_prompt_key_changes_with_text() -> None:
    keys = {disambig_prompt_key(code) for code in SUPPORTED_LANGUAGES}
    assert len(keys) == len(SUPPORTED_LANGUAGES)
    assert disambig_prompt_key("te").startswith("te-")


def test_switch_ack_covers_every_supported_language() -> None:
    for code in SUPPORTED_LANGUAGES:
        assert switch_ack_text(code)


def test_prompts_fall_back_to_english() -> None:
    assert disambig_prompt_text("xx") == DISAMBIG_PROMPTS["en"]
    assert switch_ack_text("xx") == SWITCH_ACKS["en"]


def _mock_agent(confidence: float | None = 0.3):
    workflow = types.SimpleNamespace(agent_paused=False)
    return types.SimpleNamespace(
        workflow=workflow,
        last_stt_confidence=confidence,
        disambiguation_attempted=False,
        language="ta",
    )


def _make_coordinator(primary_language: str = "ta"):
    calls: dict[str, list] = {"apply_switch": [], "play_prompt": [], "play_ack": [], "give_up": []}

    async def _apply_switch(target_lang):
        calls["apply_switch"].append(target_lang)

    async def _play_prompt(text, kind, key):
        calls["play_prompt"].append((text, kind, key))

    async def _play_ack(target_lang, profile):
        calls["play_ack"].append((target_lang, profile))

    async def _give_up():
        calls["give_up"].append(True)

    coord = LanguageDisambigCoordinator(
        primary_language=primary_language,
        low_confidence_threshold=0.5,
        voice_profile="female",
        apply_switch=_apply_switch,
        play_prompt=_play_prompt,
        play_ack=_play_ack,
        on_give_up=_give_up,
    )
    return coord, calls


async def test_understood_first_turn_confirms_primary_for_the_rest_of_the_call() -> None:
    coord, calls = _make_coordinator()
    agent = _mock_agent(confidence=0.9)
    assert await coord.maybe_handle_turn(agent, text="நாளை அப்பாயிண்ட்மென்ட் வேண்டும்") is False
    assert coord.state == DisambigState.RESOLVED
    agent.last_stt_confidence = 0.1
    assert await coord.maybe_handle_turn(agent, text="mmm") is False
    assert calls["play_prompt"] == []


async def test_not_understood_asks_primary_or_fallback_then_fixes_choice() -> None:
    coord, calls = _make_coordinator(primary_language="ta")
    agent = _mock_agent(confidence=0.3)
    assert await coord.maybe_handle_turn(agent, text="mmm ah") is True
    assert coord.state == DisambigState.PROMPTED
    assert agent.workflow.agent_paused is True
    assert calls["play_prompt"][0][1:] == ("disambig", f"{disambig_prompt_key('ta')}.mp3")
    assert await coord.maybe_handle_turn(agent, text="Hindi please") is True
    assert coord.state == DisambigState.RESOLVED
    assert calls["apply_switch"] == ["hi"]
    assert calls["play_ack"] == [("hi", "female")]
    assert agent.workflow.agent_paused is False
    assert agent.language == "hi"


async def test_clear_reply_in_primary_after_prompt_continues_in_primary() -> None:
    coord, calls = _make_coordinator()
    agent = _mock_agent(confidence=0.3)
    await coord.maybe_handle_turn(agent, text="mmm")
    agent.last_stt_confidence = 0.92
    assert await coord.maybe_handle_turn(agent, text="நாளை காலை அப்பாயிண்ட்மென்ட்") is False
    assert coord.state == DisambigState.RESOLVED
    assert calls["apply_switch"] == []
    assert agent.workflow.agent_paused is False


async def test_unclear_reply_asks_once_more_then_accepts_choice() -> None:
    coord, calls = _make_coordinator()
    agent = _mock_agent(confidence=0.3)
    await coord.maybe_handle_turn(agent, text="garbled")
    assert await coord.maybe_handle_turn(agent, text="umm") is True
    assert coord.state == DisambigState.RETRY
    assert len(calls["play_prompt"]) == 2
    assert await coord.maybe_handle_turn(agent, text="english") is True
    assert calls["apply_switch"] == ["en"]


async def test_gives_up_after_two_unclear_replies() -> None:
    coord, calls = _make_coordinator()
    agent = _mock_agent(confidence=0.2)
    await coord.maybe_handle_turn(agent, text="umm")
    await coord.maybe_handle_turn(agent, text="not sure")
    assert await coord.maybe_handle_turn(agent, text="still unclear") is True
    assert coord.state == DisambigState.GIVEN_UP
    assert calls["give_up"] == [True]


async def test_resolved_is_terminal() -> None:
    coord, calls = _make_coordinator()
    agent = _mock_agent(confidence=0.2)
    await coord.maybe_handle_turn(agent, text="umm")
    await coord.maybe_handle_turn(agent, text="Tamil")
    assert await coord.maybe_handle_turn(agent, text="english") is False
    assert calls["apply_switch"] == ["ta"]


async def test_ignores_empty_first_turn() -> None:
    coord, _ = _make_coordinator()
    agent = _mock_agent(confidence=0.1)
    assert await coord.maybe_handle_turn(agent, text="   ") is False
    assert coord.state == DisambigState.IDLE
