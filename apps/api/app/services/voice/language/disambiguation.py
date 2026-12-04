from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any

from app.services.audio.voice_configuration import DEEPGRAM_VOICE_LANGUAGES

logger = logging.getLogger("dispatch.voice.language_disambig")


SUPPORTED_LANGUAGES: frozenset[str] = frozenset(DEEPGRAM_VOICE_LANGUAGES)

_ENGLISH_NAMES: dict[str, str] = {
    "english": "en",
    "inglish": "en",
    "angrezi": "en",
    "angreji": "en",
    "ingreji": "en",
    "ingresh": "en",
    "ingrish": "en",
    "hindi": "hi",
    "hindee": "hi",
    "hindee bhasha": "hi",
    "hindustani": "hi",
    "marathi": "mr",
    "marati": "mr",
    "bengali": "bn",
    "bangla": "bn",
    "bangali": "bn",
    "tamil": "ta",
    "thamil": "ta",
    "telugu": "te",
    "telegu": "te",
    "kannada": "kn",
    "canada": "kn",
    "kanada": "kn",
    "gujarati": "gu",
    "gujrati": "gu",
}

_NATIVE_NAMES: dict[str, str] = {
    "अंग्रेज़ी": "en",
    "अंग्रेजी": "en",
    "इंग्लिश": "en",
    "इंग्लिस": "en",
    "इंग्रजी": "en",
    "ஆங்கிலம்": "en",
    "ஆங்கிலத்": "en",
    "இங்கிலீஷ்": "en",
    "ఇంగ్లీష్": "en",
    "ఇంగ్లిష్": "en",
    "ಇಂಗ್ಲಿಷ್": "en",
    "ಇಂಗ್ಲೀಷ್": "en",
    "ইংরেজি": "en",
    "ইংলিশ": "en",
    "ઇંગ્લિશ": "en",
    "અંગ્રેજી": "en",
    "हिंदी": "hi",
    "हिन्दी": "hi",
    "హిందీ": "hi",
    "ಹಿಂದಿ": "hi",
    "হিন্দি": "hi",
    "હિન્દી": "hi",
    "இந்தி": "hi",
    "ஹிந்தி": "hi",
    "मराठी": "mr",
    "বাংলা": "bn",
    "বাংগালী": "bn",
    "বাঙালী": "bn",
    "தமிழ்": "ta",
    "தமிழ": "ta",
    "తెలుగు": "te",
    "ಕನ್ನಡ": "kn",
    "ગુજરાતી": "gu",
}

_CHANGE_CUES: frozenset[str] = frozenset(
    {
        "speak",
        "talk",
        "language",
        "in",
        "switch",
        "change",
        "continue",
        "prefer",
        "please",
        "only",
        "mein",
        "me",
        "baat",
        "bolo",
        "boliye",
        "bolna",
        "madhe",
        "bola",
        "bolun",
        "kotha",
        "pesunga",
        "pesu",
        "lo",
        "matladandi",
        "matladu",
        "maatadi",
        "mathadi",
        "alli",
        "nalli",
        "ma",
        "vaat",
        "में",
        "मे",
        "बात",
        "बोलो",
        "बोलिए",
        "बोलें",
        "करो",
        "कीजिए",
        "भाषा",
        "मध्ये",
        "मधे",
        "बोला",
        "बोलू",
        "ভাষায়",
        "কথা",
        "বলুন",
        "বলো",
        "বলবেন",
        "பேசுங்க",
        "பேசுங்கள்",
        "பேசு",
        "பேசலாம்",
        "மொழியில்",
        "மொழி",
        "లో",
        "మాట్లాడండి",
        "మాట్లాడు",
        "మాట్లాడతాను",
        "మాట్లాడుతాను",
        "భాషలో",
        "భాష",
        "ಮಾತನಾಡಿ",
        "ಮಾತಾಡಿ",
        "ನಲ್ಲಿ",
        "ಅಲ್ಲಿ",
        "ಭಾಷೆಯಲ್ಲಿ",
        "ಭಾಷೆ",
        "માં",
        "બોલો",
        "વાત",
        "ભાષામાં",
        "ભાષા",
    }
)

_MAX_BARE_CHOICE_WORDS = 3

_WORD_SPLIT = re.compile(r"[^\wऀ-ॿঀ-৿઀-૿஀-௿ఀ-౿ಀ-೿]+")


def _fold_ascii(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in nfkd if not (unicodedata.category(ch) == "Mn" and ord(ch) < 0x0300 + 256))
    return stripped.casefold()


def _tokens(text: str) -> list[str]:
    from app.services.voice.language.localization import normalized_consent

    return normalized_consent(text.casefold()).split()


def languages_named(
    text: str,
    supported: frozenset[str] = SUPPORTED_LANGUAGES,
) -> list[str]:
    if not text or not text.strip():
        return []
    hits: list[tuple[int, str]] = []
    for needle, code in _NATIVE_NAMES.items():
        position = text.find(needle)
        if position >= 0 and code in supported:
            hits.append((position, code))
    from app.services.voice.language.localization import normalized_consent

    folded = " ".join(normalized_consent(_fold_ascii(text)).split())
    for name, code in _ENGLISH_NAMES.items():
        if code not in supported:
            continue
        match = re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", folded)
        if match:
            hits.append((match.start(), code))
    ordered: list[str] = []
    for _, code in sorted(hits):
        if code not in ordered:
            ordered.append(code)
    return ordered


def match_language_choice(
    text: str,
    supported: frozenset[str] = SUPPORTED_LANGUAGES,
) -> str | None:
    named = languages_named(text, supported)
    return named[0] if named else None


def language_change_request(text: str, current_language: str | None) -> str | None:
    candidates = [code for code in languages_named(text) if code != current_language]
    if len(candidates) != 1:
        return None
    tokens = _tokens(text)
    if len(tokens) <= _MAX_BARE_CHOICE_WORDS:
        return candidates[0]
    if any(token in _CHANGE_CUES for token in tokens):
        return candidates[0]
    for needle, code in _NATIVE_NAMES.items():
        if code == candidates[0] and any(token.startswith(needle) and token != needle for token in tokens):
            return candidates[0]
    return None


class DisambigState:
    IDLE = "idle"
    PROMPTED = "prompted"
    RETRY = "retry"
    RESOLVED = "resolved"
    GIVEN_UP = "given_up"


def should_trigger_disambiguation(
    agent: Any,
    *,
    low_threshold: float,
    text: str,
) -> bool:
    if getattr(agent, "disambiguation_attempted", False):
        return False
    if not text or not text.strip():
        return False
    confidence = getattr(agent, "last_stt_confidence", None)
    if confidence is None:
        return False
    try:
        return float(confidence) < float(low_threshold)
    except (TypeError, ValueError):
        return False


def _understood(agent: Any, text: str, threshold: float) -> bool:
    confidence = getattr(agent, "last_stt_confidence", None)
    if not text or confidence is None:
        return False
    try:
        return float(confidence) >= float(threshold)
    except (TypeError, ValueError):
        return False


class LanguageDisambigCoordinator:
    def __init__(
        self,
        *,
        primary_language: str,
        low_confidence_threshold: float,
        voice_profile: str = "female",
        apply_switch: Any = None,
        play_prompt: Any = None,
        play_ack: Any = None,
        on_give_up: Any = None,
    ) -> None:
        self.primary_language = primary_language
        self.low_confidence_threshold = float(low_confidence_threshold)
        self.voice_profile = voice_profile
        self._apply_switch = apply_switch
        self._play_prompt = play_prompt
        self._play_ack = play_ack
        self._on_give_up = on_give_up
        self.state: str = DisambigState.IDLE
        self.last_matched_language: str | None = None

    @property
    def settled(self) -> bool:
        return self.state in (DisambigState.RESOLVED, DisambigState.GIVEN_UP)

    async def maybe_handle_turn(
        self,
        agent: Any,
        *,
        text: str,
    ) -> bool:
        text_clean = (text or "").strip()
        if self.settled:
            return False

        if self.state == DisambigState.IDLE:
            if _understood(agent, text_clean, self.low_confidence_threshold):
                self._confirm_primary(agent)
                return False
            if not should_trigger_disambiguation(
                agent,
                low_threshold=self.low_confidence_threshold,
                text=text_clean,
            ):
                return False
            agent.disambiguation_attempted = True
            agent.workflow.agent_paused = True
            self.state = DisambigState.PROMPTED
            await self._ask()
            logger.info(
                "Disambig asked primary=%s confidence=%s text=%r",
                self.primary_language,
                getattr(agent, "last_stt_confidence", None),
                text_clean[:80],
            )
            return True

        choice = match_language_choice(text_clean)
        if choice:
            await self._commit_switch(agent, choice)
            return True
        if _understood(agent, text_clean, self.low_confidence_threshold):
            self._confirm_primary(agent)
            return False
        if self.state == DisambigState.PROMPTED:
            self.state = DisambigState.RETRY
            await self._ask()
            logger.info("Disambig reply unclear reply=%r; asking again", text_clean[:80])
            return True

        self.state = DisambigState.GIVEN_UP
        logger.warning("Disambig gave up reply=%r", text_clean[:80])
        if self._on_give_up:
            try:
                await self._on_give_up()
            except Exception:
                logger.exception("Disambig give-up handler failed")
        return True

    def _confirm_primary(self, agent: Any) -> None:
        self.state = DisambigState.RESOLVED
        self.last_matched_language = self.primary_language
        agent.workflow.agent_paused = False

    async def _commit_switch(self, agent: Any, target_lang: str) -> None:
        self.state = DisambigState.RESOLVED
        self.last_matched_language = target_lang
        if self._apply_switch:
            try:
                await self._apply_switch(target_lang)
            except Exception:
                logger.exception("Disambig apply_switch failed target=%s", target_lang)
        if self._play_ack:
            try:
                await self._play_ack(target_lang, self.voice_profile)
            except Exception:
                logger.exception("Disambig play_ack failed target=%s", target_lang)
        agent.workflow.agent_paused = False
        agent.language = target_lang
        logger.info("Disambig resolved target=%s profile=%s", target_lang, self.voice_profile)

    async def _ask(self) -> None:
        if not self._play_prompt:
            return
        from app.services.voice.language.localization import disambig_prompt_key, disambig_prompt_text

        try:
            await self._play_prompt(
                disambig_prompt_text(self.primary_language),
                "disambig",
                f"{disambig_prompt_key(self.primary_language)}.mp3",
            )
        except Exception:
            logger.exception("Disambig prompt playback failed")
