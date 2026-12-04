"""Pins the supported language set to Deepgram's published model catalog.

Snapshot of https://developers.deepgram.com/docs/models-languages-overview
(nova-3 speech-to-text) and https://developers.deepgram.com/docs/flux-tts/voices
(Flux TTS). If Deepgram changes a catalog, update these sets and the code together.
"""

from app.services.audio.voice_configuration import (
    EARLY_ACCESS_SPOKEN_LANGUAGES,
    LANGUAGES,
    PRIMARY_LANGUAGE_OPTIONS,
    VOICE_PROFILE_LANGUAGE_VOICES,
    resolve_profile_speech_route,
)

# nova-3 speech-to-text language codes from the docs (Indian languages and English).
DOCS_STT_CODES = {
    "en",
    "en-IN",
    "hi",
    "bn",
    "gu",
    "kn",
    "mr",
    "ta",
    "te",
    "pa",
    "as",
    "ur",
    "ne",
}

# Flux TTS voice model IDs from the docs, for the languages we offer.
DOCS_FLUX_TTS = {
    "flux-priya-en",
    "flux-meena-en",
    "flux-naveen-en",
    "flux-ajay-hi",
    "flux-anjali-hi",
    "flux-arjun-hi",
    "flux-divya-hi",
    "flux-afsana-bn",
    "flux-bhavna-gu",
    "flux-manjunath-kn",
    "flux-pooja-mr",
    "flux-kavya-ta",
    "flux-sravani-te",
}

# Hindi is fully supported in Flux TTS; the rest are Early Access (no normalization).
DOCS_FULLY_SUPPORTED_TTS = {"en", "hi"}


def test_primary_options_are_the_docs_intersection():
    # Languages with both nova-3 STT and Flux TTS in the docs.
    assert set(PRIMARY_LANGUAGE_OPTIONS) == {"en", "hi", "bn", "gu", "kn", "mr", "ta", "te"}


def test_every_primary_language_has_stt_code_in_docs():
    stt_codes = {"en": "en-IN", "hi": "hi", "bn": "bn", "gu": "gu", "kn": "kn", "mr": "mr", "ta": "ta", "te": "te"}
    for code in PRIMARY_LANGUAGE_OPTIONS:
        assert LANGUAGES[code]["stt_language"] in DOCS_STT_CODES, code
        assert stt_codes[code] in DOCS_STT_CODES


def test_profile_voices_exist_in_the_docs_catalog():
    for profile, voices in VOICE_PROFILE_LANGUAGE_VOICES.items():
        for language, voice_id in voices.items():
            assert voice_id in DOCS_FLUX_TTS, f"{profile}/{language}: {voice_id} not in Flux catalog"


def test_every_primary_language_routes_to_a_docs_voice():
    for language in PRIMARY_LANGUAGE_OPTIONS:
        for voice_id in ("flux-priya-en", "flux-anjali-hi", "flux-kavya-ta"):
            route = resolve_profile_speech_route(voice_id, language).speech_route
            assert route.model in DOCS_FLUX_TTS, (language, route.model)


def test_early_access_set_is_exactly_the_non_hindi_indic_languages():
    assert {"bn", "gu", "kn", "mr", "ta", "te"} == EARLY_ACCESS_SPOKEN_LANGUAGES
    assert EARLY_ACCESS_SPOKEN_LANGUAGES.isdisjoint(DOCS_FULLY_SUPPORTED_TTS)


def test_unsupported_languages_are_not_offered():
    for code in ("ml", "pa", "od", "as", "ur", "ne"):
        assert code not in PRIMARY_LANGUAGE_OPTIONS
        assert code not in LANGUAGES
