import re
from typing import Any

AFFIRMATIVE_TERMS = {
    "yes",
    "yeah",
    "yep",
    "sure",
    "correct",
    "please",
    "confirm",
    "book it",
    "sounds good",
    "okay",
    "ok",
    "go ahead",
    "that works",
    "fine",
    "perfect",
    "definitely",
    "absolutely",
    "yes please",
    "yes book it",
}

NEGATIVE_TERMS = {
    "no",
    "nope",
    "cancel",
    "don't",
    "dont",
    "not that",
    "neither",
    "wrong",
    "change it",
    "nevermind",
    "never mind",
    "no thanks",
}

EMERGENCY_TERMS = {
    "chest pain",
    "can't breathe",
    "cannot breathe",
    "difficulty breathing",
    "not breathing",
    "stopped breathing",
    "seizure",
    "pregnancy complication",
    "pregnancy complications",
    "domestic violence",
    "poisoning",
    "severe bleeding",
    "bleeding heavily",
    "stroke",
    "unconscious",
    "heart attack",
    "overdose",
    "suicide",
    "dying",
    "emergency",
    "ambulance",
    "call 911",
    "call 112",
    "सीने में दर्द",
    "साँस नहीं",
    "सांस नहीं",
    "खून बह रहा",
    "बेहोश",
    "हार्ट अटैक",
    "दिल का दौरा",
    "आपात",
    "एम्बुलेंस",
    "ऐम्बुलेंस",
    "छातीत दुखत",
    "श्वास घेता येत नाही",
    "बेशुद्ध",
    "বুকে ব্যথা",
    "নিঃশ্বাস",
    "অ্যাম্বুলেন্স",
    "অজ্ঞান",
    "நெஞ்சு வலி",
    "மூச்சுத் திணறல்",
    "மயக்கம்",
    "ஆம்புலன்ஸ்",
    "ఛాతీ నొప్పి",
    "ఊపిరి ఆడటం లేదు",
    "అంబులెన్స్",
    "ಎದೆ ನೋವು",
    "ಉಸಿರಾಟ ಕಷ್ಟ",
    "ಆಂಬುಲೆನ್ಸ್",
    "છાતીમાં દુખાવો",
    "શ્વાસ",
    "એમ્બ્યુલન્સ",
}

TRANSFER_TERMS = {
    "speak to reception",
    "speak with reception",
    "talk to human",
    "speak to staff",
    "transfer me",
    "real person",
    "receptionist",
    "human operator",
    "talk to someone",
    "रिसेप्शन से बात",
    "रिसेप्शन",
    "असली व्यक्ति",
    "किसी से बात",
    "रिसेप्शनशी बोलायचे",
    "माणसाशी बोलायचे",
    "রিসেপশন",
    "কর্মীর সাথে কথা",
    "ரிசப்ஷன்",
    "மனிதர் உடன் பேச",
    "రిసెప్షన్",
    "మనిషితో మాట్లాడ",
    "ರಿಸೆಪ್ಶನ್",
    "ಮನುಷ್ಯರೊಂದಿಗೆ ಮಾತನಾಡ",
    "રિસેપ્શન",
    "વ્યક્તિ સાથે વાત",
}

FAREWELL_TERMS = {
    "goodbye",
    "bye",
    "that's all",
    "thats all",
    "thank you bye",
    "have a good day",
    "have a nice day",
    "no that's all",
    "no thats all",
    "that is all",
    "अलविदा",
    "धन्यवाद नमस्ते",
    "बस इतना ही",
    "बस इतना",
    "नमस्कार धन्यवाद",
    "बस इतकंच",
    "ধন্যবাদ বিদায়",
    "বিদায়",
    "এইটুকুই",
    "ধন্যবাদ",
    "நன்றி வணக்கம்",
    "அவ்வளவுதான்",
    "ధన్యవాదాలు వీడ్కోలు",
    "వీడ్కోలు",
    "అంతే",
    "ధన్యవాదాలు",
    "ಧನ್ಯವಾದ",
    "ಇಷ್ಟೇ",
    "આભાર",
    "બસ એટલું",
}

WORD_TO_NUMBER = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirty": "30",
    "fifteen": "15",
    "forty-five": "45",
}


def normalize_utterance(text: str) -> str:
    cleaned = re.sub(r"[^\w\s:ऀ-ॿঀ-৿઀-૿஀-௿ఀ-౿ಀ-೿]", " ", (text or "").lower())
    return " ".join(cleaned.split())


def match_yes_no(text: str) -> bool | None:
    from app.services.voice.language.localization import indic_yes_no

    indic = indic_yes_no(text)
    if indic is not None:
        return indic
    norm = normalize_utterance(text)
    if not norm:
        return None
    words = set(norm.split())
    has_aff = (
        norm in AFFIRMATIVE_TERMS
        or any(
            term in norm
            for term in (
                "book it",
                "sounds good",
                "go ahead",
                "yes please",
                "yes book",
                "yes cancel",
                "cancel it",
                "please cancel",
            )
        )
        or any(word in AFFIRMATIVE_TERMS for word in words)
    )
    neg_words = set(NEGATIVE_TERMS)
    if any(aff in norm for aff in ("yes cancel", "cancel it", "please cancel")):
        neg_words.discard("cancel")
    has_neg = (
        norm in neg_words
        or any(term in norm for term in ("never mind", "no thanks", "not that", "cancel that", "no cancel"))
        or any(word in neg_words for word in words)
        or "but" in words
    )
    if has_aff and not has_neg:
        return True
    if has_neg and not has_aff:
        return False
    if has_aff and has_neg:
        return False
    return None


def _apply_meridiem(hr: int, meridiem: str | None) -> int:
    if meridiem == "pm" and hr < 12:
        return hr + 12
    if meridiem == "am" and hr == 12:
        return 0
    return hr


_EXTRA_HOUR_WORDS = (
    ("twenty three", "23"),
    ("twenty two", "22"),
    ("twenty one", "21"),
    ("twenty", "20"),
    ("nineteen", "19"),
    ("eighteen", "18"),
    ("seventeen", "17"),
    ("sixteen", "16"),
    ("fifteen", "15"),
    ("fourteen", "14"),
    ("thirteen", "13"),
)


def _extract_time_tuple(val: str) -> tuple[int, int] | None:
    norm = val.lower().replace("-", " ")
    for word, num in _EXTRA_HOUR_WORDS:
        norm = re.sub(rf"\b{word}\b", num, norm)
    for word, num in WORD_TO_NUMBER.items():
        norm = re.sub(rf"\b{word}\b", num, norm)
    informal = re.search(r"\b(half\s+past|quarter\s+past|quarter\s+to)\s+(\d{1,2})\s*(am|pm)?\b", norm)
    if informal:
        kind, raw_hr, meridiem = informal.group(1), int(informal.group(2)), informal.group(3)
        hr = _apply_meridiem(raw_hr, meridiem)
        if "half" in kind:
            return (hr, 30)
        if "past" in kind:
            return (hr, 15)
        return ((hr - 1) % 24, 45)
    hundred = re.search(r"\b(\d{1,2})\s*hundred(?:\s*hours?)?\b", norm)
    if hundred:
        hr = int(hundred.group(1))
        if 0 <= hr <= 23:
            return (hr, 0)
    compact = re.search(r"\b(\d{2})(\d{2})\b", norm)
    if compact:
        hr, mn = int(compact.group(1)), int(compact.group(2))
        if 0 <= hr <= 23 and 0 <= mn <= 59:
            return (hr, mn)
    m = re.search(r"(\d{1,2})(?:[:\s](\d{2}))?\s*(am|pm)?", norm)
    if not m:
        return None
    hr = _apply_meridiem(int(m.group(1)), m.group(3))
    mn = int(m.group(2) or 0)
    return (hr, mn)


_FIRST_SLOT_PATTERNS = (
    "first",
    "the first",
    "number one",
    "1st",
    "पहला",
    "पहली",
    "पहिला",
    "पहिली",
    "প্রথম",
    "முதல்",
    "మొదటి",
    "మొదటిది",
    "ಮೊದಲ",
    "ಮೊದಲನೆ",
    "પહેલું",
    "પહેલો",
)
_SECOND_SLOT_PATTERNS = (
    "second",
    "the second",
    "number two",
    "2nd",
    "दूसरा",
    "दूसरी",
    "दुसरा",
    "दुसरी",
    "দ্বিতীয়",
    "இரண்டாம்",
    "இரண்டாவது",
    "రెండో",
    "రెండవ",
    "ಎರಡನೆ",
    "ಎರಡನೇ",
    "બીજું",
    "બીજો",
)


def match_offered_slot(text: str, candidate_slots: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not candidate_slots:
        return None
    norm = normalize_utterance(text)
    raw = (text or "").strip()
    if not norm and not raw:
        return None
    if any(p in norm or p in raw for p in _FIRST_SLOT_PATTERNS):
        return candidate_slots[0]
    if len(candidate_slots) > 1 and any(p in norm or p in raw for p in _SECOND_SLOT_PATTERNS):
        return candidate_slots[1]
    input_time = _extract_time_tuple(norm)
    for slot in candidate_slots:
        label = str(slot.get("label", ""))
        slot_time = _extract_time_tuple(label)
        if input_time and slot_time:
            if input_time == slot_time:
                return slot
            if input_time[0] % 12 == slot_time[0] % 12 and input_time[1] == slot_time[1]:
                return slot
        if normalize_utterance(label) in norm or norm in normalize_utterance(label):
            return slot
    return None


def match_emergency(text: str) -> bool:
    norm = normalize_utterance(text)
    raw = (text or "").lower()
    return any(term in norm for term in EMERGENCY_TERMS) or any(term in raw for term in EMERGENCY_TERMS)


def match_transfer(text: str) -> bool:
    norm = normalize_utterance(text)
    raw = (text or "").lower()
    return any(term in norm for term in TRANSFER_TERMS) or any(term in raw for term in TRANSFER_TERMS)


LATE_ARRIVAL_TERMS = {
    "running late",
    "will be late",
    "be late",
    "stuck in traffic",
    "delayed",
    "देर हो",
    "लेट हो",
    "उशीर",
    "দাঁড়িয়ে",
    "தாமதம்",
    "ఆలస్యం",
    "ತಡ",
    "મોડું",
}


def match_late_arrival(text: str) -> bool:
    norm = normalize_utterance(text)
    raw = (text or "").lower()
    return any(term in norm for term in LATE_ARRIVAL_TERMS) or any(term in raw for term in LATE_ARRIVAL_TERMS)


def match_farewell(text: str) -> bool:
    norm = normalize_utterance(text)
    raw = (text or "").lower()
    return any(term in norm for term in FAREWELL_TERMS) or any(term in raw for term in FAREWELL_TERMS)


_CANCEL_PATTERNS = (
    "cancel my appointment",
    "cancel appointment",
    "cancel booking",
    "अपॉइंटमेंट कैंसल",
    "अपॉइंटमेंट रद्द",
    "कैंसल कर दो",
    "रद्द कर दो",
    "अपॉइंटमेंट रद्द करा",
    "रद्द करायचे",
    "অ্যাপয়েন্টমেন্ট বাতিল",
    "বাতিল করুন",
    "அப்பாய்ன்ட்மெண்ட் ரத்து",
    "ரத்து செய்",
    "అపాయింట్‌మెంట్ రద్దు",
    "రద్దు చేయండి",
    "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ರದ್ದು",
    "ರದ್ದು ಮಾಡಿ",
    "અપોઇન્ટમેન્ટ રદ",
    "રદ કરો",
)

_RESCHEDULE_PATTERNS = (
    "reschedule",
    "reschedule appointment",
    "change my appointment",
    "move my appointment",
    "अपॉइंटमेंट बदल",
    "समय बदल",
    "दूसरा दिन",
    "वेळ बदल",
    "दुसरा दिवस",
    "অ্যাপয়েন্টমেন্ট পরিবর্তন",
    "সময় পরিবর্তন",
    "நேரம் மாற்ற",
    "வேறு நாள்",
    "సమయం మార్చ",
    "వేరే రోజు",
    "తేదీ మార్చ",
    "మార్చగలవా",
    "మార్చాలి",
    "రీషెడ్యూల్",
    "షుడేవలు",
    "స్కడియంట్",
    "ಸಮಯ ಬದಲಾಯಿಸ",
    "ಬೇರೆ ದಿನ",
    "સમય બદલ",
    "બીજો દિવસ",
)


def match_cancellation(text: str) -> bool:
    norm = normalize_utterance(text)
    raw = text or ""
    return any(p in norm for p in _CANCEL_PATTERNS) or any(p in raw for p in _CANCEL_PATTERNS)


def match_reschedule(text: str) -> bool:
    norm = normalize_utterance(text)
    raw = text or ""
    return any(p in norm for p in _RESCHEDULE_PATTERNS) or any(p in raw for p in _RESCHEDULE_PATTERNS)


_EXISTING_CHANGE_LATIN = ("change", "move", "reschedule", "shift", "different time")
_EXISTING_CHANGE_INDIC = ("बदल", "বদল", "மாற்ற", "మార్చ", "ಬದಲ", "બદલ")
_EXISTING_ANOTHER_LATIN = ("another", "new one", "one more", "also book", "book again", "second", "extra")
_EXISTING_ANOTHER_INDIC = (
    "एक और",
    "दूसरी",
    "नई",
    "और एक",
    "आणखी एक",
    "दुसरी",
    "नवीन",
    "আরেকটা",
    "আরেকটি",
    "নতুন",
    "আরও একটা",
    "இன்னொன்று",
    "இன்னொரு",
    "புதிய",
    "ఇంకొకటి",
    "మరొకటి",
    "కొత్త",
    "ಇನ್ನೊಂದು",
    "ಹೊಸ",
    "બીજી",
    "નવી",
    "એક વધુ",
)
_EXISTING_KEEP_LATIN = ("keep", "leave it", "that's fine", "its fine", "no")
_EXISTING_KEEP_INDIC = (
    "रहने दो",
    "वही",
    "नहीं",
    "राहू द्या",
    "नको",
    "नाही",
    "থাক",
    "না",
    "இருக்கட்டும்",
    "வேண்டாம்",
    "இல்லை",
    "ఉంచండి",
    "వద్దు",
    "లేదు",
    "ಇರಲಿ",
    "ಬೇಡ",
    "ಇಲ್ಲ",
    "રહેવા દો",
    "ના",
)


def _match_latin_terms(norm: str, terms: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(t)}\b", norm) for t in terms)


def _match_indic_terms(raw: str, norm: str, terms: tuple[str, ...]) -> bool:
    return any(t in raw or t in norm for t in terms)


def classify_existing_choice(text: str) -> str | None:
    norm = normalize_utterance(text)
    raw = text or ""
    if not norm and not raw.strip():
        return None
    if (
        match_reschedule(text)
        or _match_latin_terms(norm, _EXISTING_CHANGE_LATIN)
        or _match_indic_terms(raw, norm, _EXISTING_CHANGE_INDIC)
    ):
        return "change"
    if _match_latin_terms(norm, _EXISTING_ANOTHER_LATIN) or _match_indic_terms(raw, norm, _EXISTING_ANOTHER_INDIC):
        return "another"
    if _match_latin_terms(norm, _EXISTING_KEEP_LATIN) or _match_indic_terms(raw, norm, _EXISTING_KEEP_INDIC):
        return "keep"
    return None


_FAQ_PATTERNS: dict[str, tuple[str, ...]] = {
    "hours": (
        "what are your hours",
        "what time do you open",
        "closing time",
        "opening hours",
        "when are you open",
        "समय क्या",
        "कब खुलते",
        "क्लिनिक टाइमिंग",
        "खुलने का समय",
        "क्लिनिक कधी उघडते",
        "वेळ काय",
        "ক্লিনিক কখন",
        "সময় কী",
        "என்ன நேரம்",
        "எப்போது திறக்கும்",
        "ఎప్పుడు తెరుస్తారు",
        "సమయం ఏంటి",
        "ಯಾವಾಗ ತೆರೆಯುತ್ತೀರಿ",
        "ಸಮಯ ಏನು",
        "કયો સમય",
        "ક્યારે ખુલે",
    ),
    "location": (
        "where are you located",
        "clinic address",
        "what is your address",
        "how to get there",
        "directions",
        "पता क्या",
        "कहाँ है",
        "कहां है",
        "कैसे पहुँच",
        "पत्ता काय",
        "कुठे आहे",
        "ঠিকানা",
        "কোথায়",
        "முகவரி",
        "எங்கே",
        "చిరునామా",
        "ఎక్కడ",
        "ವಿಳಾಸ",
        "ಎಲ್ಲಿ",
        "સરનામું",
        "ક્યાં",
    ),
    "phone": (
        "phone number",
        "contact number",
        "call reception",
        "फोन नंबर",
        "संपर्क नंबर",
        "क्लिनिक का नंबर",
        "फोन नंबर",
        "संपर्क",
        "ফোন নম্বর",
        "যোগাযোগ",
        "தொலைபேசி எண்",
        "தொடர்பு எண்",
        "ఫోన్ నంబర్",
        "సంప్రదింపు",
        "ಫೋನ್ ಸಂಖ್ಯೆ",
        "ಸಂಪರ್ಕ",
        "ફોન નંબર",
        "સંપર્ક",
    ),
    "fee": (
        "consultation fee",
        "how much is consultation",
        "cost of appointment",
        "doctor fee",
        "appointment fee",
        "फीस",
        "शुल्क",
        "कितनी",
        "डॉक्टर फीस",
        "शुल्क किती",
        "फी किती",
        "ফি",
        "খরচ",
        "கட்டணம்",
        "ஃபீஸ்",
        "எவ்வளவு",
        "ఫీజు",
        "ఎంత",
        "ಶುಲ್ಕ",
        "ಫೀ",
        "ಎಷ್ಟು",
        "ફી",
        "કેટલું",
    ),
    "emergency": (
        "emergency contact",
        "urgent help",
        "ambulance number",
        "आपातकालीन",
        "एम्बुलेंस नंबर",
        "तुरंत मदद",
        "আপৎকালীন",
        "অ্যাম্বুলেন্স",
        "அவசர",
        "ஆம்புலன்ஸ் எண்",
        "అత్యవసర",
        "అంబులెన్స్ నంబర్",
        "ತುರ್ತು",
        "ಆಂಬುಲೆನ್ಸ್ ಸಂಖ್ಯೆ",
        "કટોકટી",
        "એમ્બ્યુલન્સ",
    ),
}


def match_faq(text: str) -> str | None:
    norm = normalize_utterance(text)
    raw = text or ""
    if not norm and not raw:
        return None
    for key, patterns in _FAQ_PATTERNS.items():
        if any(p in norm for p in patterns) or any(p in raw for p in patterns):
            return key
    return None
