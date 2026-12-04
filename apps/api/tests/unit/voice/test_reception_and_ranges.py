from types import SimpleNamespace

import pytest

from app.services.voice.language.controller import foreign_script_language
from app.services.voice.language.localization import GUARD_PHRASES, TRANSFER_PHRASES
from app.services.voice.language.locked_guard import LockedLanguageGuard
from app.services.voice.transfer import build_transfer_summary
from app.services.voice.workflow.spoken import free_ranges, slot_reply, spoken_ranges
from app.services.voice.workflow.state import VoiceWorkflowState

TAMIL = "எனக்கு நாளை டாக்டரை பார்க்க வேண்டும்"
MALAYALAM = "എനിക്ക് നാളെ ഡോക്ടറെ കാണണം"
TELUGU = "నాకు రేపు డాక్టర్ అపాయింట్‌మెంట్ కావాలి"
OFFERED = ("en", "hi", "bn", "gu", "kn", "mr", "ta", "te")

SLOTS = [
    {"time": t, "available": True, "session": s}
    for t, s in [
        ("9:00 AM", "morning"),
        ("9:30 AM", "morning"),
        ("12:00 PM", "morning"),
        ("6:00 PM", "evening"),
        ("8:00 PM", "evening"),
    ]
]


def test_free_ranges_group_by_session():
    assert free_ranges(SLOTS) == [
        {"session": "morning", "start": "9 AM", "end": "12 PM"},
        {"session": "evening", "start": "6 PM", "end": "8 PM"},
    ]


@pytest.mark.parametrize("lang", OFFERED)
def test_no_time_named_gets_ranges_not_a_slot_list(lang):
    reply = slot_reply(
        {
            "available": True,
            "target_date": "2099-01-01",
            "voice_offers": [{"time": "9:00 AM"}],
            "free_ranges": free_ranges(SLOTS),
            "requested_time": None,
            "requested_time_available": None,
        },
        lang,
        None,
    )
    assert reply
    assert spoken_ranges(free_ranges(SLOTS), lang) in reply


def test_day_part_request_only_gives_that_range():
    reply = slot_reply(
        {
            "available": True,
            "target_date": "2099-01-01",
            "voice_offers": [{"time": "6:00 PM"}],
            "free_ranges": free_ranges(SLOTS),
            "requested_time": "evening",
            "requested_time_available": None,
        },
        "en",
        None,
    )
    assert "6 PM to 8 PM" in reply
    assert "9 AM" not in reply


def test_indic_ranges_use_from_to_forms():
    ranges = [{"start": "9 AM", "end": "12 PM"}]
    assert "గంటల నుండి" in spoken_ranges(ranges, "te")
    assert "மணி முதல்" in spoken_ranges(ranges, "ta")


def test_foreign_script_detection():
    assert foreign_script_language(TAMIL, "te") == "ta"
    assert foreign_script_language(TELUGU, "te") is None
    assert foreign_script_language("I want an appointment", "te") is None
    assert foreign_script_language(MALAYALAM, "kn") == "ml"


def test_guard_asks_before_switching_and_switches_on_yes():
    guard = LockedLanguageGuard()
    assert guard.on_turn(TAMIL, "ta").action == "confirm_switch"
    action = guard.on_turn("yes", None)
    assert (action.action, action.language) == ("switch", "ta")


def test_guard_switches_when_caller_keeps_speaking_it():
    guard = LockedLanguageGuard()
    guard.on_turn(TAMIL, "ta")
    assert guard.on_turn(TAMIL, "ta").action == "switch"


def test_guard_stays_on_no():
    guard = LockedLanguageGuard()
    guard.on_turn(TAMIL, "ta")
    assert guard.on_turn("no", None).action == "stay"
    assert guard.on_turn("I want tomorrow", None).action == "noop"


def test_guard_offers_then_transfers_unsupported_language():
    guard = LockedLanguageGuard()
    assert guard.on_turn(MALAYALAM, "ml").action == "offer_reception"
    assert guard.on_turn(MALAYALAM, "ml").action == "transfer"


def test_guard_resets_unsupported_count_after_understood_turn():
    guard = LockedLanguageGuard()
    guard.on_turn(MALAYALAM, "ml")
    guard.on_turn("okay tomorrow morning", None)
    assert guard.on_turn(MALAYALAM, "ml").action == "offer_reception"


@pytest.mark.parametrize("lang", OFFERED)
def test_guard_and_transfer_phrases_cover_offered_languages(lang):
    assert set(GUARD_PHRASES[lang]) == {"confirm_switch", "stay", "unsupported_offer"}
    assert set(TRANSFER_PHRASES[lang]) == {"connecting", "hold", "unavailable"}


def _agent(**workflow_fields):
    workflow = VoiceWorkflowState()
    for key, value in workflow_fields.items():
        setattr(workflow, key, value)
    return SimpleNamespace(workflow=workflow, confirmation=SimpleNamespace(proposal=None), language="te")


def test_transfer_summary_has_three_clear_points():
    agent = _agent(
        intent="reschedule",
        caller_name="Priya Sahu",
        chief_complaint="fever",
        last_slot_search={
            "available": True,
            "target_date": "2026-12-05",
            "free_ranges": [{"start": "9 AM", "end": "12 PM"}],
            "requested_time": "6 PM",
            "requested_time_available": False,
        },
    )
    summary = build_transfer_summary(agent, "unsupported_language")
    assert len(summary) == 3
    assert summary[0] == "Priya Sahu wants reschedule an appointment (fever); speaking Telugu."
    assert "Checked 2026-12-05: free 9 AM-12 PM; asked for 6 PM (not free)" in summary[1]
    assert "language the AI does not support" in summary[2]


def test_transfer_summary_flags_unsaved_booking():
    agent = _agent()
    agent.confirmation.proposal = {
        "first_name": "Ravi",
        "last_name": "Sahu",
        "slot_date": "2026-12-05",
        "slot_time": "10:00 AM",
    }
    summary = build_transfer_summary(agent, "backend_unavailable")
    assert "NOT booked yet" in summary[1]
    assert summary[0].startswith("Ravi Sahu")
