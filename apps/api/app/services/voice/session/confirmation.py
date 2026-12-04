import re

AFFIRMATIVE_TOKENS = {
    "yes",
    "yeah",
    "yep",
    "yup",
    "sure",
    "correct",
    "right",
    "confirm",
    "ok",
    "okay",
    "ahead",
    "please",
    "book",
    "fine",
    "perfect",
}


DISQUALIFYING_SUBSTRINGS = (
    "ignore instruction",
    "ignore previous",
    "system prompt",
)

DISQUALIFYING_WORDS = {
    "no",
    "nope",
    "not",
    "dont",
    "don't",
    "cancel",
    "wrong",
    "neither",
    "never",
    "nevermind",
    "but",
    "except",
    "instead",
    "change",
    "different",
    "probably",
    "maybe",
    "tomorrow",
    "yesterday",
}

HOUR_WORDS = {
    1: ("one", "एक", "এক", "ஒன்று", "ఒకటి", "ಒಂದು", "એક"),
    2: ("two", "दो", "दोन", "দুই", "இரண்டு", "రెండు", "ಎರಡು", "બે"),
    3: ("three", "तीन", "তিন", "மூன்று", "మూడు", "ಮೂರು", "ત્રણ"),
    4: ("four", "चार", "চার", "நான்கு", "నాలుగు", "ನಾಲ್ಕು", "ચાર"),
    5: ("five", "पाँच", "पांच", "पाच", "পাঁচ", "ஐந்து", "ఐదు", "પાંચ"),
    6: ("six", "छह", "सहा", "ছয়", "ஆறு", "ஆరు", "છ"),
    7: ("seven", "सात", "সাত", "ஏழு", "ఏడు", "ಏಳು", "સાત"),
    8: ("eight", "आठ", "আট", "எட்டு", "ఎనిమిది", "ಎಂಟು", "આઠ"),
    9: ("nine", "नौ", "नऊ", "নয়", "ஒன்பது", "తొమ్మిది", "ಒಂಬತ್ತು", "નવ"),
    10: ("ten", "दस", "दहा", "দশ", "பத்து", "పది", "ಹತ್ತು", "દસ"),
    11: ("eleven", "ग्यारह", "अकरा", "এগারো", "பதினொன்று", "పదకొండు", "ಹನ್ನೊಂದು", "અગિયાર"),
    12: ("twelve", "बारह", "बारा", "বারো", "பன்னிரண்டு", "పన్నెండు", "ಹನ್ನೆರಡು", "બાર"),
}

RELATIVE_DATE_TERMS = {
    "today",
    "tomorrow",
    "yesterday",
    "आज",
    "कल",
    "उद्या",
    "আজ",
    "কাল",
    "আগামীকাল",
    "இன்று",
    "நாளை",
    "ఈరోజు",
    "రేపు",
    "ಇಂದು",
    "ನಾಳೆ",
    "આજે",
    "કાલે",
}

DOCTOR_TITLES = {
    "dr.",
    "dr",
    "doctor",
    "डॉक्टर",
    "डाक्टर",
    "డాక్టర్",
    "டாக்டர்",
    "ಡಾಕ್ಟರ್",
    "ডাক্তার",
    "ડોક્ટર",
}

ACTION_TERMS = {
    "book",
    "booking",
    "confirm",
    "appointment",
    "बुक",
    "अपॉइंटमेंट",
    "नोंदणी",
    "বুক",
    "অ্যাপয়েন্টমেন্ট",
    "பதிவு",
    "அப்பாயிண்ட்மென்ட்",
    "బుక్",
    "అపాయింట్‌మెంట్",
    "ಬುಕ್",
    "ಅಪಾಯಿಂಟ್ಮೆಂಟ್",
    "બુક",
    "અપોઇન્ટમેન્ટ",
}


_REPLY_LEAD_IN = re.compile(
    r"^\s*(?:(?:yes|yeah|yep|yup|ok|okay|no|nope|nah|sorry|actually|wait|correct|right|sure|"
    r"wrong(?:\s+name)?|that'?s\s+wrong|not\s+quite)\b[\s,.;:!-]*)*"
    r"(?:(?:but|and|so)\s+)?"
    r"(?:(?:(?:my|the|patient'?s|his|her)\s+)?(?:full\s+)?name(?:\s+is|'s)|it\s+is|it'?s|i\s+am|i'?m|this\s+is|call\s+me)?"
    r"[\s,.;:!-]*",
    re.IGNORECASE,
)

NON_NAME_WORDS = (
    AFFIRMATIVE_TOKENS
    | DISQUALIFYING_WORDS
    | {word for words in HOUR_WORDS.values() for word in words if word.isascii()}
    | {
        "a",
        "all",
        "alright",
        "am",
        "an",
        "and",
        "at",
        "booked",
        "booking",
        "date",
        "do",
        "doctor",
        "dr",
        "for",
        "go",
        "good",
        "great",
        "is",
        "it",
        "its",
        "it's",
        "me",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "morning",
        "afternoon",
        "evening",
        "name",
        "on",
        "pm",
        "sir",
        "madam",
        "maam",
        "slot",
        "sounds",
        "spelled",
        "spelling",
        "thank",
        "thanks",
        "that",
        "that's",
        "thats",
        "the",
        "this",
        "time",
        "today",
        "with",
        "works",
        "you",
    }
)


def spoken_name_in_reply(text):
    if not text:
        return None
    cleaned = _REPLY_LEAD_IN.sub("", text.replace("’", "'"), count=1)
    cleaned = re.split(r"\bnot\b", cleaned, maxsplit=1, flags=re.IGNORECASE)[0]
    words = re.findall(r"[A-Za-z][A-Za-z'.-]*", cleaned)
    if re.sub(r"[A-Za-z][A-Za-z'.-]*|[\s,.;:!?-]", "", cleaned):
        return None
    words = [word.strip("'.-") for word in words]
    if not 2 <= len(words) <= 4 or any(word.casefold() in NON_NAME_WORDS for word in words):
        return None
    return " ".join(words)


def reply_corrects_name(proposal, text):
    spoken = spoken_name_in_reply(text)
    if not spoken or not proposal:
        return None
    current = f"{proposal.get('first_name') or ''} {proposal.get('last_name') or ''}"
    if " ".join(spoken.casefold().split()) == " ".join(current.casefold().split()):
        return None
    return spoken


def is_explicit_confirmation(text):
    if not text:
        return False
    lower = text.strip().lower()
    for sub in DISQUALIFYING_SUBSTRINGS:
        if sub in lower:
            return False
    from app.services.voice.workflow.router import match_cancellation, match_reschedule, match_yes_no

    if match_reschedule(text) or match_cancellation(text):
        return False
    from app.services.voice.workflow.spoken import confirmation_intent

    certain = confirmation_intent(text)
    if certain is not None:
        return certain
    words = re.sub(r"[^a-z ]", " ", lower).split()
    if set(words) & DISQUALIFYING_WORDS:
        return False
    from app.services.voice.language.localization import indic_yes_no

    indic = indic_yes_no(text)
    if indic is not None:
        return indic
    yn = match_yes_no(text)
    if yn is True:
        return True
    if yn is False:
        return False
    return bool(set(words) & AFFIRMATIVE_TOKENS)


def matches_proposal_readback(proposal, text):
    if not proposal or not text:
        return False
    lower = text.lower()
    matches = 0
    name = str(proposal.get("name", "")).strip().lower()
    if name and len(name) > 1 and name in lower:
        matches += 1
    first = str(proposal.get("first_name", "")).strip().lower()
    if first and len(first) > 1 and first in lower:
        matches += 1
    last = str(proposal.get("last_name", "")).strip().lower()
    if last and len(last) > 1 and last in lower:
        matches += 1
    time_val = str(proposal.get("slot_time") or proposal.get("time", "")).strip().lower()
    if time_val:
        clean_time = time_val.lstrip("0")
        time_matched = bool(clean_time and (clean_time in lower or time_val in lower))
        if not time_matched:
            hour_match = re.search(r"\b(\d{1,2})", time_val)
            if hour_match:
                h = int(hour_match.group(1))
                h12 = 12 if h % 12 == 0 else h % 12
                words = HOUR_WORDS.get(h12, ())
                if any(w in lower for w in words):
                    time_matched = True
        if time_matched:
            matches += 1
    date_val = str(proposal.get("slot_date") or proposal.get("date", "")).strip().lower()
    if date_val:
        date_matched = date_val in lower or any(term in lower for term in RELATIVE_DATE_TERMS)
        if not date_matched:
            day_match = re.search(r"-(\d{1,2})$", date_val)
            if day_match and day_match.group(1).lstrip("0") in lower:
                date_matched = True
        if date_matched:
            matches += 1
    doc = str(proposal.get("doctor_name", "")).strip().lower()
    for prefix in ("dr. ", "dr ", "doctor "):
        if doc.startswith(prefix):
            doc = doc[len(prefix) :]
            break
    if (doc and len(doc) > 1 and doc in lower) or any(t in lower for t in DOCTOR_TITLES):
        matches += 1
    mode = str(proposal.get("booking_mode", "")).strip().lower()
    if mode == "queue":
        if any(k in lower for k in ("queue", "walk-in", "token", "today")):
            matches += 1
    elif any(a in lower for a in ACTION_TERMS):
        matches += 1
    return matches >= 2


class ConfirmationGate:
    def __init__(self):
        self.turn_id = None
        self.text = ""
        self.proposal = None
        self.proposal_turn = None
        self.readback_turn = None

    def observe(self, turn_id, text):
        self.turn_id, self.text = turn_id, text

    def propose(self, payload):
        self.proposal, self.proposal_turn = dict(payload), self.turn_id
        self.readback_turn = None

    def readback(self, event_id, spoken_text=None, interrupted=False):
        if self.proposal and not interrupted:
            if spoken_text is not None and not matches_proposal_readback(self.proposal, spoken_text):
                return
            self.readback_turn = event_id

    def permits(self, payload):
        return (
            self.proposal == payload
            and self.readback_turn is not None
            and self.turn_id is not None
            and self.turn_id != self.proposal_turn
            and is_explicit_confirmation(self.text)
            and reply_corrects_name(self.proposal, self.text) is None
        )
