from datetime import datetime, timedelta
from itertools import pairwise
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from livekit.agents import llm, stt

from app.services.voice.language.acoustic_detector import TurnAudioCollector
from app.services.voice.language.controller import LanguageController
from app.services.voice.language.turn_coordinator import TurnLanguageCoordinator
from app.services.voice.providers.router import ProviderRoute
from app.services.voice.session.confirmation import matches_proposal_readback
from app.services.voice.session.filler_phrases import FILLER_PHRASES, FillerPicker
from app.services.voice.session.tools import ClinicVoiceAgent
from app.services.voice.workflow.spoken import (
    booked_reply,
    confirmation_intent,
    readback_reply,
    select_offers,
    slot_reply,
    spoken_time,
)

TZ = "Asia/Kolkata"


def _day(offset: int) -> str:
    return (datetime.now(ZoneInfo(TZ)).date() + timedelta(days=offset)).isoformat()


SLOTS = [
    {"time": "10:00 AM", "available": True},
    {"time": "10:30 AM", "available": True},
    {"time": "11:00 AM", "available": True},
]


def _search(slots, requested, date_offset=1):
    offers, requested_available = select_offers(slots, requested)
    return {
        "available": True,
        "target_date": _day(date_offset),
        "voice_offers": offers,
        "requested_time": requested,
        "requested_time_available": requested_available,
    }


def test_telugu_slot_reply_speaks_words_not_digits():
    reply = slot_reply(_search(SLOTS, "10:00"), "te", TZ)
    assert reply.startswith("రేపు ఉదయం పది గంటలకు")
    assert not any(ch.isdigit() for ch in reply)


def test_unavailable_request_offers_two_nearest_alternatives():
    reply = slot_reply(_search(SLOTS[1:], "10:00", date_offset=2), "te", TZ)
    assert "ఎల్లుండి" in reply
    assert "పదిన్నరకు" in reply and "పదకొండు గంటలకు" in reply


def test_unphraseable_cases_fall_back_to_llm():
    assert slot_reply(_search(SLOTS, "10:00", date_offset=20), "te", TZ) is None
    assert spoken_time("10:15", "te") is None
    assert spoken_time("10:15", "hi") == "10:15 AM"
    assert slot_reply(_search(SLOTS, "10:00"), "te", TZ, caller_name="Ravi Kumar") is None


def test_readback_is_accepted_by_confirmation_gate():
    proposal = {
        "first_name": "Ravule",
        "last_name": "Sharma",
        "slot_date": _day(1),
        "slot_time": "10:00 AM",
        "doctor_name": "",
        "booking_mode": "appointment",
    }
    for lang in ("te", "ta", "kn", "en", "hi"):
        spoken = readback_reply(proposal, lang, TZ)
        assert spoken and matches_proposal_readback(proposal, spoken), lang


def test_booked_reply_includes_named_doctor_only():
    details = {"patient_name": "Ravule Sharma", "slot_date": _day(1), "slot_time": "14:30"}
    assert "గారి దగ్గర" not in booked_reply({**details, "doctor_name": "Doctor"}, "te", TZ)
    assert "Dr Rao గారి దగ్గర" in booked_reply({**details, "doctor_name": "Dr Rao"}, "te", TZ)
    assert "మధ్యాహ్నం రెండున్నరకు" in booked_reply(details, "te", TZ)


def test_filler_picker_never_repeats_back_to_back():
    picker = FillerPicker()
    cues = [picker.pick("te", "search_doctor_slots", first=False) for _ in range(30)]
    assert all(a != b for a, b in pairwise(cues))
    assert set(cues) == set(FILLER_PHRASES["te"]["wait"])
    assert picker.pick("te", "confirm_appointment_booking", first=True) in FILLER_PHRASES["te"]["save"]


CONFIRMATION_CASES = {
    "en": {
        True: [
            "yes",
            "Yeah sure",
            "ok",
            "Okay, book it",
            "yes please book it",
            "sounds good",
            "go ahead please",
            "that's fine, thank you",
            "absolutely",
            "of course",
        ],
        False: ["no", "nope", "no thank you", "don't book it", "cancel it", "no, not now"],
        None: ["ok but in the evening", "yes for tomorrow", "what time is it", "yes no", "maybe", "can you repeat"],
    },
    "hi": {
        True: [
            "हाँ",
            "हां जी",
            "जी हाँ",
            "ठीक है",
            "हाँ बुक कर दीजिए",
            "बुक कर दो",
            "बुक कर दो ना",
            "बिल्कुल",
            "जरूर कर दीजिए",
            "हाँ ठीक है धन्यवाद",
            "haan ji",
            "theek hai",
            "haan book kar do",
        ],
        False: ["नहीं", "नहीं जी", "ना", "रहने दो", "मत करो", "nahi", "nahin ji"],
        None: ["हाँ लेकिन शाम को", "कल सुबह", "बुक मत करो ना हाँ", "क्या समय है", "ठीक है पर दस बजे"],
    },
    "mr": {
        True: ["हो", "होय", "हो चालेल", "ठीक आहे", "बुक करा", "हो करा", "नक्की", "बरोबर", "ho chalel", "हो करून टाका"],
        False: ["नको", "नाही", "नको करू", "करू नका", "nako"],
        None: ["हो पण संध्याकाळी", "उद्या सकाळी", "किती वाजता"],
    },
    "bn": {
        True: ["হ্যাঁ", "হ্যাঁ বুক করুন", "ঠিক আছে", "আচ্ছা", "করুন না", "অবশ্যই", "হ্যাঁ করে দিন", "ওকে ধন্যবাদ"],
        False: ["না", "না না", "করবেন না", "দরকার নেই", "লাগবে না"],
        None: ["হ্যাঁ কিন্তু বিকেলে", "কাল সকালে", "কটায়"],
    },
    "ta": {
        True: ["ஆம்", "ஆமா", "சரி", "சரிங்க", "புக் பண்ணுங்க", "சரி பண்ணுங்க", "கண்டிப்பா", "ஓகே நன்றி", "aama sari"],
        False: ["இல்லை", "வேண்டாம்", "வேணாம்", "பண்ண வேண்டாம்", "இல்ல சார்"],
        None: ["சரி ஆனால் மாலை", "நாளை காலை", "எத்தனை மணிக்கு"],
    },
    "te": {
        True: [
            "సరే.",
            "హా",
            "అవును",
            "సరే అండి బుక్ చేయండి",
            "బుక్ చేయండి",
            "అవును, బుక్ చేయండి ప్లీజ్",
            "అలాగే",
            "తప్పకుండా",
            "ఓకే థాంక్యూ",
            "కానివ్వండి",
            "sare andi",
        ],
        False: ["వద్దు", "వద్దండి, బుక్ చేయొద్దు", "లేదు", "వద్దు సార్", "చేయకండి"],
        None: ["సరే, కానీ సాయంత్రం", "అవును రేపు పది గంటలకు", "ఎన్ని గంటలకు", "సరే వద్దు"],
    },
    "kn": {
        True: ["ಹೌದು", "ಸರಿ", "ಆಯ್ತು", "ಹೌದು ಬುಕ್ ಮಾಡಿ", "ಬುಕ್ ಮಾಡಿಬಿಡಿ", "ಆಗಲಿ", "ಖಂಡಿತ", "ಹೂಂ ಸರಿ"],
        False: ["ಇಲ್ಲ", "ಬೇಡ", "ಬೇಡ ಸರ್", "ಮಾಡಬೇಡಿ"],
        None: ["ಸರಿ ಆದರೆ ಸಂಜೆ", "ನಾಳೆ ಬೆಳಿಗ್ಗೆ", "ಎಷ್ಟು ಗಂಟೆಗೆ"],
    },
    "gu": {
        True: ["હા", "હા જી", "બરાબર", "ઠીક છે", "બુક કરો", "હા કરી દો", "કરો ના", "ચાલશે", "સારું"],
        False: ["ના", "નહીં", "ના ભાઈ", "રહેવા દો"],
        None: ["હા પણ સાંજે", "કાલે સવારે", "કેટલા વાગ્યે"],
    },
}


@pytest.mark.parametrize(
    "language,text,expected",
    [
        (lang, text, expected)
        for lang, groups in CONFIRMATION_CASES.items()
        for expected, texts in groups.items()
        for text in texts
    ],
)
def test_confirmation_intent_every_offered_language(language, text, expected):
    assert confirmation_intent(text) is expected


def test_confirmation_cases_cover_every_offered_language():
    from app.services.audio.voice_configuration import PRIMARY_LANGUAGE_OPTIONS

    assert set(CONFIRMATION_CASES) == set(PRIMARY_LANGUAGE_OPTIONS)


@pytest.mark.parametrize(
    "text,expected",
    [
        (text, expected)
        for groups in CONFIRMATION_CASES.values()
        for expected, texts in groups.items()
        if expected is not None
        for text in texts
    ],
)
def test_booking_gate_agrees_with_certain_answers(text, expected):
    from app.services.voice.session.confirmation import is_explicit_confirmation

    assert is_explicit_confirmation(text) is expected


def _post_tool_ctx() -> llm.ChatContext:
    ctx = llm.ChatContext()
    ctx.add_message(role="user", content="రేపు పది గంటలకు అపాయింట్‌మెంట్")
    ctx.items.append(llm.FunctionCall(call_id="c1", name="search_doctor_slots", arguments="{}"))
    ctx.items.append(llm.FunctionCallOutput(call_id="c1", name="search_doctor_slots", output="{}", is_error=False))
    return ctx


@pytest.mark.asyncio
async def test_post_tool_turn_is_spoken_without_llm_call():
    agent = ClinicVoiceAgent(system_prompt="test", language="te")
    agent.clinic_tz = TZ
    agent.workflow.last_slot_search = _search(SLOTS, "10:00")
    agent.workflow.pending_slot_search_response = True

    async def must_not_run(*_a, **_k):
        raise AssertionError("LLM should not be called after a phraseable tool result")
        yield

    with patch("livekit.agents.voice.Agent.default.llm_node", side_effect=must_not_run):
        chunks = [c async for c in agent.llm_node(_post_tool_ctx(), [], SimpleNamespace(tool_choice=None))]
    assert len(chunks) == 1 and chunks[0].startswith("రేపు ఉదయం పది గంటలకు")
    assert agent.workflow.pending_slot_search_response is False


@pytest.mark.asyncio
async def test_failed_llm_attempt_retries_once_on_other_provider():
    agent = ClinicVoiceAgent(system_prompt="test", language="en")
    calls = {"n": 0}

    async def flaky(*_a, **_k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("request timed out")
        yield "Hello again"

    other = ProviderRoute(provider="groq", model="m", api_key="k", is_fallback=True, degraded=False)
    with (
        patch("livekit.agents.voice.Agent.default.llm_node", side_effect=flaky),
        patch("app.services.voice.providers.budget.reserve_llm", new_callable=AsyncMock),
        patch("app.services.voice.providers.budget.settle_llm", new_callable=AsyncMock),
        patch("app.services.voice.providers.router.provider_router.next_route", return_value=other),
        patch("app.services.voice.providers.llm_factory.build_llm_for_route", return_value=object()),
    ):
        chunks = [c async for c in agent.llm_node(llm.ChatContext(), [], SimpleNamespace(tool_choice=None))]
    assert chunks == ["Hello again"]
    assert calls["n"] == 2
    assert agent.provider == "groq" and agent.llm_plugin_provider == "groq"
    assert agent.workflow.service_unavailable is False


def _coordinator(default_language, controller, detector):
    return TurnLanguageCoordinator(
        call_mode="receptionist",
        default_language=default_language,
        language_controller=controller,
        audio_collector=TurnAudioCollector(),
        acoustic_detector=detector,
        stt_provider="deepgram",
        apply_switch=AsyncMock(),
        publish_event=lambda ev, **kw: None,
        can_evaluate_turn=lambda: True,
    )


def _msg(text):
    m = SimpleNamespace(id="m1", content=[text], transcript_confidence=None)
    m.text_content = lambda: text
    return m


@pytest.mark.asyncio
async def test_clinic_primary_locked_at_start_runs_no_lid():
    detector = SimpleNamespace(enabled=True, detect_language=AsyncMock())
    controller = LanguageController(default_language="te")
    controller.lock_explicit_choice("te", source="clinic_primary")
    assert controller.is_substantively_locked
    coord = _coordinator("te", controller, detector)
    coord._audio_collector.snapshot = lambda: (b"\x00" * 64000, 16000, 2.0, 0.2)
    text = "రేపు పొద్దున్న పది గంటలకి అపాయింట్‌మెంట్ బుక్ చేయండి"
    coord.on_stt_event(
        SimpleNamespace(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[SimpleNamespace(text=text, language="hi", confidence=0.95)],
        )
    )
    await coord.handle_user_turn(SimpleNamespace(), _msg(text))
    detector.detect_language.assert_not_called()
    coord._apply_switch.assert_not_called()
    assert controller.locked_language == "te"


@pytest.mark.asyncio
async def test_locked_language_only_changes_on_explicit_request():
    detector = SimpleNamespace(enabled=True, detect_language=AsyncMock())
    controller = LanguageController(default_language="te")
    controller.lock_explicit_choice("te")
    coord = _coordinator("te", controller, detector)
    await coord.handle_user_turn(SimpleNamespace(), _msg("రేపు అపాయింట్‌మెంట్ కావాలి"))
    await coord.handle_user_turn(SimpleNamespace(), _msg("ok thank you"))
    coord._apply_switch.assert_not_called()
    await coord.handle_user_turn(SimpleNamespace(), _msg("Hindi mein baat karo"))
    detector.detect_language.assert_not_called()
    coord._apply_switch.assert_awaited_once()
    assert coord._apply_switch.await_args.args[0] == "hi"
