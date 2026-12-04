from __future__ import annotations

import types

import pytest

from app.services.voice.session.prompts import (
    build_state_summary,
    get_system_prompt,
)


class _FakeStage:
    def __init__(self, value: str) -> None:
        self.value = value


def _workflow(**attrs):
    stub = types.SimpleNamespace(
        stage=_FakeStage("intake"),
        caller_name=None,
        patient_verified=False,
        target_date=None,
        target_time=None,
        preferred_doctor=None,
        booking_confirmed=False,
        last_slot_search=None,
    )
    for key, value in attrs.items():
        setattr(stub, key, value)
    return stub


def _confirmation(proposal=None):
    return types.SimpleNamespace(proposal=proposal)


def test_state_summary_empty_when_nothing_to_report() -> None:
    assert build_state_summary(_workflow(stage=_FakeStage("")), _confirmation()) == ""


def test_state_summary_includes_stage_and_caller() -> None:
    wf = _workflow(stage=_FakeStage("slot_selection"), caller_name="Asha Kumar")
    out = build_state_summary(wf, _confirmation())
    assert out.startswith("STATE: ")
    assert "stage=slot_selection" in out
    assert "caller=Asha Kumar" in out


def test_state_summary_includes_pending_booking_from_proposal() -> None:
    proposal = {
        "first_name": "Asha",
        "last_name": "Kumar",
        "slot_date": "2026-11-20",
        "slot_time": "4:00 PM",
    }
    out = build_state_summary(_workflow(), _confirmation(proposal))
    assert "pending_booking=Asha Kumar 2026-11-20 4:00 PM" in out


def test_state_summary_notes_booking_confirmed() -> None:
    out = build_state_summary(
        _workflow(booking_confirmed=True, target_date="2026-11-20", target_time="16:00"),
        _confirmation(),
    )
    assert "booking_confirmed=true" in out
    assert "target=2026-11-20 16:00" in out


def test_state_summary_includes_offer_labels_truncated() -> None:
    offers = [
        {"label": "10:00 AM"},
        {"label": "3:00 PM"},
        {"label": "5:00 PM"},
    ]
    out = build_state_summary(
        _workflow(last_slot_search={"offers": offers}),
        _confirmation(),
    )
    assert "offers=10:00 AM|3:00 PM" in out
    assert "5:00 PM" not in out


def test_state_summary_honors_outcome_tracker_caller_fallback() -> None:
    out = build_state_summary(
        _workflow(),
        _confirmation(),
        outcome_tracker={"caller_name": "From Tracker"},
    )
    assert "caller=From Tracker" in out


@pytest.mark.parametrize("language", ["en", "hi", "ta", "te"])
def test_system_prompt_is_compact_and_contains_core_rules(language: str) -> None:
    prompt = get_system_prompt(
        clinic_name="Test Clinic",
        tz_name="Asia/Kolkata",
        language=language,
    )
    max_chars = 3000 if language == "en" else 3600
    assert len(prompt) < max_chars, f"prompt grew to {len(prompt)} chars for {language}"
    assert "deflect_emergency" in prompt
    assert "confirm_appointment_booking" in prompt
    assert "transfer_to_reception" in prompt
    assert "end_call" in prompt
