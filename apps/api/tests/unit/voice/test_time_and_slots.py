from datetime import time

from app.services.voice.handlers.clinic_tool_handler import parse_time_str
from app.services.voice.workflow.router import _extract_time_tuple
from app.services.voice.workflow.spoken import select_offers


def test_extract_time_tuple_handles_informal_and_24h_phrases():
    assert _extract_time_tuple("half past four") == (4, 30)
    assert _extract_time_tuple("half past four pm") == (16, 30)
    assert _extract_time_tuple("quarter past ten") == (10, 15)
    assert _extract_time_tuple("quarter to five") == (4, 45)
    assert _extract_time_tuple("sixteen hundred") == (16, 0)
    assert _extract_time_tuple("0930") == (9, 30)


def test_parse_time_str_handles_compact_and_24h_formats():
    assert parse_time_str("3 PM") == time(15, 0)
    assert parse_time_str("1600") == time(16, 0)
    assert parse_time_str("half past four pm") == time(16, 30)


def test_select_offers_maps_morning_afternoon_evening_windows():
    slots = [
        {"time": "09:00", "available": True},
        {"time": "10:00", "available": True},
        {"time": "14:00", "available": True},
        {"time": "15:00", "available": True},
        {"time": "17:30", "available": True},
        {"time": "18:00", "available": True},
    ]

    morning, req_m = select_offers(slots, "morning")
    assert req_m is None
    assert [s["time"] for s in morning] == ["09:00", "10:00"]

    afternoon, req_a = select_offers(slots, "afternoon")
    assert req_a is None
    assert [s["time"] for s in afternoon] == ["14:00", "15:00"]

    evening, req_e = select_offers(slots, "evening")
    assert req_e is None
    assert [s["time"] for s in evening] == ["17:30", "18:00"]
