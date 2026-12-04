import pytest

from app.services.voice.session.confirmation import (
    ConfirmationGate,
    is_explicit_confirmation,
    matches_proposal_readback,
)
from app.services.voice.workflow.router import match_emergency, match_farewell, match_transfer

TEST_PROPOSALS = {
    "te": {
        "proposal": {
            "first_name": "Venkata",
            "last_name": "Rao",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "వెంకట రావు గారూ, రేపు ఉదయం పది గంటలకు డాక్టర్ సారా జెంకిన్స్‌తో అపాయింట్‌మెంట్. నేను బుక్ చేయనా?",
        "affirmative": "అవును, బుక్ చేయండి",
        "affirmative_roman": "avunu book cheyandi",
        "negative": "లేదు, బుక్ చేయవద్దు",
    },
    "ta": {
        "proposal": {
            "first_name": "Karthik",
            "last_name": "Subramanian",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "11:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "கார்த்திக் சுப்ரமணியன், நாளை காலை பதினொரு மணிக்கு டாக்டர் சாரா ஜென்கின்ஸுடன் அப்பாயிண்ட்மென்ட். நான் பதிவு செய்யவா?",
        "affirmative": "ஆம், பதிவு செய்யுங்கள்",
        "affirmative_roman": "aam padhivu seiyungal",
        "negative": "இல்லை, பதிவு செய்ய வேண்டாம்",
    },
    "kn": {
        "proposal": {
            "first_name": "Prajwal",
            "last_name": "Gowda",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "ಪ್ರಜ್ವಲ್ ಗೌಡ, ನಾಳೆ ಬೆಳಿಗ್ಗೆ ಹತ್ತು ಗಂಟೆಗೆ ಡಾಕ್ಟರ್ ಸಾರಾ ಜೆಂಕಿನ್ಸ್ ಅವರೊಂದಿಗೆ ಅಪಾಯಿಂಟ್ಮೆಂಟ್. ನಾನು ಬುಕ್ ಮಾಡಲೇ?",
        "affirmative": "ಹೌದು, ಬುಕ್ ಮಾಡಿ",
        "affirmative_roman": "houdu book maadi",
        "negative": "ಇಲ್ಲ, ಬುಕ್ ಮಾಡಬೇಡಿ",
    },
    "gu": {
        "proposal": {
            "first_name": "Bhavin",
            "last_name": "Patel",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "ભાવિન પટેલ, કાલે સવારે દસ વાગ્યે ડૉક્ટર સારા જેન્કિન્સ સાથે અપોઇન્ટમેન્ટ. શું હું બુક કરું?",
        "affirmative": "હા, બુક કરો",
        "affirmative_roman": "ha book karo",
        "negative": "ના, બુક ન કરો",
    },
    "bn": {
        "proposal": {
            "first_name": "Anirban",
            "last_name": "Chatterjee",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "অনির্বাণ চ্যাটার্জি, কাল সকাল দশটায় ডাক্তার সারা জেনকিন্সের সাথে অ্যাপয়েন্টমেন্ট। আমি কি বুক করব?",
        "affirmative": "হ্যাঁ, বুক করুন",
        "affirmative_roman": "hyan book korun",
        "negative": "না, বুক করবেন না",
    },
    "mr": {
        "proposal": {
            "first_name": "Siddharth",
            "last_name": "Kulkarni",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "सिद्धार्थ कुलकर्णी, उद्या सकाळी दहा वाजता डॉक्टर सारा जेन्किन्स यांच्याकडे अपॉइंटमेंट. मी ती बुक करू का?",
        "affirmative": "हो, बुक करा",
        "affirmative_roman": "ho book kara",
        "negative": "नाही, नको बुक करू",
    },
    "hi": {
        "proposal": {
            "first_name": "Aarav",
            "last_name": "Sharma",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "आरव शर्मा जी, कल सुबह दस बजे डॉक्टर सारा जेंकिंस के साथ अपॉइंटमेंट है। क्या मैं इसे बुक करूँ?",
        "affirmative": "हाँ, बुक कर दीजिए",
        "affirmative_roman": "haan book kar do",
        "negative": "नहीं, बुक मत करो",
    },
    "en": {
        "proposal": {
            "first_name": "James",
            "last_name": "Smith",
            "doctor_name": "Dr. Sarah Jenkins",
            "slot_date": "2026-11-17",
            "slot_time": "10:00 AM",
            "booking_mode": "appointment",
        },
        "readback": "I have James Smith tomorrow at 10:00 AM with Dr. Sarah Jenkins. Shall I confirm your appointment?",
        "affirmative": "yes please book it",
        "affirmative_roman": "yes please book it",
        "negative": "no don't book it",
    },
}


@pytest.mark.parametrize("lang", list(TEST_PROPOSALS.keys()))
def test_matches_proposal_readback_in_all_languages(lang):
    item = TEST_PROPOSALS[lang]
    assert matches_proposal_readback(item["proposal"], item["readback"]) is True


@pytest.mark.parametrize("lang", list(TEST_PROPOSALS.keys()))
def test_is_explicit_confirmation_native_and_roman_in_all_languages(lang):
    item = TEST_PROPOSALS[lang]
    assert is_explicit_confirmation(item["affirmative"]) is True
    assert is_explicit_confirmation(item["affirmative_roman"]) is True
    assert is_explicit_confirmation(item["negative"]) is False


@pytest.mark.parametrize("lang", list(TEST_PROPOSALS.keys()))
def test_full_confirmation_gate_lifecycle_in_all_languages(lang):
    item = TEST_PROPOSALS[lang]
    gate = ConfirmationGate()
    gate.observe("turn_1", "I need an appointment")
    gate.propose(item["proposal"])
    gate.readback("turn_2", item["readback"])
    gate.observe("turn_3", item["affirmative"])
    assert gate.permits(item["proposal"]) is True

    gate_negative = ConfirmationGate()
    gate_negative.observe("turn_1", "I need an appointment")
    gate_negative.propose(item["proposal"])
    gate_negative.readback("turn_2", item["readback"])
    gate_negative.observe("turn_3", item["negative"])
    assert gate_negative.permits(item["proposal"]) is False


def test_emergency_and_farewell_match_across_indic():
    assert match_emergency("నాకు తీవ్రమైన ఛాతీ నొప్పి ఉంది") is True
    assert match_emergency("நெஞ்சு வலி அதிகமாக உள்ளது") is True
    assert match_emergency("छातीत दुखत आहे") is True
    assert match_farewell("ధన్యవాదాలు, వీడ్కోలు") is True
    assert match_farewell("நன்றி, வணக்கம்") is True
    assert match_transfer("రిసెప్షన్‌తో మాట్లాడాలి") is True
    assert match_transfer("ரிசப்ஷன் உடன் பேச வேண்டும்") is True
