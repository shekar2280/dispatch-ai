import pytest

from app.services.audio.voice_configuration import (
    LANGUAGES,
    VoiceConfiguration,
    build_live_tts,
    render_greeting,
    resolve_profile_speech_route,
    resolve_speech_route,
    validate_voice_configuration,
)
from app.services.voice.language.localization import indic_yes_no, phrase
from app.services.voice.session.confirmation import is_explicit_confirmation
from app.services.voice.workflow.responses import booking_readback_response, slot_search_response


def test_resolve_speech_route_deepgram_en():
    route = resolve_speech_route("aura-asteria-en", "en")
    assert route.provider == "deepgram"
    assert route.language == "en"
    assert route.voice_id == "aura-asteria-en"


@pytest.mark.parametrize(
    "voice_id,language",
    [
        ("flux-anjali-hi", "hi"),
        ("flux-afsana-bn", "bn"),
        ("flux-bhavna-gu", "gu"),
        ("flux-manjunath-kn", "kn"),
        ("flux-pooja-mr", "mr"),
        ("flux-kavya-ta", "ta"),
        ("flux-sravani-te", "te"),
    ],
)
def test_deepgram_flux_indian_voice_routes(voice_id, language):
    route = resolve_speech_route(voice_id, language)
    assert route.provider == "deepgram"
    assert route.model == voice_id
    assert route.language == language


def test_deepgram_flux_live_tts_uses_v2_adapter(monkeypatch):
    pytest.importorskip("livekit.plugins.deepgram")
    from livekit.plugins import deepgram

    from app.core.config import settings

    monkeypatch.setattr(settings, "DEEPGRAM_API_KEY", "test-key")
    adapter = build_live_tts(resolve_speech_route("flux-kavya-ta", "ta"))
    assert isinstance(adapter, deepgram.TTSv2)


def test_all_offered_languages_have_complete_configuration_and_greetings():
    from app.services.audio.voice_configuration import DEEPGRAM_VOICE_LANGUAGES

    assert {"en", "hi", "mr", "bn", "ta", "te", "kn", "gu"} == DEEPGRAM_VOICE_LANGUAGES
    for language in DEEPGRAM_VOICE_LANGUAGES:
        config = LANGUAGES[language]
        assert config["stt_provider"] == "deepgram"
        assert config["stt_language"]
        assert config["tts_language"]
        assert len(config["greeting_presets"]) >= 3
        assert all("{clinic_name}" in preset["text"] for preset in config["greeting_presets"])
        assert phrase("waiting", language)
        assert phrase("goodbye", language)


def test_resolve_speech_route_incompatible_language_raises_value_error():
    with pytest.raises(ValueError, match="does not support"):
        resolve_speech_route("aura-asteria-en", "hi")


def test_selected_voice_resolves_to_a_profile_route_when_language_is_not_native():
    route = resolve_profile_speech_route("aura-asteria-en", "hi")
    assert route.profile_id == "female"
    assert route.selected_voice_id == "aura-asteria-en"
    assert route.speech_route.voice_id == "flux-anjali-hi"
    assert route.is_selected_voice is False


@pytest.mark.parametrize("language", ["en", "hi", "mr", "bn", "ta", "te", "kn", "gu"])
def test_every_supported_language_has_a_female_and_male_profile_route(language):
    assert resolve_profile_speech_route("flux-priya-en", language).speech_route.language == language
    assert resolve_profile_speech_route("flux-naveen-en", language).speech_route.language == language


@pytest.mark.parametrize("language", ["ml", "pa", "od"])
def test_unsupported_deepgram_voice_languages_do_not_route_to_another_provider(language):
    with pytest.raises(ValueError):
        resolve_profile_speech_route("flux-priya-en", language)


def test_validate_voice_configuration_rejects_same_backup_voice():
    config = VoiceConfiguration(
        language="en",
        fallback_voice_id="aura-asteria-en",
    )
    with pytest.raises(ValueError, match="Choose a different backup voice"):
        validate_voice_configuration("aura-asteria-en", config, clinic_name="Test Clinic")


def test_validate_voice_configuration_rejects_oversized_greeting():
    oversized = "a" * 401
    config = VoiceConfiguration(
        language="en",
        greetings={"en": oversized},
    )
    with pytest.raises(ValueError, match="Greetings must be at most 400 characters"):
        validate_voice_configuration("aura-asteria-en", config, clinic_name="Test Clinic")


def test_render_greeting_replaces_placeholders():
    rendered = render_greeting("Welcome to {clinic_name} and {{clinic_name}}!", "City Hospital")
    assert rendered == "Welcome to City Hospital and City Hospital!"


def test_indic_yes_no_hindi_affirmative():
    assert indic_yes_no("हाँ") is True
    assert indic_yes_no("हां") is True
    assert indic_yes_no("जी हाँ") is True
    assert indic_yes_no("हाँ बुक कर दीजिए") is True
    assert indic_yes_no("haan") is True
    assert indic_yes_no("haan chalega") is True


def test_indic_yes_no_marathi_affirmative():
    assert indic_yes_no("हो") is True
    assert indic_yes_no("होय") is True
    assert indic_yes_no("हो बुक करा") is True
    assert indic_yes_no("ठीक आहे") is True
    assert indic_yes_no("चालेल") is True


def test_indic_yes_no_negative():
    assert indic_yes_no("नहीं") is False
    assert indic_yes_no("नही") is False
    assert indic_yes_no("नको") is False
    assert indic_yes_no("नाही") is False
    assert indic_yes_no("नहीं मुझे नहीं चाहिए") is False
    assert indic_yes_no("nahi") is False


def test_is_explicit_confirmation_with_indic_phrases():
    assert is_explicit_confirmation("हाँ बुक कर दीजिए") is True
    assert is_explicit_confirmation("हो चालेल") is True
    assert is_explicit_confirmation("नहीं") is False
    assert is_explicit_confirmation("नको") is False


@pytest.mark.parametrize("text", ["হ্যাঁ", "ஆம்", "అవును", "ಹೌದು", "હા"])
def test_is_explicit_confirmation_in_additional_indian_languages(text):
    assert is_explicit_confirmation(text) is True


def test_slot_search_response_localization():
    offers = [{"label": "05:00 PM"}, {"label": "06:00 PM"}]
    res_hi = slot_search_response(
        {"status": "available", "doctor": "डॉ. शर्मा", "date": "कल", "offers": offers},
        language="hi",
    )
    assert "डॉ. शर्मा" in res_hi
    assert "05:00 PM / 06:00 PM" in res_hi

    res_mr = slot_search_response(
        {"status": "available", "doctor": "डॉ. जोशी", "date": "उद्या", "offers": offers},
        language="mr",
    )
    assert "डॉ. जोशी" in res_mr
    assert "05:00 PM / 06:00 PM" in res_mr

    no_slots_hi = slot_search_response({"status": "unavailable"}, language="hi")
    assert "अपॉइंटमेंट उपलब्ध नहीं है" in no_slots_hi


def test_booking_readback_response_localization():
    details = {
        "first_name": "राहुल",
        "last_name": "वर्मा",
        "doctor_name": "डॉ. शर्मा",
        "slot_date": "2026-11-01",
        "slot_time": "05:00 PM",
    }
    readback_hi = booking_readback_response(details, language="hi")
    assert "राहुल वर्मा" in readback_hi
    assert "डॉ. शर्मा" in readback_hi
    assert "05:00 PM" in readback_hi
    assert "क्या मैं इसे बुक करूँ?" in readback_hi

    readback_mr = booking_readback_response(details, language="mr")
    assert "राहुल वर्मा" in readback_mr
    assert "मी ती बुक करू का?" in readback_mr


@pytest.mark.parametrize(
    "candidate_language,utterance_text,expected_lang,expected_tts_voice",
    [
        ("te-IN", "డాక్టర్ గారి అపాయింట్‌మెంట్ కావాలి", "te", "flux-sravani-te"),
        ("te", "Namaskaram! Nenu appointment book cheyyali anukuntunnanu", "te", "flux-sravani-te"),
        ("en", "నమస్కారం, డాక్టర్ అపాయింట్‌మెంట్ కావాలి", "te", "flux-sravani-te"),
        ("en", "namaskaram doctor appointment kavali", "te", "flux-sravani-te"),
        ("ta-IN", "மருத்துவரிடம் அப்பாயிண்ட்மெண்ட் வேண்டும்", "ta", "flux-kavya-ta"),
        ("ta", "Vanakkam! Doctor appointment vendum", "ta", "flux-kavya-ta"),
        ("en", "வணக்கம், எனக்கு மருத்துவரிடம் முன்பதிவு வேண்டும்", "ta", "flux-kavya-ta"),
        ("en", "vanakkam doctor appointment vendum", "ta", "flux-kavya-ta"),
        ("hi-IN", "मुझे डॉक्टर से अपॉइंटमेंट चाहिए", "hi", "flux-anjali-hi"),
        ("hi", "Namaste! Appointment book karni hai", "hi", "flux-anjali-hi"),
        ("en", "नमस्ते, मुझे डॉक्टर शर्मा से मिलना है", "hi", "flux-anjali-hi"),
        ("en", "namaste mujhe doctor appointment chahiye", "hi", "flux-anjali-hi"),
        ("kn-IN", "ನನಗೆ ವೈದ್ಯರ ಅಪಾಯಿಂಟ್ಮೆಂಟ್ ಬೇಕು", "kn", "flux-manjunath-kn"),
        ("kn", "Namaskara! Doctor appointment beku", "kn", "flux-manjunath-kn"),
        ("en", "ನಮಸ್ಕಾರ, ನಾನು ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಬುಕ್ ಮಾಡಬೇಕು", "kn", "flux-manjunath-kn"),
        ("en", "namaskara doctor appointment beku", "kn", "flux-manjunath-kn"),
        ("mr-IN", "मला डॉक्टरांना भेटायचे आहे", "mr", "flux-pooja-mr"),
        ("mr", "Namaskar! Mala doctor appointment havi ahe", "mr", "flux-pooja-mr"),
        ("en", "नमस्कार, मला अपॉइंटमेंट बुक करायची आहे", "mr", "flux-pooja-mr"),
        ("en", "namaskar mala appointment havi ahe", "mr", "flux-pooja-mr"),
        ("bn-IN", "আমি ডাক্তারের সাথে দেখা করতে চাই", "bn", "flux-afsana-bn"),
        ("bn", "Nomoshkar! Doctor appointment lagbe", "bn", "flux-afsana-bn"),
        ("en", "নমস্কার, আমি একটি অ্যাপয়েন্টমেন্ট বুক করতে চাই", "bn", "flux-afsana-bn"),
        ("en", "nomoshkar doctor appointment lagbe", "bn", "flux-afsana-bn"),
        ("gu-IN", "મારે ડોક્ટરની એપોઇન્ટમેન્ટ લેવી છે", "gu", "flux-bhavna-gu"),
        ("gu", "Namaste! Mare doctor appointment joiye chhe", "gu", "flux-bhavna-gu"),
        ("en", "નમસ્તે, હું એપોઇન્ટમેન્ટ બુક કરવા માંગુ છું", "gu", "flux-bhavna-gu"),
        ("en", "namaste mane doctor appointment joiye chhe", "gu", "flux-bhavna-gu"),
        ("en-US", "Hello, I would like to schedule an appointment with Dr. Sharma", "en", "aura-asteria-en"),
        ("en-IN", "Good morning, I need an appointment for today please", "en", "aura-asteria-en"),
    ],
)
def test_user_utterance_language_mapping_and_tts_routing(
    candidate_language, utterance_text, expected_lang, expected_tts_voice
):
    from app.services.voice.language.controller import LanguageController, resolve_stt_route

    controller = LanguageController(default_language="en")
    gate_result = controller.process_transcript(
        candidate_language=candidate_language,
        confidence=0.9,
        is_final=True,
        text=utterance_text,
        provider="deepgram",
    )
    assert gate_result.locked is True
    assert gate_result.language == expected_lang
    stt_route = resolve_stt_route(gate_result.language, allow_multilingual=False)
    assert stt_route.language == expected_lang
    profile_route = resolve_profile_speech_route("aura-asteria-en", gate_result.language)
    assert profile_route.speech_route.language == expected_lang
    assert profile_route.speech_route.voice_id == expected_tts_voice


def test_explicit_user_switch_reroutes_tts():
    from app.services.voice.language.controller import LanguageController, explicit_language_request

    controller = LanguageController(default_language="en")
    first = controller.process_transcript("en", confidence=0.95, is_final=True, text="Hello I need an appointment")
    assert first.language == "en"
    first_tts = resolve_profile_speech_route("aura-asteria-en", first.language)
    assert first_tts.speech_route.voice_id == "aura-asteria-en"

    req_lang = explicit_language_request("Telugu lo matladandi please")
    assert req_lang == "te"
    switched = controller.switch_explicit_choice(req_lang)
    assert switched.language == "te"
    assert switched.locked is True
    switched_tts = resolve_profile_speech_route("aura-asteria-en", switched.language)
    assert switched_tts.speech_route.language == "te"
    assert switched_tts.speech_route.voice_id == "flux-sravani-te"

    req_hi = explicit_language_request("Hindi mein baat kijiye")
    assert req_hi == "hi"
    switched_hi = controller.switch_explicit_choice(req_hi)
    assert switched_hi.language == "hi"
    hi_tts = resolve_profile_speech_route("aura-asteria-en", switched_hi.language)
    assert hi_tts.speech_route.language == "hi"
    assert hi_tts.speech_route.voice_id == "flux-anjali-hi"
