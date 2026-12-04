import logging
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.core.config import settings
from app.models.call import Call
from app.services.audio.voice_configuration import (
    DEEPGRAM_VOICE_LANGUAGES,
    LANGUAGES,
    SpeechRoute,
    VoiceProfileRoute,
)

logger = logging.getLogger("dispatch.voice.language_gate")

SUPPORTED_LANGUAGES = frozenset(DEEPGRAM_VOICE_LANGUAGES)
DEEPGRAM_SUPPORTED_LANGUAGES = SUPPORTED_LANGUAGES
DEEPGRAM_NOVA3_DEFAULT_MODEL = "nova-3"

MIN_DETECTION_CONFIDENCE = 0.75
MIN_ACOUSTIC_CONFIDENCE = 0.60
MIN_ACOUSTIC_UNSUPPORTED_CONFIDENCE = 0.78
MIN_SCRIPT_CHAR_COUNT = 3
MIN_INLINE_INDIC_CHARS = 2
MIN_MID_TURN_SUBSTANTIVE_WORDS = 3
MIN_MID_TURN_CHARS = 12
MIN_SUBSTANTIVE_INDIC_CHARS = 8
MAX_OPENER_WORDS = 3
SCRIPT_INFERENCE_CONFIDENCE = 0.95
HEURISTIC_CONFIDENCE = 0.90

LANGUAGE_DISPLAY_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "mr": "Marathi",
    "bn": "Bengali",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "gu": "Gujarati",
    "ml": "Malayalam",
    "pa": "Punjabi",
    "od": "Odia",
    "ur": "Urdu",
    "ne": "Nepali",
    "as": "Assamese",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "it": "Italian",
    "nl": "Dutch",
    "ru": "Russian",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "ar": "Arabic",
    "id": "Indonesian",
    "ms": "Malay",
    "tr": "Turkish",
    "th": "Thai",
    "vi": "Vietnamese",
    "pl": "Polish",
    "sv": "Swedish",
    "da": "Danish",
    "no": "Norwegian",
    "fi": "Finnish",
    "el": "Greek",
    "ro": "Romanian",
    "hu": "Hungarian",
    "cs": "Czech",
    "bg": "Bulgarian",
    "ca": "Catalan",
    "uk": "Ukrainian",
    "si": "Sinhala",
}

NON_IDENTIFYING_CODES = frozenset({"multi", "unknown", "und", "auto", ""})

BCP47_MAPPINGS = {
    "en": "en",
    "en-in": "en",
    "en-us": "en",
    "en-gb": "en",
    "en-au": "en",
    "en-nz": "en",
    "english": "en",
    "eng": "en",
    "hi": "hi",
    "hi-in": "hi",
    "hi-latn": "hi",
    "hindi": "hi",
    "hin": "hi",
    "mr": "mr",
    "mr-in": "mr",
    "marathi": "mr",
    "mar": "mr",
    "bn": "bn",
    "bn-in": "bn",
    "bn-bd": "bn",
    "bengali": "bn",
    "bangla": "bn",
    "ben": "bn",
    "ta": "ta",
    "ta-in": "ta",
    "ta-lk": "ta",
    "tamil": "ta",
    "tam": "ta",
    "te": "te",
    "te-in": "te",
    "telugu": "te",
    "tel": "te",
    "kn": "kn",
    "kn-in": "kn",
    "kannada": "kn",
    "kan": "kn",
    "ml": "ml",
    "ml-in": "ml",
    "malayalam": "ml",
    "mal": "ml",
    "gu": "gu",
    "gu-in": "gu",
    "gujarati": "gu",
    "guj": "gu",
    "pa": "pa",
    "pa-in": "pa",
    "pa-guru": "pa",
    "pa-arab": "pa",
    "punjabi": "pa",
    "pan": "pa",
    "od": "od",
    "od-in": "od",
    "or": "od",
    "or-in": "od",
    "odia": "od",
    "oriya": "od",
    "ori": "od",
    "es": "es",
    "es-419": "es",
    "es-latam": "es",
    "spanish": "es",
    "spa": "es",
    "fr": "fr",
    "fr-ca": "fr",
    "french": "fr",
    "fra": "fr",
    "de": "de",
    "de-ch": "de",
    "german": "de",
    "deu": "de",
    "pt": "pt",
    "pt-br": "pt",
    "portuguese": "pt",
    "por": "pt",
    "it": "it",
    "italian": "it",
    "ita": "it",
    "nl": "nl",
    "nl-be": "nl",
    "dutch": "nl",
    "nld": "nl",
    "ru": "ru",
    "russian": "ru",
    "rus": "ru",
    "ja": "ja",
    "japanese": "ja",
    "jpn": "ja",
    "ko": "ko",
    "korean": "ko",
    "kor": "ko",
    "zh": "zh",
    "zh-cn": "zh",
    "zh-tw": "zh",
    "zh-hk": "zh",
    "chinese": "zh",
    "mandarin": "zh",
    "zho": "zh",
    "ar": "ar",
    "arabic": "ar",
    "ara": "ar",
    "ur": "ur",
    "urdu": "ur",
    "urd": "ur",
    "ne": "ne",
    "nepali": "ne",
    "nep": "ne",
    "as": "as",
    "assamese": "as",
    "asm": "as",
    "id": "id",
    "indonesian": "id",
    "ms": "ms",
    "malay": "ms",
    "tr": "tr",
    "turkish": "tr",
    "th": "th",
    "thai": "th",
    "vi": "vi",
    "vietnamese": "vi",
    "pl": "pl",
    "polish": "pl",
    "sv": "sv",
    "swedish": "sv",
    "da": "da",
    "danish": "da",
    "no": "no",
    "norwegian": "no",
    "fi": "fi",
    "finnish": "fi",
    "el": "el",
    "greek": "el",
    "ro": "ro",
    "romanian": "ro",
    "hu": "hu",
    "hungarian": "hu",
    "cs": "cs",
    "czech": "cs",
    "bg": "bg",
    "bulgarian": "bg",
    "ca": "ca",
    "catalan": "ca",
    "uk": "uk",
    "ukrainian": "uk",
    "si": "si",
    "sinhala": "si",
}

AMBIGUOUS_OPENERS = frozenset(
    {
        "hello",
        "hi",
        "hey",
        "hlo",
        "ok",
        "okay",
        "yes",
        "yeah",
        "yep",
        "no",
        "nope",
        "good",
        "morning",
        "afternoon",
        "evening",
        "namaste",
        "namaskar",
        "namaskaram",
        "namaskara",
        "vanakkam",
        "nomoshkar",
        "haan",
        "han",
        "ha",
        "hanji",
        "ji",
        "accha",
        "acha",
        "theek",
        "thik",
        "hai",
        "suno",
        "sunie",
        "hola",
        "si",
        "oui",
        "allo",
        "hallo",
        "uh",
        "um",
        "hm",
        "hmm",
        "ah",
        "oh",
        "sir",
        "madam",
        "maam",
        "ma'am",
        "doctor",
        "clinic",
        "reception",
        "receptionist",
        "sahab",
        "bhaiya",
        "excuse",
        "me",
        "please",
        "sorry",
        "thanks",
        "thank",
        "you",
        "wait",
        "one",
        "second",
        "moment",
        "testing",
        "test",
        "mic",
        "check",
        "there",
        "नमस्ते",
        "नमस्कार",
        "हॅलो",
        "हेलो",
        "हाँ",
        "हां",
        "जी",
        "अच्छा",
        "ठीक",
        "हो",
        "नाही",
        "बरं",
    }
)

MARATHI_TOKENS = frozenset(
    {
        "आहे",
        "आहेत",
        "नाही",
        "नाहीत",
        "होय",
        "नको",
        "मला",
        "माझं",
        "माझा",
        "माझी",
        "माझ्या",
        "तुम्ही",
        "तुम्हाला",
        "तुमचं",
        "तुमचा",
        "तुमची",
        "आम्ही",
        "आम्हाला",
        "आपण",
        "आपले",
        "आपला",
        "कसं",
        "कसा",
        "कशी",
        "कसे",
        "काय",
        "कधी",
        "कुठे",
        "कोण",
        "पाहिजे",
        "हवी",
        "हवे",
        "हवा",
        "उद्या",
        "सकाळी",
        "संध्याकाळी",
        "दुपारी",
        "रात्री",
        "झाले",
        "झालं",
        "करायची",
        "करायचे",
        "करायचं",
        "घ्यायची",
        "घ्यायचे",
        "भेटायचं",
        "भेटायचे",
        "दाखवायचे",
        "दाखवायचं",
        "करतो",
        "करते",
        "येतो",
        "येते",
        "बरं",
        "कृपया",
        "डॉक्टरांची",
        "डॉक्टरांना",
        "मराठी",
    }
)

HINDI_TOKENS = frozenset(
    {
        "है",
        "हैं",
        "हूँ",
        "हूं",
        "था",
        "थी",
        "थे",
        "मुझे",
        "मेरा",
        "मेरी",
        "मेरे",
        "आपको",
        "आपका",
        "आपकी",
        "हमारा",
        "हमारी",
        "चाहिए",
        "चाहिये",
        "कैसे",
        "कैसा",
        "कैसी",
        "क्या",
        "कब",
        "कहाँ",
        "कहां",
        "कौन",
        "नहीं",
        "नही",
        "हाँ",
        "हां",
        "कल",
        "सुबह",
        "शाम",
        "मिलना",
        "करना",
        "करनी",
        "दिखाना",
        "बताइए",
        "बताओ",
        "हिंदी",
        "हिन्दी",
    }
)

ROMANIZED_PHRASE_PATTERNS: dict[str, tuple[re.Pattern[str], frozenset[str]]] = {
    "te": (
        re.compile(r"\b(?:ela unnaru|matladandi|cheppandi|kavalandi|doctor garu|appointment kavali|naku kavali)\b"),
        frozenset(
            {
                "namaskaram",
                "kavali",
                "kavalandi",
                "undi",
                "vundi",
                "ledu",
                "cheppandi",
                "matladandi",
                "naku",
                "meeru",
                "repu",
                "garu",
                "eppudu",
                "unnaru",
                "avunu",
                "kaadu",
                "telugu",
                "therichinda",
                "terichinda",
            }
        ),
    ),
    "ta": (
        re.compile(r"\b(?:eppadi irukkinga|pesunga|sollunga|appointment venum|enaku venum)\b"),
        frozenset({"vanakkam", "vendum", "venum", "irukku", "pesunga", "sollunga", "enaku", "naalai", "ungaluku"}),
    ),
    "kn": (
        re.compile(r"\b(?:hegiddeera|hegidira|mathadi|appointment beku|nanage beku)\b"),
        frozenset({"namaskara", "beku", "hegiddeera", "hegidira", "mathadi", "nanage", "nivu", "naale"}),
    ),
    "mr": (
        re.compile(r"\b(?:havi ahe|kase aahat|bolat ahe|mala appointment|doctoranna bhetayche)\b"),
        frozenset({"mala", "ahe", "nahi", "pahije", "havi", "udya", "sakali", "kase", "aahat"}),
    ),
    "bn": (
        re.compile(r"\b(?:kemon achen|kemon acho|amar dorkar|nomoshkar)\b"),
        frozenset({"nomoshkar", "kemon", "achen", "sahajjo", "bolchi", "bolun", "amar", "dorkar"}),
    ),
    "gu": (
        re.compile(r"\b(?:kem cho|joiye chhe|madad kari|mare appointment|tame kem)\b"),
        frozenset({"kem", "cho", "joiye", "chhe", "tamne", "mare", "madad", "bolone"}),
    ),
    "hi": (
        re.compile(r"\b(?:mujhe appointment|kaise ho|kya aap|baat karni|milna hai|madad chahiye|kal subah)\b"),
        frozenset({"mujhe", "chahiye", "karni", "hai", "nahi", "kaise", "aap", "subah", "kal"}),
    ),
}

_EXPLICIT_LANGUAGE_REQUESTS = {
    "en": ("english",),
    "hi": ("hindi", "हिंदी", "हिन्दी"),
    "mr": ("marathi", "मराठी"),
    "bn": ("bengali", "bangla", "বাংলা"),
    "ta": ("tamil", "தமிழ்"),
    "te": ("telugu", "తెలుగు"),
    "kn": ("kannada", "ಕನ್ನಡ"),
    "ml": ("malayalam", "മലയാളം"),
    "gu": ("gujarati", "ગુજરાતી"),
    "pa": ("punjabi", "ਪੰਜਾਬੀ"),
    "od": ("odia", "oriya", "ଓଡ଼ିଆ"),
}


def explicit_language_request(text: str | None) -> str | None:
    if not text:
        return None
    normalized = " ".join(text.lower().split())
    for language, names in _EXPLICIT_LANGUAGE_REQUESTS.items():
        if any(
            re.search(
                rf"(?:speak|talk|converse|conversation|language|baat|pesu|matladu|mathadu)\s+(?:in\s+)?{re.escape(name)}"
                rf"|{re.escape(name)}\s+(?:please|mein|me\s+baat|mein\s+baat|lo|dalli|te|ma|madhe|il|yil)",
                normalized,
            )
            for name in names
        ):
            return language
    return None


def is_supported_voice_language(language: str | None) -> bool:
    normalized = normalize_language_code(language)
    return bool(normalized and normalized in SUPPORTED_LANGUAGES)


def language_display_name(code: str | None) -> str:
    if not code:
        return "Unknown"
    cleaned = code.strip().lower().replace("_", "-")
    norm = normalize_language_code(cleaned) or cleaned.split("-")[0]
    return LANGUAGE_DISPLAY_NAMES.get(norm, norm.upper())


def normalize_language_code(code: str | None) -> str | None:
    if not code:
        return None
    cleaned = code.strip().lower().replace("_", "-")
    if cleaned in NON_IDENTIFYING_CODES:
        return None
    if cleaned in BCP47_MAPPINGS:
        return BCP47_MAPPINGS[cleaned]
    primary_subtag = cleaned.split("-")[0]
    if primary_subtag in NON_IDENTIFYING_CODES:
        return None
    if primary_subtag in BCP47_MAPPINGS:
        return BCP47_MAPPINGS[primary_subtag]
    return primary_subtag if primary_subtag in SUPPORTED_LANGUAGES else None


def _tokenize_words(text: str | None) -> list[str]:
    if not text:
        return []
    stripped_chars = ".,!?:;\"'()[]{}।-"
    tokens: list[str] = []
    for raw in text.strip().split():
        cleaned = raw.strip(stripped_chars)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _is_opener_only(tokens: list[str]) -> bool:
    if not tokens or len(tokens) > MAX_OPENER_WORDS:
        return False
    return all(token.lower() in AMBIGUOUS_OPENERS for token in tokens)


def _count_indic_chars(text: str) -> int:
    return sum(1 for char in text if 0x0900 <= ord(char) <= 0x0D7F)


def _count_substantive_metrics(text: str, tokens: list[str]) -> tuple[int, int, int]:
    non_opener_words = sum(1 for token in tokens if token.lower() not in AMBIGUOUS_OPENERS)
    alpha_chars = sum(1 for char in text if char.isalpha())
    indic_chars = _count_indic_chars(text)
    return non_opener_words, alpha_chars, indic_chars


def _infer_devanagari_language(text: str) -> str | None:
    devanagari_count = sum(1 for c in text if 0x0900 <= ord(c) <= 0x097F)
    if devanagari_count < MIN_INLINE_INDIC_CHARS:
        return None
    tokens = _tokenize_words(text)
    mr_score = 0
    hi_score = 0
    for token in tokens:
        if "\u0933" in token or token in MARATHI_TOKENS:
            mr_score += 1
        elif token in HINDI_TOKENS:
            hi_score += 1
    if mr_score > hi_score:
        return "mr"
    if hi_score > mr_score:
        return "hi"
    return None


def _infer_romanized_language(text: str) -> str | None:
    lower = " ".join(_tokenize_words(text)).lower()
    if not lower:
        return None
    token_set = set(lower.split())
    for lang, (phrase_pattern, word_set) in ROMANIZED_PHRASE_PATTERNS.items():
        if phrase_pattern.search(lower):
            return lang
        if len(token_set & word_set) >= 2:
            return lang
    return None


def _detect_dominant_script(text: str | None) -> str | None:
    if not text:
        return None
    counts = {
        "pa": 0,
        "gu": 0,
        "od": 0,
        "ta": 0,
        "te": 0,
        "kn": 0,
        "ml": 0,
        "devanagari_ambiguous": 0,
        "bengali_ambiguous": 0,
    }
    for char in text:
        codepoint = ord(char)
        if 0x0A00 <= codepoint <= 0x0A7F:
            counts["pa"] += 1
        elif 0x0A80 <= codepoint <= 0x0AFF:
            counts["gu"] += 1
        elif 0x0B00 <= codepoint <= 0x0B7F:
            counts["od"] += 1
        elif 0x0B80 <= codepoint <= 0x0BFF:
            counts["ta"] += 1
        elif 0x0C00 <= codepoint <= 0x0C7F:
            counts["te"] += 1
        elif 0x0C80 <= codepoint <= 0x0CFF:
            counts["kn"] += 1
        elif 0x0D00 <= codepoint <= 0x0D7F:
            counts["ml"] += 1
        elif 0x0900 <= codepoint <= 0x097F:
            counts["devanagari_ambiguous"] += 1
        elif 0x0980 <= codepoint <= 0x09FF:
            counts["bengali_ambiguous"] += 1

    unique_identifiable = {
        lang: count
        for lang, count in counts.items()
        if lang not in {"devanagari_ambiguous", "bengali_ambiguous"} and count >= 3
    }
    if not unique_identifiable:
        return None
    winner, top_count = max(unique_identifiable.items(), key=lambda pair: pair[1])
    other_counts = sum(count for lang, count in unique_identifiable.items() if lang != winner)
    if top_count > other_counts * 2:
        return winner
    return None


def infer_script_language(text: str | None) -> str | None:
    winner = _detect_dominant_script(text)
    if winner in SUPPORTED_LANGUAGES:
        return winner
    return None


@dataclass(frozen=True)
class LanguageGateResult:
    language: str
    confidence: float
    source: str
    locked: bool
    reason: str
    needs_fallback_detection: bool
    provisional: bool = False
    candidate_language: str | None = None


@dataclass(frozen=True)
class STTRoute:
    provider: str
    model: str
    language: str
    provider_language: str
    mode: str = "transcribe"


def resolve_stt_route(
    language: str,
    preferred_provider: str = "deepgram",
    allow_multilingual: bool = False,
) -> STTRoute:
    norm_lang = normalize_language_code(language) or "en"
    if norm_lang not in DEEPGRAM_SUPPORTED_LANGUAGES:
        norm_lang = "en"
    deepgram_lang = "multi" if allow_multilingual else LANGUAGES.get(norm_lang, {}).get("stt_language", norm_lang)
    return STTRoute(
        provider="deepgram",
        model=getattr(settings, "VOICE_STT_MODEL", DEEPGRAM_NOVA3_DEFAULT_MODEL),
        language=norm_lang,
        provider_language=deepgram_lang,
    )


def resolve_initial_stt_route(language: str, allow_multilingual: bool) -> STTRoute:
    if not allow_multilingual:
        return resolve_stt_route(language)
    norm_lang = normalize_language_code(language) or "en"
    if norm_lang not in DEEPGRAM_SUPPORTED_LANGUAGES:
        norm_lang = "en"
    return STTRoute(
        provider="deepgram",
        model=getattr(settings, "VOICE_STT_MODEL", DEEPGRAM_NOVA3_DEFAULT_MODEL),
        language=norm_lang,
        provider_language="multi",
    )


def has_indic_script(text: str) -> bool:
    return sum(1 for c in text if 0x0900 <= ord(c) <= 0x0D7F) >= 2


BORROWED_MEDICAL_ENGLISH = frozenset(
    {
        "doctor",
        "dr",
        "appointment",
        "appointments",
        "morning",
        "evening",
        "afternoon",
        "night",
        "today",
        "tomorrow",
        "yesterday",
        "am",
        "pm",
        "fever",
        "cold",
        "cough",
        "pain",
        "headache",
        "stomach",
        "tablet",
        "tablets",
        "medicine",
        "medicines",
        "prescription",
        "report",
        "reports",
        "blood",
        "test",
        "tests",
        "scan",
        "xray",
        "x-ray",
        "checkup",
        "follow",
        "up",
        "followup",
        "slot",
        "slots",
        "book",
        "booking",
        "booked",
        "cancel",
        "cancelled",
        "reschedule",
        "clinic",
        "hospital",
        "reception",
        "receptionist",
        "fee",
        "fees",
        "token",
        "sir",
        "madam",
        "maam",
        "ma'am",
        "ok",
        "okay",
        "please",
        "sorry",
        "thank",
        "thanks",
        "time",
        "date",
        "number",
        "phone",
        "mobile",
        "name",
        "age",
        "emergency",
        "urgent",
    }
)

_ROMANIZED_HINDI_HINTS = frozenset(
    {
        "kal",
        "aaj",
        "parso",
        "baje",
        "subah",
        "shaam",
        "sham",
        "raat",
        "chahiye",
        "chaahiye",
        "mujhe",
        "mera",
        "meri",
        "mere",
        "dard",
        "bukhar",
        "bukhaar",
        "dawai",
        "dava",
        "haan",
        "nahi",
        "nahin",
        "kya",
        "kab",
        "kahan",
        "kitne",
        "milega",
        "karna",
        "karni",
        "karwana",
        "dikhaana",
        "dikhana",
        "bhai",
        "behen",
        "thoda",
        "zyada",
        "bahut",
        "theek",
        "thik",
        "samay",
        "mil",
        "sakta",
        "sakti",
        "hai",
        "hain",
        "ho",
    }
)

_ENGLISH_FUNCTION_WORDS = frozenset(
    {
        "i",
        "im",
        "i'm",
        "we",
        "you",
        "my",
        "me",
        "our",
        "your",
        "want",
        "need",
        "would",
        "like",
        "could",
        "can",
        "will",
        "should",
        "have",
        "has",
        "had",
        "for",
        "with",
        "about",
        "from",
        "the",
        "a",
        "an",
        "to",
        "is",
        "are",
        "was",
        "were",
        "it",
        "this",
        "that",
        "there",
        "here",
        "help",
        "speak",
        "talk",
        "when",
        "what",
        "which",
        "how",
        "schedule",
        "reschedule",
        "see",
        "looking",
        "calling",
        "available",
        "availability",
        "next",
    }
)

_SCRIPT_RANGES: tuple[tuple[str, int, int], ...] = (
    ("devanagari", 0x0900, 0x097F),
    ("bn", 0x0980, 0x09FF),
    ("pa", 0x0A00, 0x0A7F),
    ("gu", 0x0A80, 0x0AFF),
    ("od", 0x0B00, 0x0B7F),
    ("ta", 0x0B80, 0x0BFF),
    ("te", 0x0C00, 0x0C7F),
    ("kn", 0x0C80, 0x0CFF),
    ("ml", 0x0D00, 0x0D7F),
)

_FALLBACK_CHOICE_PATTERNS: dict[str, tuple[str, ...]] = {
    "hi": (
        "hindi",
        "hindhi",
        "hindustani",
        "हिंदी",
        "हिन्दी",
        "हिदी",
        "హిందీ",
        "हिंदी",
        "ஹிந்தி",
        "இந்தி",
        "ಹಿಂದಿ",
        "হিন্দি",
        "હિન્દી",
    ),
    "en": (
        "english",
        "inglish",
        "angrezi",
        "angreji",
        "अंग्रेजी",
        "अंग्रेज़ी",
        "इंग्लिश",
        "ఇంగ్లీష్",
        "ఆంగ్లం",
        "இங்கிலீஷ்",
        "ஆங்கிலம்",
        "ಇಂಗ್ಲಿಷ್",
        "ইংরেজি",
        "ইংলিশ",
        "ઇંગ્લિશ",
    ),
}

_FIRST_ORDINAL_WORDS = frozenset({"1", "one", "first", "pehle", "pahla", "pehla"})
_SECOND_ORDINAL_WORDS = frozenset({"2", "two", "second", "doosra", "dusra"})


@dataclass(frozen=True)
class FirstUtteranceClassification:
    outcome: str
    detected_language: str | None
    explicit_choice: str | None
    reason: str


def _count_scripts(text: str) -> dict[str, int]:
    counts = {key: 0 for key, _, _ in _SCRIPT_RANGES}
    for char in text:
        cp = ord(char)
        for key, start, end in _SCRIPT_RANGES:
            if start <= cp <= end:
                counts[key] += 1
                break
    return counts


def foreign_script_language(text: str | None, locked_language: str | None) -> str | None:
    counts = _count_scripts(text or "")
    locked = normalize_language_code(locked_language) or "en"
    locked_key = "devanagari" if locked in {"hi", "mr"} else locked
    own = counts.get(locked_key, 0)
    foreign = [(key, count) for key, count in counts.items() if key != locked_key and count >= 4]
    if not foreign:
        return None
    key, count = max(foreign, key=lambda pair: pair[1])
    if count <= own * 2:
        return None
    detected = (_infer_devanagari_language(text or "") or "hi") if key == "devanagari" else key
    return None if detected == locked else detected


def parse_fallback_language_choice(
    text: str | None,
    fallback_languages: tuple[str, ...] | list[str] = ("hi", "en"),
) -> str | None:
    if not text or not text.strip():
        return None
    explicit = explicit_language_request(text)
    if explicit in {"hi", "en"}:
        return explicit
    cleaned = " ".join(_tokenize_words(text)).lower()
    if not cleaned:
        return None
    token_set = set(cleaned.split())
    matched: list[str] = []
    for code, aliases in _FALLBACK_CHOICE_PATTERNS.items():
        if any(alias in token_set or (len(alias) >= 4 and alias in cleaned) for alias in aliases):
            matched.append(code)
    if len(matched) == 1:
        return matched[0]
    ordered = [c for c in fallback_languages if c in {"hi", "en"}] or ["hi", "en"]
    if len(token_set) <= 3:
        if token_set & _FIRST_ORDINAL_WORDS:
            return ordered[0]
        if token_set & _SECOND_ORDINAL_WORDS and len(ordered) > 1:
            return ordered[1]
    return None


def classify_first_utterance(
    transcript: str | None,
    confidence: float | None,
    primary_language: str,
    fallback_languages: tuple[str, ...] | list[str] = ("hi", "en"),
) -> FirstUtteranceClassification:
    primary = normalize_language_code(primary_language) or "en"
    cleaned = (transcript or "").strip()
    if not cleaned:
        return FirstUtteranceClassification("silence", None, None, "empty_transcript")

    tokens = _tokenize_words(cleaned)
    if not tokens:
        return FirstUtteranceClassification("unusable", None, None, "punctuation_only")

    explicit = explicit_language_request(cleaned)
    if not explicit and len(tokens) <= 2:
        explicit = parse_fallback_language_choice(cleaned, fallback_languages)
    if explicit:
        if explicit == primary:
            return FirstUtteranceClassification("match", primary, explicit, "explicit_primary_request")
        return FirstUtteranceClassification("other", explicit, explicit, "explicit_language_request")

    script_counts = _count_scripts(cleaned)
    primary_script_key = "devanagari" if primary in {"hi", "mr"} else primary
    primary_script_chars = script_counts.get(primary_script_key, 0)
    total_indic_chars = sum(script_counts.values())

    if confidence is not None and 0.0 < confidence < 0.45 and primary_script_chars < 4:
        return FirstUtteranceClassification("unusable", None, None, "low_confidence")

    foreign_scripts = {key: count for key, count in script_counts.items() if key != primary_script_key and count >= 3}
    if foreign_scripts:
        foreign_key, foreign_count = max(foreign_scripts.items(), key=lambda pair: pair[1])
        if foreign_count > primary_script_chars * 2:
            if foreign_key == "devanagari":
                detected = _infer_devanagari_language(cleaned) or "hi"
            else:
                detected = foreign_key
            return FirstUtteranceClassification("other", detected, None, "foreign_indic_script")

    latin_alpha_tokens = [token.lower() for token in tokens if any("a" <= ch.lower() <= "z" for ch in token)]
    non_borrowed_latin = [token for token in latin_alpha_tokens if token not in BORROWED_MEDICAL_ENGLISH]

    if primary_script_chars >= MIN_INLINE_INDIC_CHARS:
        if primary in {"hi", "mr"}:
            dev_lang = _infer_devanagari_language(cleaned)
            if dev_lang and dev_lang != primary:
                return FirstUtteranceClassification("other", dev_lang, None, "devanagari_mismatch")
        if len(tokens) == 1 and not latin_alpha_tokens and primary_script_chars < 6:
            return FirstUtteranceClassification("unusable", None, None, "short_primary_fragment")
        if (
            len(non_borrowed_latin) >= 4
            and sum(1 for t in non_borrowed_latin if t in _ENGLISH_FUNCTION_WORDS) >= 2
            and primary_script_chars < 6
        ):
            return FirstUtteranceClassification("other", "en", None, "dominant_english_clause")
        reason = "primary_script_codemix" if latin_alpha_tokens else "primary_script_match"
        return FirstUtteranceClassification("match", primary, None, reason)

    if total_indic_chars >= 3:
        return FirstUtteranceClassification("unusable", None, None, "ambiguous_fragmented_script")

    token_set = set(latin_alpha_tokens)
    romanized_lang = _infer_romanized_language(cleaned)
    if not romanized_lang and len(token_set & _ROMANIZED_HINDI_HINTS) >= 2:
        romanized_lang = "hi"
    if romanized_lang:
        if romanized_lang == primary:
            return FirstUtteranceClassification("match", primary, None, "romanized_primary_match")
        return FirstUtteranceClassification("other", romanized_lang, None, "romanized_other_language")

    if _is_opener_only(tokens):
        return FirstUtteranceClassification("unusable", None, None, "opener_only")

    english_function_hits = sum(1 for token in latin_alpha_tokens if token in _ENGLISH_FUNCTION_WORDS)
    if len(latin_alpha_tokens) >= 2 and (english_function_hits >= 1 or len(non_borrowed_latin) >= 2):
        if primary == "en":
            return FirstUtteranceClassification("match", "en", None, "english_utterance")
        return FirstUtteranceClassification("other", "en", None, "english_on_regional_primary")

    return FirstUtteranceClassification("unusable", None, None, "insufficient_latin_fragment")


HARD_LOCK_CONFIRMATIONS = 2


class LanguageController:
    def __init__(
        self,
        default_language: str = "en",
        confidence_threshold: float = MIN_DETECTION_CONFIDENCE,
    ):
        norm_default = normalize_language_code(default_language)
        self.default_language = norm_default if norm_default in SUPPORTED_LANGUAGES else "en"
        self.confidence_threshold = confidence_threshold
        self._locked_result: LanguageGateResult | None = None
        self._provisional_lock: bool = False
        self._pending_chunks: list[tuple[str | None, float, str]] = []
        # Stickiness bookkeeping: once the primary STT has returned
        # HARD_LOCK_CONFIRMATIONS confident finals in the locked language's
        # native script, we stop running the Whisper acoustic probe for the
        # rest of the call. This prevents short Indic fragments from being
        # mislabeled late in a call (e.g. a one-word Telugu "avunu" being
        # overridden by Whisper as Hindi) once we already have strong
        # evidence the caller is speaking a given language.
        self._confident_final_count: int = 0
        self._hard_locked_language: str | None = None

    @property
    def is_locked(self) -> bool:
        return self._locked_result is not None and self._locked_result.locked

    @property
    def is_provisional(self) -> bool:
        return self.is_locked and self._provisional_lock

    @property
    def is_substantively_locked(self) -> bool:
        return self.is_locked and not self._provisional_lock

    @property
    def is_hard_locked(self) -> bool:
        """True once the caller's language has been confirmed via multiple
        confident, native-script finals. When True, callers should skip
        out-of-band acoustic language probes — the primary transcript is
        trusted as the single source of truth for the remainder of the call.
        """
        return self._hard_locked_language is not None and self.is_locked

    def _register_confident_final(self, language: str, evaluation_text: str | None, conf_value: float) -> None:
        """Track whether this final counts toward the hard-lock threshold.

        A final counts when (a) it is for the already-locked language, (b) it
        carries direct native-script evidence of that language, and (c) its
        confidence meets the configured threshold. Any of: language change,
        provisional lock, missing text, below-threshold confidence — resets
        the streak. This prevents a flaky mid-call STT burst from flipping
        a hard lock we have not yet earned.
        """
        if (
            not language
            or language not in SUPPORTED_LANGUAGES
            or conf_value < self.confidence_threshold
            or not evaluation_text
        ):
            self._confident_final_count = 0
            return
        if language == "en":
            # English hard lock needs non-Indic Latin content.
            has_native_evidence = not has_indic_script(evaluation_text)
        else:
            inferred = infer_script_language(evaluation_text)
            has_native_evidence = inferred == language or (
                language in {"hi", "mr"} and _infer_devanagari_language(evaluation_text) == language
            )
        if not has_native_evidence:
            self._confident_final_count = 0
            return
        self._confident_final_count += 1
        if self._confident_final_count >= HARD_LOCK_CONFIRMATIONS:
            self._hard_locked_language = language

    @property
    def locked_language(self) -> str | None:
        return self._locked_result.language if self.is_locked else None

    def reset_pending_evidence(self) -> None:
        self._pending_chunks.clear()

    def _aggregate_pending_chunks(
        self,
        candidate: str | None,
        conf_value: float,
        text: str | None,
        is_end_of_turn: bool,
    ) -> tuple[str | None, float, str | None]:
        cleaned_text = text.strip() if text and text.strip() else None
        norm_candidate = normalize_language_code(candidate)
        if not is_end_of_turn:
            if cleaned_text:
                self._pending_chunks.append((norm_candidate, conf_value, cleaned_text))
                combined_parts: list[str] = []
                for _, _, chunk_text in self._pending_chunks:
                    if not combined_parts or chunk_text != combined_parts[-1]:
                        combined_parts.append(chunk_text)
                merged_text = " ".join(combined_parts)
                lang_scores: dict[str, list[float]] = {}
                for chunk_lang, chunk_conf, _ in self._pending_chunks:
                    if chunk_lang:
                        lang_scores.setdefault(chunk_lang, []).append(chunk_conf)
                if lang_scores:
                    best_lang, confs = max(
                        lang_scores.items(),
                        key=lambda pair: (sum(pair[1]), pair[0] == norm_candidate),
                    )
                    avg_conf = sum(confs) / len(confs)
                    return best_lang, avg_conf, merged_text
                return norm_candidate, conf_value, merged_text
            return norm_candidate, conf_value, cleaned_text

        resolved_candidate = norm_candidate
        resolved_conf = conf_value
        if self._pending_chunks:
            lang_scores = {}
            all_confs: list[float] = []
            for chunk_lang, chunk_conf, _ in self._pending_chunks:
                all_confs.append(chunk_conf)
                if chunk_lang:
                    lang_scores.setdefault(chunk_lang, []).append(chunk_conf)
            if resolved_candidate is None and lang_scores:
                resolved_candidate, confs = max(lang_scores.items(), key=lambda pair: sum(pair[1]))
                if conf_value == 1.0:
                    resolved_conf = sum(confs) / len(confs)
            elif resolved_conf == 1.0 and all_confs:
                resolved_conf = sum(all_confs) / len(all_confs)
        return resolved_candidate, resolved_conf, cleaned_text

    def process_transcript(
        self,
        candidate_language: str | None,
        confidence: float | None = None,
        is_final: bool = False,
        text: str | None = None,
        provider: str = "deepgram",
        is_end_of_turn: bool = False,
        force: bool = False,
        acoustic_language: str | None = None,
        acoustic_confidence: float | None = None,
        acoustic_text: str | None = None,
        allow_explicit_switch: bool = True,
    ) -> LanguageGateResult:
        raw_text = (acoustic_text or text or "").strip() or None
        if self._locked_result is not None and self._locked_result.locked and not force and not self._provisional_lock:
            can_override_indic = bool(
                self._locked_result.language == "en"
                and raw_text
                and has_indic_script(raw_text)
                and _count_indic_chars(raw_text) >= MIN_SCRIPT_CHAR_COUNT
            )
            if not can_override_indic:
                # The lock survives, but if this turn ALSO brought us
                # confident native-script evidence for the locked language
                # we must count it toward the hard-lock streak — otherwise
                # stickiness would never engage on a call that locks on
                # the very first final.
                if (
                    is_final
                    and is_end_of_turn
                    and normalize_language_code(candidate_language) == self._locked_result.language
                ):
                    self._register_confident_final(
                        self._locked_result.language,
                        raw_text,
                        float(confidence) if confidence is not None else 1.0,
                    )
                return self._locked_result

        conf_value = float(confidence) if confidence is not None else 1.0
        if not is_final:
            return LanguageGateResult(
                language=self.default_language,
                confidence=conf_value,
                source=provider,
                locked=False,
                reason="interim_transcript",
                needs_fallback_detection=False,
                provisional=False,
                candidate_language=normalize_language_code(candidate_language),
            )

        explicit_text = raw_text or text
        if allow_explicit_switch and explicit_text:
            explicit_req = explicit_language_request(explicit_text)
            if explicit_req and explicit_req not in SUPPORTED_LANGUAGES:
                self._pending_chunks.clear()
                return LanguageGateResult(
                    language=self.default_language,
                    confidence=1.0,
                    source="explicit_request",
                    locked=False,
                    reason="unsupported_language",
                    needs_fallback_detection=True,
                    provisional=False,
                    candidate_language=explicit_req,
                )
            if explicit_req and explicit_req in SUPPORTED_LANGUAGES:
                return self.switch_explicit_choice(explicit_req)

        cand = str(candidate_language) if candidate_language is not None else None
        normalized, conf_value, merged_text = self._aggregate_pending_chunks(
            cand,
            conf_value,
            text,
            is_end_of_turn,
        )
        evaluation_text = (merged_text.strip() if merged_text and merged_text.strip() else None) or (
            acoustic_text.strip() if acoustic_text and acoustic_text.strip() else None
        )
        detected_source = provider

        if evaluation_text:
            inferred = infer_script_language(evaluation_text)
            devanagari_count = sum(1 for c in evaluation_text if 0x0900 <= ord(c) <= 0x097F)
            bengali_count = sum(1 for c in evaluation_text if 0x0980 <= ord(c) <= 0x09FF)
            devanagari_lang = (
                _infer_devanagari_language(evaluation_text) if devanagari_count >= MIN_INLINE_INDIC_CHARS else None
            )

            if inferred and (not normalized or normalized in {"en", "hi", "mr"} or inferred != "hi"):
                normalized = inferred
                conf_value = max(conf_value, SCRIPT_INFERENCE_CONFIDENCE)
                detected_source = "script_inference"
            elif devanagari_lang and (not normalized or normalized in {"en", "hi", "mr"}):
                normalized = devanagari_lang
                conf_value = max(conf_value, SCRIPT_INFERENCE_CONFIDENCE)
                detected_source = "script_inference"
            elif not normalized or normalized == "en":
                raw_script = _detect_dominant_script(evaluation_text)
                if raw_script and raw_script not in SUPPORTED_LANGUAGES:
                    normalized = raw_script
                    conf_value = max(conf_value, SCRIPT_INFERENCE_CONFIDENCE)
                    detected_source = "script_inference"
                elif bengali_count >= MIN_INLINE_INDIC_CHARS:
                    normalized = "bn"
                    conf_value = max(conf_value, SCRIPT_INFERENCE_CONFIDENCE)
                    detected_source = "script_inference"
                elif devanagari_count >= MIN_INLINE_INDIC_CHARS and is_end_of_turn:
                    normalized = devanagari_lang or "hi"
                    conf_value = max(conf_value, SCRIPT_INFERENCE_CONFIDENCE)
                    detected_source = "script_inference"
                else:
                    romanized_lang = _infer_romanized_language(evaluation_text)
                    if romanized_lang:
                        normalized = romanized_lang
                        conf_value = max(conf_value, HEURISTIC_CONFIDENCE)
                        detected_source = "utterance_heuristic"

        ac_norm = normalize_language_code(acoustic_language)
        if (
            ac_norm is not None
            and acoustic_confidence is not None
            and float(acoustic_confidence) >= MIN_ACOUSTIC_CONFIDENCE
        ):
            ac_conf = float(acoustic_confidence)
            if ac_norm == "hi" and evaluation_text:
                dev_refined = _infer_devanagari_language(evaluation_text)
                if dev_refined:
                    ac_norm = dev_refined
            has_indic_acoustic = bool(acoustic_text and _count_indic_chars(acoustic_text) >= MIN_INLINE_INDIC_CHARS)
            if ac_norm in {"mr", "bn", "ta", "te", "kn", "gu"}:
                normalized = ac_norm
                conf_value = max(
                    ac_conf,
                    SCRIPT_INFERENCE_CONFIDENCE
                    if evaluation_text and infer_script_language(evaluation_text) == ac_norm
                    else ac_conf,
                )
                detected_source = "groq_whisper"
            elif normalized == ac_norm:
                conf_value = max(conf_value, ac_conf)
                detected_source = f"{detected_source}+groq_whisper"
            elif (
                normalized is None
                or conf_value < self.confidence_threshold
                or (
                    normalized not in SUPPORTED_LANGUAGES
                    and ac_norm in SUPPORTED_LANGUAGES
                    and ac_conf >= self.confidence_threshold
                )
                or (ac_norm not in SUPPORTED_LANGUAGES and ac_conf >= MIN_ACOUSTIC_UNSUPPORTED_CONFIDENCE)
                or (
                    ac_norm in SUPPORTED_LANGUAGES
                    and ac_norm != "en"
                    and ac_conf >= self.confidence_threshold
                    and (has_indic_acoustic or ac_conf >= conf_value - 0.10)
                )
            ):
                normalized = ac_norm
                conf_value = ac_conf
                detected_source = "groq_whisper"

        tokens = _tokenize_words(evaluation_text)
        opener_only = _is_opener_only(tokens)
        substantive_words, substantive_chars, indic_chars = _count_substantive_metrics(
            evaluation_text or "",
            tokens,
        )

        if evaluation_text and not is_end_of_turn:
            insufficient_mid_turn = opener_only or (
                substantive_words < MIN_MID_TURN_SUBSTANTIVE_WORDS
                and substantive_chars < MIN_MID_TURN_CHARS
                and indic_chars < MIN_SUBSTANTIVE_INDIC_CHARS
            )
            if insufficient_mid_turn:
                return LanguageGateResult(
                    language=self.default_language,
                    confidence=conf_value,
                    source=detected_source,
                    locked=False,
                    reason="awaiting_more_speech",
                    needs_fallback_detection=True,
                    provisional=True,
                    candidate_language=normalized,
                )

        if is_end_of_turn:
            self._pending_chunks.clear()

        if not normalized:
            if self._provisional_lock:
                self._locked_result = None
                self._provisional_lock = False
            return LanguageGateResult(
                language=self.default_language,
                confidence=conf_value,
                source=detected_source,
                locked=False,
                reason="unidentified_candidate",
                needs_fallback_detection=True,
                provisional=False,
                candidate_language=None,
            )

        if normalized not in SUPPORTED_LANGUAGES:
            if self._provisional_lock:
                self._locked_result = None
                self._provisional_lock = False
            return LanguageGateResult(
                language=self.default_language,
                confidence=conf_value,
                source=detected_source,
                locked=False,
                reason="unsupported_language",
                needs_fallback_detection=True,
                provisional=False,
                candidate_language=normalized,
            )

        if conf_value < self.confidence_threshold:
            if self._provisional_lock:
                self._locked_result = None
                self._provisional_lock = False
            return LanguageGateResult(
                language=self.default_language,
                confidence=conf_value,
                source=detected_source,
                locked=False,
                reason="low_confidence",
                needs_fallback_detection=True,
                provisional=False,
                candidate_language=normalized,
            )

        self._pending_chunks.clear()
        is_provisional = bool(is_end_of_turn and evaluation_text and opener_only and not force)
        reason = (
            "provisional_opener" if is_provisional else ("language_test_detection" if force else "confident_detection")
        )
        result = LanguageGateResult(
            language=normalized,
            confidence=conf_value,
            source=detected_source,
            locked=True,
            reason=reason,
            needs_fallback_detection=False,
            provisional=is_provisional,
            candidate_language=normalized,
        )
        self._locked_result = result
        self._provisional_lock = is_provisional
        # Hard-lock bookkeeping: only non-provisional locks count toward
        # stickiness. A language change resets the streak so a late pivot
        # can earn its own hard lock.
        if not is_provisional:
            if self._hard_locked_language and self._hard_locked_language != normalized:
                self._hard_locked_language = None
                self._confident_final_count = 0
            self._register_confident_final(normalized, evaluation_text, conf_value)
        return result

    def lock_explicit_choice(
        self,
        language: str,
        source: str = "choice_prompt",
    ) -> LanguageGateResult:
        if self._locked_result is not None and self._locked_result.locked and not self._provisional_lock:
            return self._locked_result
        normalized = normalize_language_code(language)
        if not normalized or normalized not in SUPPORTED_LANGUAGES:
            return LanguageGateResult(
                language=self.default_language,
                confidence=1.0,
                source=source,
                locked=False,
                reason="unsupported_language",
                needs_fallback_detection=True,
                provisional=False,
                candidate_language=normalized,
            )
        self._pending_chunks.clear()
        result = LanguageGateResult(
            language=normalized,
            confidence=1.0,
            source=source,
            locked=True,
            reason="explicit_user_selection",
            needs_fallback_detection=False,
            provisional=False,
            candidate_language=normalized,
        )
        self._locked_result = result
        self._provisional_lock = False
        # An explicit user choice is treated as authoritative evidence of
        # the target language, so it earns one hard-lock point immediately.
        if self._hard_locked_language and self._hard_locked_language != normalized:
            self._hard_locked_language = None
            self._confident_final_count = 0
        self._confident_final_count = max(self._confident_final_count, 1)
        return result

    def switch_explicit_choice(self, language: str) -> LanguageGateResult:
        normalized = normalize_language_code(language)
        raw_candidate = normalized or (
            language.strip().lower() if isinstance(language, str) and language.strip() else None
        )
        if not normalized or normalized not in SUPPORTED_LANGUAGES:
            return LanguageGateResult(
                language="en",
                confidence=1.0,
                source="explicit_switch",
                locked=False,
                reason="unsupported_language",
                needs_fallback_detection=True,
                provisional=False,
                candidate_language=raw_candidate,
            )
        self._pending_chunks.clear()
        result = LanguageGateResult(
            language=normalized,
            confidence=1.0,
            source="explicit_switch",
            locked=True,
            reason="explicit_language_switch",
            needs_fallback_detection=False,
            provisional=False,
            candidate_language=normalized,
        )
        self._locked_result = result
        self._provisional_lock = False
        # Explicit switch always invalidates a prior hard lock and starts a
        # fresh streak at 1 (the switch itself is confident evidence).
        if self._hard_locked_language and self._hard_locked_language != normalized:
            self._hard_locked_language = None
        self._confident_final_count = 1
        return result

    def force_default_lock(self, reason: str = "default_fallback") -> LanguageGateResult:
        if self._locked_result is not None and self._locked_result.locked and not self._provisional_lock:
            return self._locked_result
        self._pending_chunks.clear()
        result = LanguageGateResult(
            language=self.default_language,
            confidence=0.0,
            source="default",
            locked=True,
            reason=reason,
            needs_fallback_detection=False,
            provisional=False,
            candidate_language=self.default_language,
        )
        self._locked_result = result
        self._provisional_lock = False
        return result


def build_language_routing_telemetry(
    configured_default_language: str,
    detected_language: str | None,
    locked_language: str,
    confidence: float,
    detection_provider: str,
    detection_model: str,
    stt_route: STTRoute,
    tts_route: SpeechRoute,
    profile_route: VoiceProfileRoute,
    fallback_reason: str = "none",
) -> dict[str, Any]:
    return {
        "version": 1,
        "configured_default_language": configured_default_language,
        "detected_language": detected_language or locked_language,
        "locked_language": locked_language,
        "confidence": round(confidence, 3),
        "detection_provider": detection_provider,
        "detection_model": detection_model,
        "stt_provider": stt_route.provider,
        "stt_model": stt_route.model,
        "tts_provider": tts_route.provider,
        "tts_model": tts_route.model,
        "tts_voice_id": tts_route.voice_id,
        "selected_voice_id": profile_route.selected_voice_id,
        "profile_id": profile_route.profile_id,
        "fallback_reason": fallback_reason,
    }


def apply_language_routing_to_telemetry(
    current_telemetry: dict[str, Any] | None,
    routing_payload: dict[str, Any],
) -> dict[str, Any]:
    updated = dict(current_telemetry or {})
    updated["language_routing"] = routing_payload
    return updated


async def persist_language_routing(
    db,
    call_session_id: UUID,
    org_id: UUID,
    routing_payload: dict[str, Any],
) -> None:
    call = await db.scalar(select(Call).where(Call.id == call_session_id, Call.org_id == org_id).with_for_update())
    if call:
        await db.commit()


def confidence_bucket(confidence: float) -> str:
    if confidence >= 0.85:
        return "high"
    if confidence >= 0.75:
        return "medium"
    if confidence > 0.0:
        return "low"
    return "none"


def log_language_routing(
    call_id: UUID | str,
    profile_id: str,
    locked_language: str,
    stt_route: STTRoute,
    tts_route: SpeechRoute,
    confidence: float,
    fallback_reason: str,
) -> None:
    logger.info(
        "language_routing_locked call_id=%s profile=%s locked_language=%s "
        "stt=%s/%s tts=%s/%s confidence_bucket=%s fallback_reason=%s",
        str(call_id),
        profile_id,
        locked_language,
        stt_route.provider,
        stt_route.model,
        tts_route.provider,
        tts_route.model,
        confidence_bucket(confidence),
        fallback_reason,
    )
