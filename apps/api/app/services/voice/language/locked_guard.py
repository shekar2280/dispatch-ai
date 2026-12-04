from dataclasses import dataclass

from app.services.voice.language.controller import SUPPORTED_LANGUAGES, normalize_language_code

MAX_UNSUPPORTED_TURNS = 2


@dataclass(frozen=True)
class GuardAction:
    action: str
    language: str | None = None


class LockedLanguageGuard:
    def __init__(self) -> None:
        self.pending_language: str | None = None
        self.unsupported_turns = 0

    def on_turn(self, text: str | None, detected_language: str | None) -> GuardAction:
        from app.services.voice.workflow.spoken import confirmation_intent

        detected = normalize_language_code(detected_language) or (detected_language or None)
        if self.pending_language:
            target = self.pending_language
            self.pending_language = None
            decision = confirmation_intent(text)
            if decision is True or detected == target:
                return GuardAction("switch", target)
            if decision is False:
                return GuardAction("stay")
        if not detected:
            self.unsupported_turns = 0
            return GuardAction("noop")
        if detected in SUPPORTED_LANGUAGES:
            self.unsupported_turns = 0
            self.pending_language = detected
            return GuardAction("confirm_switch", detected)
        self.unsupported_turns += 1
        if self.unsupported_turns >= MAX_UNSUPPORTED_TURNS:
            return GuardAction("transfer", detected)
        return GuardAction("offer_reception", detected)
