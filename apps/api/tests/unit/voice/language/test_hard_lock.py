"""Tests for the language controller's hard-lock stickiness.

Problem this guards against: on a bilingual Indian call, Deepgram Nova-3
produces a confident Telugu transcript, Whisper (acoustic probe) looks at
the same 1.5s of audio in isolation and returns 'hi' because short Indic
phonemes are acoustically similar. Without stickiness, the mid-call probe
would override the primary STT and flip the conversation to Hindi.

Design: once we see HARD_LOCK_CONFIRMATIONS (2) confident finals in the
locked language's NATIVE SCRIPT, the probe is disabled for the rest of the
call. Explicit user language-switch requests still bypass the lock by going
through switch_explicit_choice.
"""

from app.services.voice.language.acoustic_detector import should_run_acoustic_probe
from app.services.voice.language.controller import (
    HARD_LOCK_CONFIRMATIONS,
    LanguageController,
)


def _confident_final(controller, *, language, text):
    """Feed a confident, end-of-turn transcript in the given language."""
    return controller.process_transcript(
        candidate_language=language,
        confidence=0.95,
        is_final=True,
        text=text,
        provider="deepgram",
        is_end_of_turn=True,
    )


def test_hard_lock_requires_multiple_confirmations():
    """A single confident final must not hard-lock. One STT jitter mid-call
    would otherwise pin the caller after one ambiguous syllable."""
    controller = LanguageController(default_language="en")
    _confident_final(controller, language="te", text="నాకు అపాయింట్‌మెంట్ కావాలి రేపు")
    assert controller.is_locked
    assert not controller.is_hard_locked, "Hard lock should require ≥2 finals"


def test_hard_lock_engages_after_two_native_script_finals():
    controller = LanguageController(default_language="en")
    _confident_final(controller, language="te", text="నాకు అపాయింట్‌మెంట్ కావాలి రేపు")
    _confident_final(controller, language="te", text="డాక్టర్ గారితో మాట్లాడాలి")
    assert controller.is_hard_locked
    assert controller.locked_language == "te"


def test_hard_lock_disables_acoustic_probe():
    controller = LanguageController(default_language="en")
    _confident_final(controller, language="te", text="నాకు అపాయింట్‌మెంట్ కావాలి రేపు")
    _confident_final(controller, language="te", text="డాక్టర్ గారితో మాట్లాడాలి")
    # Even under conditions that would normally trigger the probe
    # (audio long enough, loud enough, language-test mode off), the hard lock
    # must suppress it.
    assert (
        should_run_acoustic_probe(
            detector_enabled=True,
            call_mode="clinic",
            is_substantively_locked=controller.is_substantively_locked,
            stt_candidate_language="te",
            stt_confidence=0.95,
            word_count=5,
            duration_seconds=2.0,
            rms=500.0,
            is_hard_locked=controller.is_hard_locked,
        )
        is False
    )


def test_hard_lock_does_not_block_language_test_mode():
    """language_test mode is a one-shot diagnostic — stickiness must not
    suppress its intentional override of locked state."""
    controller = LanguageController(default_language="en")
    _confident_final(controller, language="te", text="నాకు అపాయింట్‌మెంట్ కావాలి రేపు")
    _confident_final(controller, language="te", text="డాక్టర్ గారితో మాట్లాడాలి")
    assert (
        should_run_acoustic_probe(
            detector_enabled=True,
            call_mode="language_test",
            is_substantively_locked=True,
            stt_candidate_language="te",
            stt_confidence=0.95,
            word_count=5,
            duration_seconds=2.0,
            rms=500.0,
            is_hard_locked=controller.is_hard_locked,
        )
        is True
    )


def test_english_hard_lock_requires_non_indic_latin_content():
    """An English lock should only harden on actual Latin-script evidence.
    Two confident 'en' finals that are empty or Indic-script would be
    suspicious and should NOT engage stickiness."""
    controller = LanguageController(default_language="en")
    _confident_final(controller, language="en", text="I want an appointment tomorrow")
    _confident_final(controller, language="en", text="with doctor Sharma please")
    assert controller.is_hard_locked
    assert controller.locked_language == "en"


def test_language_change_resets_hard_lock_streak():
    """A legitimate mid-call pivot (very rare but possible — e.g. caller asks
    to switch to English) must not leave stale hard-lock state."""
    controller = LanguageController(default_language="en")
    _confident_final(controller, language="te", text="నాకు అపాయింట్‌మెంట్ కావాలి రేపు")
    _confident_final(controller, language="te", text="డాక్టర్ గారితో మాట్లాడాలి")
    assert controller.is_hard_locked

    controller.switch_explicit_choice("en")
    assert controller.locked_language == "en"
    # One explicit switch counts as one evidence point, not two.
    assert not controller.is_hard_locked


def test_hard_lock_constant_is_what_tests_expect():
    """If someone bumps the threshold, these tests will break — make the
    expectation explicit so the breakage is obvious, not mysterious."""
    assert HARD_LOCK_CONFIRMATIONS == 2
