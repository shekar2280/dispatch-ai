from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from livekit.agents.llm import StopResponse

from app.services.audio.voice_configuration import (
    FALLBACK_LANGUAGES,
    GREETING_TEMPLATE_VERSION,
    LANGUAGES,
    PRIMARY_LANGUAGE_OPTIONS,
    configuration_for_org,
    normalize_fallback_languages,
)
from app.services.voice.language.acoustic_detector import TurnAudioCollector
from app.services.voice.language.controller import (
    LanguageController,
    classify_first_utterance,
    parse_fallback_language_choice,
    resolve_initial_stt_route,
)
from app.services.voice.language.localization import fallback_choice_prompt, phrase
from app.services.voice.language.region_fsm import RegionLanguageStateMachine
from app.services.voice.language.turn_coordinator import TurnLanguageCoordinator
from app.services.voice.session.prompts import get_system_prompt


def test_primary_language_options_are_the_supported_set():
    assert set(PRIMARY_LANGUAGE_OPTIONS) == {"en", "hi", "bn", "gu", "kn", "mr", "ta", "te"}
    assert "ml" not in LANGUAGES and "pa" not in LANGUAGES and "od" not in LANGUAGES
    assert FALLBACK_LANGUAGES == ("en", "hi")
    for code in PRIMARY_LANGUAGE_OPTIONS:
        assert LANGUAGES[code]["greeting"], f"{code} needs a greeting"


def test_fallbacks_are_english_and_hindi_excluding_primary():
    assert normalize_fallback_languages("te") == ["en", "hi"]
    assert normalize_fallback_languages("te", ["en", "hi", "te"]) == ["en", "hi"]
    assert normalize_fallback_languages("hi") == ["en"]
    assert normalize_fallback_languages("en") == ["hi"]
    assert normalize_fallback_languages("ta", []) == ["en", "hi"]


def test_configuration_uses_saved_primary_language_without_region():
    org = SimpleNamespace(
        country_code="IN",
        ai_voice_name="flux-sravani-te",
        ai_greeting_prompt=None,
        custom_greeting=None,
        voice_settings={"voice_configuration": {"language": "te", "fallback_languages": ["hi", "en"]}},
        ai_language_mode=None,
    )
    config = configuration_for_org(org)
    assert config.language == "te"
    assert list(config.fallback_languages) == ["hi", "en"]
    assert config.routing_mode == "primary_fallback"
    assert config.greeting_template_version == GREETING_TEMPLATE_VERSION


def test_unsupported_saved_language_falls_back_to_english():
    org = SimpleNamespace(
        country_code="IN",
        ai_voice_name="flux-priya-en",
        ai_greeting_prompt=None,
        custom_greeting=None,
        voice_settings={"voice_configuration": {"language": "ml"}},
        ai_language_mode=None,
    )
    config = configuration_for_org(org)
    assert config.language == "en"
    assert list(config.fallback_languages) == ["hi"]


def test_legacy_region_routing_mode_is_mapped():
    from app.services.audio.voice_configuration import VoiceConfiguration

    config = VoiceConfiguration(language="te", routing_mode="region_primary_fallback")
    assert config.routing_mode == "primary_fallback"


def test_classify_first_utterance_native_and_codemix_cases():
    te_native = classify_first_utterance("నాకు రేపు డాక్టర్ అపాయింట్‌మెంట్ కావాలి", 0.92, "te")
    assert te_native.outcome == "match"

    te_codemix = classify_first_utterance("రేపు morning 10 AM doctor appointment", 0.88, "te")
    assert te_codemix.outcome == "match"
    assert te_codemix.detected_language == "te"

    hi_romanized = classify_first_utterance("doctor appointment kal 10 baje", 0.82, "hi")
    assert hi_romanized.outcome == "match"

    hi_on_te = classify_first_utterance("doctor appointment kal 10 baje", 0.85, "te")
    assert hi_on_te.outcome == "other"
    assert hi_on_te.detected_language == "hi"


def test_classify_first_utterance_foreign_english_silence_and_explicit():
    assert classify_first_utterance("", 0.0, "te").outcome == "silence"
    assert classify_first_utterance("   ", None, "te").outcome == "silence"
    assert classify_first_utterance("hello", 0.90, "te").outcome == "unusable"
    assert classify_first_utterance("uh hmm", 0.30, "te").outcome == "unusable"
    assert classify_first_utterance("ఐ", 0.89, "te").outcome == "unusable"
    assert classify_first_utterance("ముజి", 0.74, "te").outcome == "unusable"

    en_on_te = classify_first_utterance("I would like to book an appointment tomorrow", 0.95, "te")
    assert en_on_te.outcome == "other"
    assert en_on_te.detected_language == "en"

    en_on_en = classify_first_utterance("I would like to book an appointment tomorrow", 0.95, "en")
    assert en_on_en.outcome == "match"

    kn_on_te = classify_first_utterance("ನನಗೆ ನಾಳೆ ಡಾಕ್ಟರ್ ಅಪಾಯಿಂట్ಮೆಂಟ್ ಬೇಕು", 0.88, "te")
    assert kn_on_te.outcome == "other"
    assert kn_on_te.detected_language == "kn"

    mr_on_hi = classify_first_utterance("मला उद्या सकाळी अपॉइंटमेंट पाहिजे आहे", 0.91, "hi")
    assert mr_on_hi.outcome == "other"
    assert mr_on_hi.detected_language == "mr"

    explicit = classify_first_utterance("Hindi please", 0.94, "te")
    assert explicit.outcome == "other"
    assert explicit.explicit_choice == "hi"


def test_parse_fallback_language_choice_multilingual_variants():
    assert parse_fallback_language_choice("Hindi") == "hi"
    assert parse_fallback_language_choice("हिंदी में बात करें") == "hi"
    assert parse_fallback_language_choice("ఇంగ్లీష్") == "en"
    assert parse_fallback_language_choice("English please") == "en"
    assert parse_fallback_language_choice("first", ("en", "hi")) == "en"
    assert parse_fallback_language_choice("second", ("hi", "en")) == "en"


def test_region_state_machine_full_transitions_and_exit_paths():
    sm_match = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    action = sm_match.on_transcript("రేపు ఉదయం అపాయింట్‌మెంట్ కావాలి", 0.9)
    assert action.action == "lock"
    assert sm_match.state == "LOCKED_PRIMARY"
    assert sm_match.is_locked
    assert sm_match.telemetry_fields()["first_utterance_result"] == "match"

    sm_silence = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    assert sm_silence.on_silence_timeout().action == "reprompt_primary"
    assert sm_silence.state == "WAITING_FIRST"
    exit_action = sm_silence.on_silence_timeout()
    assert exit_action.action == "exit"
    assert sm_silence.state == "EXIT"
    assert sm_silence.telemetry_fields()["exit_reason"] == "silence_timeout"

    sm_fallback = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    ask = sm_fallback.on_transcript("I need a doctor appointment", 0.93)
    assert ask.action == "ask_fallback"
    assert ask.switch_stt_language == "multi"
    assert sm_fallback.state == "ASKING_FALLBACK"
    reask = sm_fallback.on_transcript("hmm", 0.7)
    assert reask.action == "ask_fallback"
    locked = sm_fallback.on_transcript("uh", 0.6)
    assert locked.action == "switch_and_lock"
    assert locked.target_language == "hi"
    assert sm_fallback.state == "LOCKED_HI"

    explicit_switch = sm_fallback.on_transcript("English please", 0.95)
    assert explicit_switch.action == "explicit_switch"
    assert explicit_switch.target_language == "en"
    assert sm_fallback.state == "LOCKED_EN"


def test_region_state_machine_switches_to_detected_supported_language():
    sm = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    action = sm.on_transcript("எனக்கு நாளை டாக்டரை பார்க்க வேண்டும்", 0.9)
    assert action.action == "switch_and_lock"
    assert action.target_language == "ta"
    assert sm.state == "LOCKED_OTHER"
    assert sm.is_locked

    sm_after_ask = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    assert sm_after_ask.on_transcript("I need to see a doctor", 0.9).action == "ask_fallback"
    switched = sm_after_ask.on_transcript("எனக்கு நாளை டாக்டரை பார்க்க வேண்டும்", 0.9)
    assert switched.action == "switch_and_lock"
    assert switched.target_language == "ta"


def test_region_state_machine_exits_when_caller_keeps_unsupported_language():
    sm = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    malayalam = "എനിക്ക് നാളെ ഡോക്ടറെ കാണണം"
    assert sm.on_transcript(malayalam, 0.9).action == "ask_fallback"
    assert sm.on_transcript(malayalam, 0.9).action == "ask_fallback"
    final = sm.on_transcript(malayalam, 0.9)
    assert final.action == "exit"
    assert final.reason == "unsupported_language"
    assert final.target_language == "hi"
    assert sm.state == "EXIT"


def test_region_routing_starts_monolingual_and_localizes_prompts():
    route = resolve_initial_stt_route("te", allow_multilingual=False)
    assert route.provider_language == "te"
    assert route.provider_language != "multi"

    prompt = get_system_prompt(
        clinic_name="Care Clinic",
        tz_name="Asia/Kolkata",
        language="te",
    )
    assert "Write out every number, date, and clock time as spoken words in Telugu" in prompt
    assert "Never use digits, English numbers, or English AM or PM" in prompt

    for lang in ("en", "hi", "mr", "bn", "ta", "te", "kn", "ml", "gu", "pa", "od"):
        assert phrase("reprompt_primary", lang)
        assert phrase("exit_ununderstood", lang)
        assert fallback_choice_prompt(lang, ("hi", "en"))
        assert fallback_choice_prompt(lang, ("en", "hi"))


@pytest.mark.asyncio
async def test_coordinator_skips_whisper_and_stops_llm_on_reprompt_and_fallback():
    state_machine = RegionLanguageStateMachine("te", ("hi", "en"), "IN-TG")
    collector = TurnAudioCollector()
    acoustic = SimpleNamespace(enabled=True, detect_language=AsyncMock())
    actions_handled = []
    speech_ticks = 0

    def on_speech():
        nonlocal speech_ticks
        speech_ticks += 1

    async def handle_action(action):
        actions_handled.append(action)
        return action.action in {"reprompt_primary", "ask_fallback", "exit"}

    can_eval = True
    coordinator = TurnLanguageCoordinator(
        call_mode="receptionist",
        default_language="te",
        language_controller=LanguageController(default_language="te"),
        audio_collector=collector,
        acoustic_detector=acoustic,
        stt_provider="deepgram",
        apply_switch=AsyncMock(),
        publish_event=MagicMock(),
        can_evaluate_turn=lambda: can_eval,
        region_state_machine=state_machine,
        handle_region_action=handle_action,
        on_speech_activity=on_speech,
    )

    tone = (np.sin(2 * np.pi * 440 * np.arange(1600) / 16000) * 5000).astype(np.int16)
    frame = SimpleNamespace(data=tone.tobytes(), sample_rate=16000, num_channels=1)
    coordinator.on_audio_frame(frame)
    assert collector.snapshot()[0] == b""

    with pytest.raises(StopResponse):
        await coordinator.handle_user_turn(
            MagicMock(), SimpleNamespace(text_content="I need to see a doctor", content=["I need to see a doctor"])
        )
    assert state_machine.state == "ASKING_FALLBACK"
    assert speech_ticks >= 1
    acoustic.detect_language.assert_not_awaited()

    await coordinator.handle_user_turn(MagicMock(), SimpleNamespace(text_content="Hindi", content=["Hindi"]))
    assert state_machine.state == "LOCKED_HI"
    assert actions_handled[-1].target_language == "hi"

    can_eval = False
    await coordinator.handle_user_turn(
        MagicMock(), SimpleNamespace(text_content="English please", content=["English please"])
    )
    assert state_machine.state == "LOCKED_HI"
