from dataclasses import dataclass
from typing import Any

from app.services.voice.language.controller import (
    SUPPORTED_LANGUAGES,
    classify_first_utterance,
    explicit_language_request,
    normalize_language_code,
    parse_fallback_language_choice,
)


@dataclass(frozen=True)
class RegionStateAction:
    action: str
    target_language: str
    switch_stt_language: str | None
    reason: str
    locked: bool


class RegionLanguageStateMachine:
    def __init__(
        self,
        primary_language: str,
        fallback_languages: tuple[str, ...] | list[str] = ("hi", "en"),
        region_code: str | None = None,
    ) -> None:
        norm_primary = normalize_language_code(primary_language) or "en"
        self.primary_language = norm_primary if norm_primary in SUPPORTED_LANGUAGES else "en"
        cleaned_fallbacks = [code for code in fallback_languages if code in {"hi", "en"}]
        for code in ("hi", "en"):
            if code not in cleaned_fallbacks:
                cleaned_fallbacks.append(code)
        self.fallback_languages = tuple(cleaned_fallbacks[:2])
        self.region_code = region_code
        self.state = "WAITING_FIRST"
        self.first_utterance_result: str | None = None
        self.reprompt_count = 0
        self.fallback_ask_count = 0
        self.fallback_asked = False
        self.fallback_reply: str | None = None
        self.final_language = self.primary_language
        self.exit_reason: str | None = None
        self.last_unsupported_language: str | None = None

    @property
    def is_locked(self) -> bool:
        return self.state in {"LOCKED_PRIMARY", "LOCKED_HI", "LOCKED_EN", "LOCKED_OTHER"}

    @property
    def locked_language(self) -> str | None:
        return self.final_language if self.is_locked else None

    def _lock_action_for(self, target_language: str, action: str, reason: str) -> RegionStateAction:
        self.final_language = target_language
        if target_language == "hi":
            self.state = "LOCKED_HI"
        elif target_language == "en":
            self.state = "LOCKED_EN"
        elif target_language == self.primary_language:
            self.state = "LOCKED_PRIMARY"
        else:
            self.state = "LOCKED_OTHER"
        return RegionStateAction(
            action=action,
            target_language=target_language,
            switch_stt_language=target_language
            if target_language != self.primary_language or action != "lock"
            else None,
            reason=reason,
            locked=True,
        )

    def lock_to(self, language: str, reason: str) -> RegionStateAction:
        return self._lock_action_for(language, "explicit_switch", reason)

    def on_silence_timeout(self) -> RegionStateAction:
        if self.state == "WAITING_FIRST":
            if self.first_utterance_result is None:
                self.first_utterance_result = "silence"
            if self.reprompt_count == 0:
                self.reprompt_count = 1
                return RegionStateAction(
                    action="reprompt_primary",
                    target_language=self.primary_language,
                    switch_stt_language=None,
                    reason="silence_reprompt",
                    locked=False,
                )
            self.state = "EXIT"
            self.exit_reason = "silence_timeout"
            return RegionStateAction(
                action="exit",
                target_language=self.primary_language,
                switch_stt_language=None,
                reason="silence_timeout",
                locked=False,
            )
        if self.state == "ASKING_FALLBACK":
            if self.fallback_ask_count < 2:
                self.fallback_ask_count += 1
                return RegionStateAction(
                    action="ask_fallback",
                    target_language=self.primary_language,
                    switch_stt_language="multi",
                    reason="fallback_silence_reask",
                    locked=False,
                )
            return self._lock_action_for(self.fallback_languages[0], "switch_and_lock", "fallback_default_lock")
        return RegionStateAction(
            action="noop",
            target_language=self.final_language,
            switch_stt_language=None,
            reason="already_settled",
            locked=self.is_locked,
        )

    def on_transcript(self, transcript: str | None, confidence: float | None = None) -> RegionStateAction:
        if self.state == "EXIT":
            return RegionStateAction(
                action="noop",
                target_language=self.final_language,
                switch_stt_language=None,
                reason="exited",
                locked=False,
            )

        if self.is_locked:
            explicit = explicit_language_request(transcript)
            if explicit in SUPPORTED_LANGUAGES and explicit != self.final_language:
                return self._lock_action_for(explicit, "explicit_switch", "explicit_language_request")
            return RegionStateAction(
                action="noop",
                target_language=self.final_language,
                switch_stt_language=None,
                reason="already_locked",
                locked=True,
            )

        if self.state == "ASKING_FALLBACK":
            cleaned = (transcript or "").strip()
            if cleaned:
                self.fallback_reply = cleaned
            explicit = explicit_language_request(cleaned)
            if explicit == self.primary_language:
                return self._lock_action_for(self.primary_language, "switch_and_lock", "explicit_primary_revert")
            choice = parse_fallback_language_choice(cleaned, self.fallback_languages)
            if choice in {"hi", "en"}:
                return self._lock_action_for(choice, "switch_and_lock", "fallback_choice_confirmed")
            if explicit in SUPPORTED_LANGUAGES:
                return self._lock_action_for(explicit, "switch_and_lock", "explicit_language_request")
            recheck = classify_first_utterance(cleaned, confidence, self.primary_language, self.fallback_languages)
            if recheck.outcome == "match":
                return self._lock_action_for(self.primary_language, "switch_and_lock", "fallback_primary_match")
            if recheck.outcome == "other" and recheck.detected_language in SUPPORTED_LANGUAGES:
                return self._lock_action_for(
                    recheck.detected_language, "switch_and_lock", "fallback_detected_supported_language"
                )
            if recheck.outcome == "other" and recheck.detected_language:
                self.last_unsupported_language = recheck.detected_language
            if self.fallback_ask_count < 2:
                self.fallback_ask_count += 1
                return RegionStateAction(
                    action="ask_fallback",
                    target_language=self.primary_language,
                    switch_stt_language="multi",
                    reason="fallback_unclear_reask",
                    locked=False,
                )
            if self.last_unsupported_language:
                self.state = "EXIT"
                self.exit_reason = "unsupported_language"
                return RegionStateAction(
                    action="exit",
                    target_language=self.fallback_languages[0],
                    switch_stt_language=None,
                    reason="unsupported_language",
                    locked=False,
                )
            return self._lock_action_for(self.fallback_languages[0], "switch_and_lock", "fallback_default_lock")

        classification = classify_first_utterance(
            transcript,
            confidence,
            self.primary_language,
            self.fallback_languages,
        )
        self.first_utterance_result = classification.outcome
        if classification.outcome == "match":
            return self._lock_action_for(self.primary_language, "lock", classification.reason)
        if classification.outcome in {"silence", "unusable"}:
            if self.reprompt_count == 0:
                self.reprompt_count = 1
                return RegionStateAction(
                    action="reprompt_primary",
                    target_language=self.primary_language,
                    switch_stt_language=None,
                    reason=classification.reason,
                    locked=False,
                )
            self.state = "EXIT"
            self.exit_reason = "unintelligible_first_turn"
            return RegionStateAction(
                action="exit",
                target_language=self.primary_language,
                switch_stt_language=None,
                reason="unintelligible_first_turn",
                locked=False,
            )

        if classification.explicit_choice in SUPPORTED_LANGUAGES:
            return self._lock_action_for(
                classification.explicit_choice,
                "explicit_switch",
                classification.reason,
            )

        if (
            classification.reason in {"foreign_indic_script", "devanagari_mismatch"}
            and classification.detected_language in SUPPORTED_LANGUAGES
        ):
            return self._lock_action_for(classification.detected_language, "switch_and_lock", classification.reason)

        if classification.detected_language and classification.detected_language not in SUPPORTED_LANGUAGES:
            self.last_unsupported_language = classification.detected_language

        self.state = "ASKING_FALLBACK"
        self.fallback_asked = True
        self.fallback_ask_count = 1
        return RegionStateAction(
            action="ask_fallback",
            target_language=self.primary_language,
            switch_stt_language="multi",
            reason=classification.reason,
            locked=False,
        )

    def telemetry_fields(self) -> dict[str, Any]:
        return {
            "region_code": self.region_code,
            "primary_language": self.primary_language,
            "first_utterance_result": self.first_utterance_result,
            "fallback_asked": self.fallback_asked,
            "fallback_reply": self.fallback_reply,
            "final_language": self.final_language,
            "exit_reason": self.exit_reason,
            "routing_state": self.state,
        }
