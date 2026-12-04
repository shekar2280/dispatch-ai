from types import SimpleNamespace

import pytest

from app.services.audio.voice_configuration import (
    DEEPGRAM_VOICE_LANGUAGES,
    resolve_profile_speech_route,
)
from app.services.voice.language.controller import (
    DEEPGRAM_SUPPORTED_LANGUAGES,
    SUPPORTED_LANGUAGES,
    LanguageController,
    apply_language_routing_to_telemetry,
    explicit_language_request,
    infer_script_language,
    is_supported_voice_language,
    normalize_language_code,
    resolve_initial_stt_route,
    resolve_stt_route,
)


def test_supported_language_sets_strictly_match_deepgram_voice_languages():
    expected = {"en", "hi", "mr", "bn", "ta", "te", "kn", "gu"}
    assert set(SUPPORTED_LANGUAGES) == expected
    assert set(DEEPGRAM_SUPPORTED_LANGUAGES) == expected
    assert set(SUPPORTED_LANGUAGES) == set(DEEPGRAM_VOICE_LANGUAGES)


def test_explicit_language_request_requires_a_conversation_request():
    assert explicit_language_request("Can we converse in English?") == "en"
    assert explicit_language_request("Hindi mein baat kijiye") == "hi"
    assert explicit_language_request("Can we speak in Malayalam?") == "ml"
    assert explicit_language_request("Punjabi mein baat karo") == "pa"
    assert explicit_language_request("Please talk in Odia") == "od"
    assert is_supported_voice_language("hi") is True
    assert is_supported_voice_language("ml") is False
    assert is_supported_voice_language("pa") is False
    assert is_supported_voice_language("od") is False
    assert explicit_language_request("I need an English-speaking doctor") is None
    assert explicit_language_request("may not make appointment book kar sakte ho aaj?") is None


def test_explicit_switch_replaces_existing_language_lock():
    controller = LanguageController(default_language="hi")
    controller.lock_explicit_choice("hi")
    result = controller.switch_explicit_choice("en")
    assert result.language == "en"
    assert result.locked is True
    assert result.reason == "explicit_language_switch"
    assert controller.locked_language == "en"


@pytest.mark.parametrize("unsupported_lang", ["ml", "pa", "od"])
def test_explicit_switch_for_unsupported_language_does_not_lock_invalid_route(unsupported_lang):
    controller = LanguageController(default_language="en")
    result = controller.switch_explicit_choice(unsupported_lang)
    assert result.locked is False
    assert result.language == "en"
    assert result.reason == "unsupported_language"
    stt = resolve_stt_route(result.language)
    assert stt.language == "en"
    profile = resolve_profile_speech_route("flux-priya-en", result.language)
    assert profile.speech_route.language == "en"


def test_bcp47_normalization():
    assert normalize_language_code("en-IN") == "en"
    assert normalize_language_code("EN-US") == "en"
    assert normalize_language_code("hi_IN") == "hi"
    assert normalize_language_code("mr-in") == "mr"
    assert normalize_language_code("bn-BD") == "bn"
    assert normalize_language_code("ta-LK") == "ta"
    assert normalize_language_code("te-IN") == "te"
    assert normalize_language_code("kn-IN") == "kn"
    assert normalize_language_code("ml-IN") == "ml"
    assert normalize_language_code("gu-IN") == "gu"
    assert normalize_language_code("pa-IN") == "pa"
    assert normalize_language_code("pa-Guru") == "pa"
    assert normalize_language_code("or-IN") == "od"
    assert normalize_language_code("or") == "od"
    assert normalize_language_code("od-IN") == "od"
    assert normalize_language_code("od") == "od"
    assert normalize_language_code(None) is None
    assert normalize_language_code("") is None
    assert normalize_language_code("xyz-unknown") is None


def test_language_lock_on_confident_deepgram_result():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="hi-IN",
        confidence=0.88,
        is_final=True,
        provider="deepgram",
    )
    assert result.locked is True
    assert result.language == "hi"
    assert result.source == "deepgram"
    assert result.confidence == 0.88
    assert result.needs_fallback_detection is False
    assert controller.is_locked is True
    assert controller.locked_language == "hi"


def test_first_clear_hindi_reply_locks_hindi_routes_after_english_default():
    controller = LanguageController(default_language="en")
    detected = controller.process_transcript(
        candidate_language="hi-IN",
        confidence=0.91,
        is_final=True,
        text="मुझे आज अपॉइंटमेंट बुक करनी है",
        provider="deepgram",
    )
    assert detected.locked is True
    assert detected.language == "hi"
    assert resolve_stt_route(detected.language).provider_language == "hi"
    assert resolve_profile_speech_route("flux-priya-en", detected.language).speech_route.language == "hi"


@pytest.mark.parametrize("language", ["en", "hi", "mr", "bn", "ta", "te", "kn", "gu"])
def test_initial_auto_stt_detects_each_deepgram_language(language):
    bootstrap = resolve_initial_stt_route("en", allow_multilingual=True)
    detected = LanguageController(default_language="en").process_transcript(
        candidate_language=language,
        confidence=0.9,
        is_final=True,
        provider="deepgram",
    )
    assert bootstrap.provider == "deepgram"
    assert bootstrap.provider_language == "multi"
    assert detected.language == language
    assert detected.locked is True
    selected_stt = resolve_stt_route(language, allow_multilingual=True)
    assert selected_stt.language == language
    assert selected_stt.provider == "deepgram"
    assert selected_stt.provider_language == "multi"
    assert resolve_profile_speech_route("flux-priya-en", language).speech_route.language == language


def test_no_lock_for_interim_result():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="hi",
        confidence=0.95,
        is_final=False,
        provider="deepgram",
    )
    assert result.locked is False
    assert result.reason == "interim_transcript"
    assert controller.is_locked is False


def test_no_lock_for_low_confidence():
    controller = LanguageController(default_language="en", confidence_threshold=0.75)
    result = controller.process_transcript(
        candidate_language="ta",
        confidence=0.55,
        is_final=True,
        provider="deepgram",
    )
    assert result.locked is False
    assert result.reason == "low_confidence"
    assert result.needs_fallback_detection is True
    assert controller.is_locked is False


def test_script_inference_restricted_to_supported_8_languages():
    assert infer_script_language("નમસ્તે કેમ છો") == "gu"
    assert infer_script_language("வணக்கம் எப்படி இருக்கிறீர்கள்") == "ta"
    assert infer_script_language("నమస్కారం ఎలా ఉన్నారు") == "te"
    assert infer_script_language("ನಮಸ್ಕಾರ ಹೇಗಿದ್ದೀರಾ") == "kn"
    assert infer_script_language("ਸਤ ਸ੍ਰੀ ਅਕਾਲ ਜੀ") is None
    assert infer_script_language("ନମସ୍କାର କିପରି ଅଛନ୍ତି") is None
    assert infer_script_language("നമസ്കാരം സുഖമാണോ") is None


def test_no_ambiguity_lock_for_devanagari_and_bengali_script_alone():
    assert infer_script_language("नमस्ते आप कैसे हैं") is None
    assert infer_script_language("नमस्कार तुम्ही कसे आहात") is None
    assert infer_script_language("নমস্কার আপনি কেমন আছেন") is None


@pytest.mark.parametrize(
    "lang_code,transcript,explicit_phrase",
    [
        ("ml", "നമസ്കാരം എനിക്ക് ഒരു അപ്പോയിന്റ്മെന്റ് വേണം", "Can we speak in Malayalam?"),
        ("pa", "ਸਤ ਸ੍ਰੀ ਅਕਾਲ ਮੈਨੂੰ ਡਾਕਟਰ ਨਾਲ ਮਿਲਣਾ ਹੈ", "Punjabi mein baat karo"),
        ("od", "ନମସ୍କାର ମୋତେ ଡାକ୍ତରଙ୍କ ସହ ଦେଖା କରିବାକୁ ହେବ", "Please talk in Odia"),
    ],
)
def test_unsupported_indian_language_transcripts_return_unlocked_and_do_not_crash_routes(
    lang_code, transcript, explicit_phrase
):
    controller_by_candidate = LanguageController(default_language="en")
    res_candidate = controller_by_candidate.process_transcript(
        candidate_language=lang_code,
        confidence=0.96,
        is_final=True,
        text=transcript,
        provider="deepgram",
    )
    assert res_candidate.locked is False
    assert res_candidate.reason == "unsupported_language"
    assert res_candidate.language == "en"

    controller_by_script = LanguageController(default_language="en")
    res_script = controller_by_script.process_transcript(
        candidate_language="en",
        confidence=0.92,
        is_final=True,
        text=transcript,
        provider="deepgram",
    )
    assert res_script.locked is False
    assert res_script.reason == "unsupported_language"
    assert res_script.language == "en"

    controller_by_explicit = LanguageController(default_language="en")
    res_explicit = controller_by_explicit.process_transcript(
        candidate_language="en",
        confidence=0.95,
        is_final=True,
        text=explicit_phrase,
        provider="deepgram",
    )
    assert res_explicit.locked is False
    assert res_explicit.reason == "unsupported_language"
    assert res_explicit.language == "en"

    stt_route = resolve_stt_route(res_script.language)
    assert stt_route.language == "en"
    profile_route = resolve_profile_speech_route("flux-priya-en", res_script.language)
    assert profile_route.speech_route.language == "en"


def test_lock_does_not_change_after_later_code_switched_transcript():
    controller = LanguageController(default_language="en")
    first = controller.process_transcript("hi", confidence=0.9, is_final=True)
    assert first.locked is True
    assert first.language == "hi"

    second = controller.process_transcript("en", confidence=0.99, is_final=True)
    assert second.locked is True
    assert second.language == "hi"
    assert controller.locked_language == "hi"

    third = controller.process_transcript("mr", confidence=0.95, is_final=True)
    assert third.language == "hi"


def test_exact_selected_voice_retained_when_supported():
    route = resolve_profile_speech_route("flux-priya-en", "en")
    assert route.is_selected_voice is True
    assert route.speech_route.voice_id == "flux-priya-en"
    assert route.speech_route.language == "en"

    hi_route = resolve_profile_speech_route("flux-anjali-hi", "hi")
    assert hi_route.is_selected_voice is True
    assert hi_route.speech_route.voice_id == "flux-anjali-hi"


def test_profile_fallback_selected_when_not_supported():
    route = resolve_profile_speech_route("flux-priya-en", "hi")
    assert route.is_selected_voice is False
    assert route.profile_id == "female"
    assert route.speech_route.voice_id == "flux-anjali-hi"
    assert route.speech_route.language == "hi"


def test_retired_stored_voice_falls_back_to_a_supported_profile():
    route = resolve_profile_speech_route("retired-hindi-voice", "hi")
    assert route.is_selected_voice is False
    assert route.profile_id == "female"
    assert route.speech_route.voice_id == "flux-anjali-hi"


def test_all_supported_languages_resolve_to_deepgram_stt_and_tts_routes():
    assert len(SUPPORTED_LANGUAGES) == 8
    for lang in SUPPORTED_LANGUAGES:
        stt = resolve_stt_route(lang)
        assert stt.language == lang
        assert stt.provider == "deepgram"
        assert stt.model == "nova-3"
        assert stt.provider_language

        female_tts = resolve_profile_speech_route("flux-priya-en", lang)
        assert female_tts.speech_route.language == lang
        assert female_tts.speech_route.voice_id

        male_tts = resolve_profile_speech_route("flux-naveen-en", lang)
        assert male_tts.speech_route.language == lang
        assert male_tts.speech_route.voice_id


def test_languages_without_a_deepgram_voice_fall_back_to_english():
    for lang in ("pa", "ml", "od"):
        stt = resolve_stt_route(lang)
        assert stt.provider == "deepgram"
        assert stt.language == "en"
        with pytest.raises(ValueError):
            resolve_profile_speech_route("flux-priya-en", lang)
        result = LanguageController(default_language="en").process_transcript(
            candidate_language=lang, confidence=0.95, is_final=True, provider="deepgram"
        )
        assert result.locked is False
        assert result.reason == "unsupported_language"


def test_persisted_telemetry_keeps_unrelated_existing_keys():
    initial_telemetry = {
        "existing_key": "preserved_value",
        "benchmark_scores": [1, 2, 3],
        "turns": [{"role": "caller", "text": "Hello"}],
    }
    payload = {
        "version": 1,
        "locked_language": "hi",
        "detection_provider": "deepgram",
    }
    updated = apply_language_routing_to_telemetry(initial_telemetry, payload)
    assert updated["existing_key"] == "preserved_value"
    assert updated["benchmark_scores"] == [1, 2, 3]
    assert updated["turns"] == [{"role": "caller", "text": "Hello"}]
    assert updated["language_routing"] == payload


def test_no_booking_workflow_starts_before_language_lock():
    controller = LanguageController(default_language="en")
    assert controller.is_locked is False

    workflow_started = False
    if controller.is_locked:
        workflow_started = True
    assert workflow_started is False

    controller.lock_explicit_choice("ta")
    if controller.is_locked:
        workflow_started = True
    assert workflow_started is True


def test_multilingual_stt_route_resolution():
    multi_en = resolve_stt_route("en", allow_multilingual=True)
    assert multi_en.provider == "deepgram"
    assert multi_en.provider_language == "multi"

    multi_hi = resolve_stt_route("hi", allow_multilingual=True)
    assert multi_hi.provider == "deepgram"
    assert multi_hi.provider_language == "multi"

    mono_hi = resolve_stt_route("hi", allow_multilingual=False)
    assert mono_hi.provider == "deepgram"
    assert mono_hi.provider_language == "hi"

    mono_en = resolve_stt_route("en", allow_multilingual=False)
    assert mono_en.provider == "deepgram"
    assert mono_en.provider_language == "en-IN"

    unsupported_pa = resolve_stt_route("pa", allow_multilingual=True)
    assert unsupported_pa.provider == "deepgram"
    assert unsupported_pa.language == "en"
    assert unsupported_pa.provider_language == "multi"


def test_language_lock_with_unspecified_confidence_defaults_to_high():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="hi",
        confidence=None,
        is_final=True,
        text="नमस्ते मुझे डॉक्टर से मिलना है",
    )
    assert result.locked is True
    assert result.language == "hi"
    assert result.confidence == 1.0


def test_configuration_for_org_resolves_hindi_for_flux_hindi_voice_or_setting():
    from app.services.audio.voice_configuration import configuration_for_org

    org_flux_hi = SimpleNamespace(
        voice_settings={"ai_voice_name": "flux-anjali-hi"},
        ai_greeting_prompt=None,
        custom_greeting=None,
    )
    cfg1 = configuration_for_org(org_flux_hi)
    assert cfg1.language == "hi"

    org_mode_hi = SimpleNamespace(
        voice_settings={"ai_voice_name": "aura-asteria-en", "ai_language_mode": "hi"},
        ai_greeting_prompt=None,
        custom_greeting=None,
    )
    cfg2 = configuration_for_org(org_mode_hi)
    assert cfg2.language == "hi"

    org_default_en = SimpleNamespace(
        voice_settings={"ai_voice_name": "aura-asteria-en", "ai_language_mode": "en_hi_bilingual"},
        ai_greeting_prompt=None,
        custom_greeting=None,
    )
    cfg3 = configuration_for_org(org_default_en)
    assert cfg3.language == "en"


def test_process_transcript_locks_hindi_for_devanagari_mixed_text():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="en",
        confidence=None,
        is_final=True,
        text="कोई है? Hospital?",
    )
    assert result.locked is True
    assert result.language == "hi"
    assert result.confidence >= 0.95

    controller2 = LanguageController(default_language="en")
    result2 = controller2.process_transcript(
        candidate_language=None,
        confidence=None,
        is_final=True,
        text="मुझे एक appointment करना है.",
    )
    assert result2.locked is True
    assert result2.language == "hi"
    assert result2.confidence >= 0.95


def test_process_transcript_locks_marathi_for_devanagari_marathi_text():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="en",
        confidence=None,
        is_final=True,
        text="मला डॉक्टरांना भेटायचे आहे",
    )
    assert result.locked is True
    assert result.language == "mr"
    assert result.confidence >= 0.95


def test_system_prompt_hindi_enforces_strict_language_lock():
    from app.services.voice.session.prompts import get_system_prompt

    prompt = get_system_prompt(clinic_name="Clinic Plus", tz_name="Asia/Kolkata", language="hi")
    assert "LOCKED CONVERSATION LANGUAGE: Hindi" in prompt
    assert "reply in English to English" not in prompt
    assert "CRITICAL LANGUAGE LOCK" in prompt
    assert "क्या मैं इसे बुक करूँ?" in prompt

    en_prompt = get_system_prompt(clinic_name="Clinic Plus", tz_name="Asia/Kolkata", language="en")
    assert "LOCKED CONVERSATION LANGUAGE" not in en_prompt
    assert "Shall I book it?" in en_prompt


def test_scenario_voice_filler_multilingual():
    from app.services.voice.session.prompts import get_scenario_filler

    hi_filler = get_scenario_filler("search_doctor_slots", language="hi")
    assert "कृपया" in hi_filler
    assert "Let me check" not in hi_filler

    en_filler = get_scenario_filler("search_doctor_slots", language="en")
    assert en_filler == "Let me check the available times for you."


def test_fast_pcm_mixing_numpy_and_fallback():
    import array

    from app.services.audio.circular_audio_buffer import mix_pcm_buffers

    arr_a = array.array("h", [1000, -2000, 30000])
    arr_b = array.array("h", [500, -1000, 10000])
    mixed_bytes = mix_pcm_buffers(arr_a.tobytes(), arr_b.tobytes())
    res = array.array("h")
    res.frombytes(mixed_bytes)
    assert res[0] == 1500
    assert res[1] == -3000
    assert res[2] == 32767


def test_process_transcript_awaits_more_speech_on_isolated_english_greeting():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello",
        is_end_of_turn=False,
    )
    assert result.locked is False
    assert result.reason == "awaiting_more_speech"
    assert controller.is_locked is False


def test_process_transcript_locks_indic_language_after_english_greeting():
    controller = LanguageController(default_language="en")
    first = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello",
        is_end_of_turn=False,
    )
    assert first.locked is False
    second = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello, నాకు రేపు అపాయింట్‌మెంట్ కావాలి",
        is_end_of_turn=False,
    )
    assert second.locked is True
    assert second.language == "te"
    assert controller.is_locked is True


def test_process_transcript_locks_english_on_full_sentence():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello, I would like to book an appointment with Dr. Sharma tomorrow",
        is_end_of_turn=False,
    )
    assert result.locked is True
    assert result.language == "en"
    assert controller.is_locked is True


def test_process_transcript_locks_english_at_end_of_turn_for_isolated_greeting():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello",
        is_end_of_turn=True,
    )
    assert result.locked is True
    assert result.language == "en"
    assert controller.is_locked is True


def test_process_transcript_overrides_english_lock_when_caller_speaks_hindi_in_subsequent_turn():
    controller = LanguageController(default_language="en")
    turn1 = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello",
        is_end_of_turn=True,
    )
    assert turn1.locked is True
    assert turn1.language == "en"

    turn2 = controller.process_transcript(
        candidate_language=None,
        confidence=1.0,
        is_final=True,
        text="कल cream रहेगा.",
        is_end_of_turn=True,
    )
    assert turn2.locked is True
    assert turn2.language == "hi"
    assert controller.locked_language == "hi"

    turn3 = controller.process_transcript(
        candidate_language=None,
        confidence=1.0,
        is_final=True,
        text="खुला रहेगा",
        is_end_of_turn=True,
    )
    assert turn3.locked is True
    assert turn3.language == "hi"
    assert controller.locked_language == "hi"


def test_process_transcript_force_mode_for_language_tester():
    controller = LanguageController(default_language="en")
    turn1 = controller.process_transcript(
        candidate_language="en",
        confidence=0.98,
        is_final=True,
        text="Hello.",
        is_end_of_turn=True,
        force=True,
    )
    assert turn1.language == "en"

    turn2 = controller.process_transcript(
        candidate_language=None,
        confidence=1.0,
        is_final=True,
        text="कल cream रहेगा.",
        is_end_of_turn=True,
        force=True,
    )
    assert turn2.language == "hi"

    turn3 = controller.process_transcript(
        candidate_language=None,
        confidence=1.0,
        is_final=True,
        text="నమస్కారం నాకు రేపు డాక్టర్‌తో అపాయింట్‌మెంట్ కావాలి",
        is_end_of_turn=True,
        force=True,
    )
    assert turn3.language == "te"

    turn4 = controller.process_transcript(
        candidate_language="en",
        confidence=0.95,
        is_final=True,
        text="Hello, I want to test English again tomorrow morning",
        is_end_of_turn=True,
        force=True,
    )
    assert turn4.language == "en"


def test_has_indic_script_detection():
    from app.services.voice.language.controller import has_indic_script

    assert has_indic_script("कल cream रहेगा.") is True
    assert has_indic_script("खुला रहेगा") is True
    assert has_indic_script("నమస్కారం") is True
    assert has_indic_script("வணக்கம்") is True
    assert has_indic_script("নমস্কার") is True
    assert has_indic_script("નમસ્તે") is True
    assert has_indic_script("ನಮಸ್ಕಾರ") is True
    assert has_indic_script("Hello") is False
    assert has_indic_script("Good morning doctor") is False


@pytest.mark.parametrize(
    "candidate,fragment",
    [
        ("en", "Wait a"),
        ("en", "I think"),
        ("en", "Excuse me"),
        ("hi", "नमस्कार"),
        ("hi", "हाँ"),
        ("es", "Sí"),
    ],
)
def test_mid_turn_openers_defer_detection_until_substantive_speech(candidate, fragment):
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language=candidate,
        confidence=0.95,
        is_final=True,
        text=fragment,
        is_end_of_turn=False,
    )
    assert result.locked is False
    assert result.provisional is True
    assert result.reason == "awaiting_more_speech"
    assert controller.is_locked is False


def test_mid_turn_chunks_aggregate_evidence_and_lock_when_substantive():
    controller = LanguageController(default_language="en")
    chunk1 = controller.process_transcript(
        candidate_language="es",
        confidence=0.90,
        is_final=True,
        text="Hola",
        is_end_of_turn=False,
    )
    assert chunk1.locked is False
    assert chunk1.reason == "awaiting_more_speech"

    chunk2 = controller.process_transcript(
        candidate_language="es",
        confidence=0.92,
        is_final=True,
        text="necesito una cita con el doctor mañana",
        is_end_of_turn=False,
    )
    assert chunk2.locked is False
    assert chunk2.reason == "unsupported_language"
    assert chunk2.candidate_language == "es"


def test_provisional_opener_turn1_allows_turn2_marathi_override():
    controller = LanguageController(default_language="en")
    turn1 = controller.process_transcript(
        candidate_language="en",
        confidence=0.96,
        is_final=True,
        text="Hello",
        is_end_of_turn=True,
    )
    assert turn1.locked is True
    assert turn1.provisional is True
    assert turn1.reason == "provisional_opener"
    assert controller.is_provisional is True
    assert controller.is_substantively_locked is False

    turn2 = controller.process_transcript(
        candidate_language="hi",
        confidence=0.89,
        is_final=True,
        text="मला उद्या सकाळी डॉक्टरांची अपॉइंटमेंट हवी आहे",
        is_end_of_turn=True,
    )
    assert turn2.locked is True
    assert turn2.provisional is False
    assert turn2.language == "mr"
    assert controller.is_substantively_locked is True


def test_english_words_with_substrings_not_misclassified_by_romanized_heuristics():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="en",
        confidence=0.86,
        is_final=True,
        text="I need to provide my details and understand the appointment schedule",
        is_end_of_turn=True,
    )
    assert result.locked is True
    assert result.language == "en"
    assert result.source == "deepgram"


def test_romanized_telugu_and_marathi_phrases_still_detected():
    te_result = LanguageController(default_language="en").process_transcript(
        candidate_language="en",
        confidence=0.80,
        is_final=True,
        text="namaskaram naku repu appointment kavali",
        is_end_of_turn=True,
    )
    assert te_result.locked is True
    assert te_result.language == "te"
    assert te_result.source == "utterance_heuristic"

    mr_result = LanguageController(default_language="en").process_transcript(
        candidate_language="en",
        confidence=0.80,
        is_final=True,
        text="mala udya sakali appointment havi ahe",
        is_end_of_turn=True,
    )
    assert mr_result.locked is True
    assert mr_result.language == "mr"
    assert mr_result.source == "utterance_heuristic"


def test_acoustic_whisper_overrides_deepgram_for_non_multi_regional_languages():
    controller = LanguageController(default_language="en")
    result = controller.process_transcript(
        candidate_language="hi",
        confidence=0.78,
        is_final=True,
        text="vanakkam doctor appointment",
        is_end_of_turn=True,
        acoustic_language="ta",
        acoustic_confidence=0.89,
        acoustic_text="வணக்கம் எனக்கு நாளை மருத்துவரை பார்க்க வேண்டும்",
    )
    assert result.locked is True
    assert result.language == "ta"
    assert result.source == "groq_whisper"
    assert result.confidence >= 0.89


def test_acoustic_low_confidence_noisy_speech_is_not_locked_as_english():
    controller = LanguageController(default_language="en", confidence_threshold=0.75)
    result = controller.process_transcript(
        candidate_language="en",
        confidence=0.42,
        is_final=True,
        text="uh mmm",
        is_end_of_turn=True,
        acoustic_language="en",
        acoustic_confidence=0.35,
        acoustic_text="",
    )
    assert result.locked is False
    assert result.reason == "low_confidence"
    assert controller.is_locked is False


@pytest.mark.parametrize("greeting", ["Hello doctor", "Good morning doctor"])
def test_greeting_with_doctor_stays_provisional_and_allows_turn2_switch(greeting):
    controller = LanguageController(default_language="en")
    mid_turn = controller.process_transcript(
        candidate_language="en",
        confidence=0.95,
        is_final=True,
        text=greeting,
        is_end_of_turn=False,
    )
    assert mid_turn.locked is False
    assert mid_turn.reason == "awaiting_more_speech"

    turn1 = controller.process_transcript(
        candidate_language="en",
        confidence=0.95,
        is_final=True,
        text=greeting,
        is_end_of_turn=True,
    )
    assert turn1.provisional is True
    assert turn1.reason == "provisional_opener"
    assert controller.is_substantively_locked is False

    turn2 = controller.process_transcript(
        candidate_language="en",
        confidence=0.91,
        is_final=True,
        text="నాకు రేపు డాక్టర్‌తో అపాయింట్‌మెంట్ కావాలి",
        is_end_of_turn=True,
    )
    assert turn2.locked is True
    assert turn2.provisional is False
    assert turn2.language == "te"
    assert controller.is_substantively_locked is True


def test_explicit_unsupported_switch_preserves_raw_candidate_code():
    controller = LanguageController(default_language="en")
    result = controller.switch_explicit_choice("fr-FR")
    assert result.locked is False
    assert result.reason == "unsupported_language"
    assert result.candidate_language == "fr"

    unmapped = controller.switch_explicit_choice("Swahili")
    assert unmapped.locked is False
    assert unmapped.reason == "unsupported_language"
    assert unmapped.candidate_language == "swahili"


def test_acoustic_whisper_overrides_high_confidence_deepgram_english_for_hindi_and_malayalam():
    hi_result = LanguageController(default_language="en").process_transcript(
        candidate_language="en",
        confidence=0.91,
        is_final=True,
        text="check one two three four",
        is_end_of_turn=True,
        acoustic_language="hi",
        acoustic_confidence=0.84,
        acoustic_text="मुझे कल सुबह अपॉइंटमेंट चाहिए",
    )
    assert hi_result.locked is True
    assert hi_result.language == "hi"
    assert "groq_whisper" in hi_result.source

    hi_roman = LanguageController(default_language="en").process_transcript(
        candidate_language="en",
        confidence=0.91,
        is_final=True,
        text="check one two three four",
        is_end_of_turn=True,
        acoustic_language="hi",
        acoustic_confidence=0.88,
        acoustic_text="",
    )
    assert hi_roman.locked is True
    assert hi_roman.language == "hi"
    assert hi_roman.source == "groq_whisper"

    ml_result = LanguageController(default_language="en").process_transcript(
        candidate_language="en",
        confidence=0.90,
        is_final=True,
        text="hello come see doctor today",
        is_end_of_turn=True,
        acoustic_language="ml",
        acoustic_confidence=0.86,
        acoustic_text="എനിക്ക് നാളെ ഡോക്ടറെ കാണണം",
    )
    assert ml_result.locked is False
    assert ml_result.reason == "unsupported_language"
    assert ml_result.candidate_language == "ml"
