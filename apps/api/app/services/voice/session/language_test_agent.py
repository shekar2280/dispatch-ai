"""The tiny Agent subclass used for the language-identification handshake.

This is a single-turn verifier with no tools — it only confirms the detected
language to the caller and then hands off to the full ClinicVoiceAgent.
"""

from typing import Any
from uuid import UUID

from livekit.agents.voice import Agent

from app.services.voice.session.confirmation import ConfirmationGate
from app.services.voice.session.instrumentation import sync_turn_context, tap_stt_node
from app.services.voice.workflow.state import VoiceWorkflowState


class LanguageTestVoiceAgent(Agent):
    def __init__(
        self,
        system_prompt: str,
        language: str = "en",
        room: Any = None,
    ):
        super().__init__(instructions=system_prompt)
        self.language = language
        self.room = room
        self.call_session_id: UUID | None = None
        self.confirmation = ConfirmationGate()
        self.workflow = VoiceWorkflowState()
        self.outcome_tracker = {
            "intent": "LANGUAGE_TEST",
            "call_outcome": "language_test",
            "caller_name": None,
            "chief_complaint": None,
        }
        self.telemetry = None
        self.recovery_context = None
        self.pending_language_switch = None
        self.turn_language_handler = None
        self.audio_frame_tap = None
        self.stt_event_tap = None
        self.last_turn_unsupported = False
        self.last_turn_low_confidence = False
        self.last_stt_confidence: float | None = None
        self.stt_confidence_history: list[float] = []

    def observe_caller_turn(self, event_id: str, text: str) -> None:
        pass

    async def stt_node(self, audio, model_settings):
        async for event in tap_stt_node(self, audio, model_settings):
            yield event

    async def on_user_turn_completed(self, turn_ctx, new_message):
        pending = getattr(self, "pending_language_switch", None)
        if pending is not None:
            await pending
            self.pending_language_switch = None
        handler = getattr(self, "turn_language_handler", None)
        if handler is not None:
            await handler(turn_ctx, new_message)
        sync_turn_context(turn_ctx, self.instructions, isolate_turns=True)
        self.observe_caller_turn(new_message.id, new_message.text_content or "")
