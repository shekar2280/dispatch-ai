from __future__ import annotations

import pytest

from app.services.voice.workflow.router import (
    match_cancellation,
    match_emergency,
    match_faq,
    match_farewell,
    match_reschedule,
    match_transfer,
)


@pytest.mark.parametrize(
    "text",
    [
        "I need to cancel my appointment",
        "अपॉइंटमेंट कैंसल कर दो",
        "अपॉइंटमेंट रद्द करायचे आहे",
        "অ্যাপয়েন্টমেন্ট বাতিল করুন",
        "அப்பாய்ன்ட்மெண்ட் ரத்து செய்",
        "అపాయింట్‌మెంట్ రద్దు చేయండి",
        "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ರದ್ದು ಮಾಡಿ",
        "અપોઇન્ટમેન્ટ રદ કરો",
    ],
)
def test_match_cancellation_covers_indic(text: str) -> None:
    assert match_cancellation(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "please reschedule my visit",
        "अपॉइंटमेंट बदल देंगे",
        "वेळ बदला",
        "অ্যাপয়েন্টমেন্ট পরিবর্তন",
        "நேரம் மாற்ற வேண்டும்",
        "సమయం మార్చండి",
        "ಸಮಯ ಬದಲಾಯಿಸಿ",
        "સમય બદલો",
    ],
)
def test_match_reschedule_covers_indic(text: str) -> None:
    assert match_reschedule(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "severe chest pain",
        "सीने में दर्द हो रहा है",
        "छातीत दुखत आहे",
        "বুকে ব্যথা",
        "நெஞ்சு வலி",
        "ఛాతీ నొప్పి",
        "ಎದೆ ನೋವು",
        "છાતીમાં દુખાવો",
    ],
)
def test_match_emergency_covers_indic(text: str) -> None:
    assert match_emergency(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "please transfer me to reception",
        "रिसेप्शन से बात करनी है",
        "ரிசப்ஷன் உடன் பேச",
        "રિસેપ્શન સાથે વાત",
    ],
)
def test_match_transfer_covers_indic(text: str) -> None:
    assert match_transfer(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "goodbye",
        "धन्यवाद, नमस्ते",
        "ধন্যবাদ, বিদায়",
        "நன்றி, வணக்கம்",
        "ధన్యవాదాలు, వీడ్కోలు",
        "આભાર",
    ],
)
def test_match_farewell_covers_indic(text: str) -> None:
    assert match_farewell(text) is True


@pytest.mark.parametrize(
    "text,expected_key",
    [
        ("what are your hours", "hours"),
        ("क्लिनिक कब खुलते हैं", "hours"),
        ("ভিজিটিং সময় কী", "hours"),
        ("where are you located", "location"),
        ("क्लिनिक का पता क्या है", "location"),
        ("முகவரி என்ன", "location"),
        ("phone number please", "phone"),
        ("फोन नंबर बताओ", "phone"),
        ("consultation fee", "fee"),
        ("फीस कितनी है", "fee"),
        ("கட்டணம் எவ்வளவு", "fee"),
    ],
)
def test_match_faq_covers_indic(text: str, expected_key: str) -> None:
    assert match_faq(text) == expected_key


@pytest.mark.parametrize(
    "text",
    [
        "I want to book an appointment",
        "when can I see the doctor",
        "hello there",
        "यह कोई बात नहीं है",
    ],
)
def test_matchers_do_not_fire_on_unrelated(text: str) -> None:
    assert not match_cancellation(text)
    assert not match_reschedule(text)
    assert not match_emergency(text)
    assert not match_transfer(text)
    assert not match_farewell(text)
