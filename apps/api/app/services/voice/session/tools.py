import asyncio
import json
import logging
import math
import re
from contextlib import suppress
from typing import Any
from uuid import UUID

from livekit.agents import RunContext, StopResponse, llm
from livekit.agents.types import FlushSentinel
from livekit.agents.voice import Agent

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.services.audio.voice_configuration import EARLY_ACCESS_SPOKEN_LANGUAGES
from app.services.voice.language.localization import phrase
from app.services.voice.session.confirmation import ConfirmationGate, reply_corrects_name
from app.services.voice.session.filler import with_delayed_voice_filler as _with_delayed_voice_filler
from app.services.voice.session.instrumentation import (
    sync_turn_context as _sync_turn_context,
)
from app.services.voice.session.instrumentation import (
    tap_stt_node as _tap_stt_node,
)
from app.services.voice.session.language_test_agent import LanguageTestVoiceAgent
from app.services.voice.session.prompts import format_friendly_date
from app.services.voice.tool_execution import execute_tool_call
from app.services.voice.workflow.state import VoiceWorkflowState, WorkflowStage

__all__ = ["ClinicVoiceAgent", "LanguageTestVoiceAgent"]

BOOKING_ATTEMPTS = 2
BOOKING_ATTEMPT_TIMEOUT_SECONDS = 20.0
INLINE_READ_TIMEOUT_SECONDS = 12.0
MAX_CONSECUTIVE_BACKEND_FAILURES = 2
TTS_SEGMENT_MAX_CHARS = 1200
FAQ_FALLBACK_ANSWER = "Please contact reception during office hours for details."


def _parse_json_dict(value) -> dict | None:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        return None
    try:
        parsed = json.loads(value)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _is_system_failure(result) -> bool:
    data = _parse_json_dict(result)
    return data is None or str(data.get("status") or "") in {"error", "unavailable", "busy"}


def _is_identity_failure(result) -> bool:
    data = _parse_json_dict(result)
    return data is None or "verified" not in data


logger = logging.getLogger(__name__)

_NAME_LEAD_IN = re.compile(
    r"^\s*(?:(?:actually|sorry|no)[,;:]?\s+)?"
    r"(?:(?:i'm|i am|we are|we're)\s+)?(?:booking\s+)?"
    r"(?:(?:for\s+(?:my\s+)?(?:mother|father|mom|dad|wife|husband|spouse|son|daughter|child|parent|friend))\s+|"
    r"(?:my name is|this is|i am|i'm|it is|it's)\s+|"
    r"मेरा नाम\s*|माझं नाव\s*|माझे नाव\s*|আমার নাম\s*হচ্ছে\s*|আমার নাম\s*|"
    r"என் பெயர்\s*|నా పేరు\s*|ನನ್ನ ಹೆಸರು\s*|મારું નામ\s*)",
    flags=re.IGNORECASE,
)

_TITLE_PREFIX = re.compile(r"^(?:dr|mr|mrs|ms|miss|prof|sri|smt)\.?\s+", flags=re.IGNORECASE)
_HYPHEN_OR_DOT_SPELLED = re.compile(r"(?<![A-Za-z])([A-Za-z](?:[.\-]+[A-Za-z])+)\.?$")
_SPACE_SPELLED_RUN = re.compile(r"(?<![A-Za-z])([A-Za-z]\.?(?:\s+[A-Za-z]\.?)+)(?![A-Za-z])")


def _reconstruct_spelled_name(value: str) -> str:
    tokens = []
    for tok in value.split():
        m = _HYPHEN_OR_DOT_SPELLED.match(tok)
        if m:
            tokens.append("".join(re.findall(r"[A-Za-z]", m.group(1))).capitalize())
        else:
            tokens.append(tok)
    joined = " ".join(tokens)

    def _collapse(match: re.Match[str]) -> str:
        letters = re.findall(r"[A-Za-z]", match.group(1))
        return "".join(letters).capitalize()

    return _SPACE_SPELLED_RUN.sub(_collapse, joined)


def _spoken_full_name(value: str) -> tuple[str, str, str]:
    cleaned = _NAME_LEAD_IN.sub("", value)
    cleaned = re.sub(r"\s+(?:है|हैं|आहे|आहेत|হয়|হচ্ছে|છે|ಎಂದು|ஆகும்)\s*$", "", cleaned)
    cleaned = _TITLE_PREFIX.sub("", cleaned.strip())
    cleaned = _reconstruct_spelled_name(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(' .,!?:;"')
    parts = cleaned.split(" ", 1)
    return (parts[0] if parts else "", parts[1] if len(parts) > 1 else "", cleaned)


def _has_non_latin(text: str) -> bool:
    return any(ord(c) > 0x024F and c not in " .-'" for c in text)


def _validate_latin_args(**fields: str) -> str | None:
    bad = [k for k, v in fields.items() if v and _has_non_latin(v)]
    if bad:
        return json.dumps(
            {
                "status": "transliteration_required",
                "message": (
                    f"The following fields contain non-English script: {', '.join(bad)}. "
                    "Re-submit with English/Latin transliteration "
                    "(e.g. 'రాజు' → 'Raju', 'सुरेश' → 'Suresh')."
                ),
            }
        )
    return None


def _is_name_correction(value: str) -> bool:
    return bool(_NAME_LEAD_IN.match(value))


class ClinicVoiceAgent(Agent):
    def __init__(
        self,
        system_prompt: str,
        org_id: UUID | None = None,
        caller_phone: str | None = None,
        emergency_phone: str = "112",
        room: Any = None,
        language: str = "en",
    ):
        super().__init__(instructions=system_prompt)
        self.language = language
        self.org_id = org_id
        self.caller_phone = caller_phone or ""
        self.emergency_phone = emergency_phone or "112"
        self.room = room
        self.call_session_id: UUID | None = None
        self.confirmation = ConfirmationGate()
        self.workflow = VoiceWorkflowState(caller_phone=self.caller_phone)

        self.outcome_tracker = {
            "intent": "ADMIN",
            "call_outcome": "inquiry",
            "caller_name": None,
            "chief_complaint": None,
        }
        self.telemetry = None
        self.recovery_context = None
        self.reception_requester = None
        self.pending_language_switch = None
        self.turn_language_handler = None
        self.audio_frame_tap = None
        self.stt_event_tap = None
        self.last_turn_unsupported = False
        self.last_turn_low_confidence = False
        self.last_stt_confidence: float | None = None
        self.stt_confidence_history: list[float] = []
        self.disambiguation_attempted: bool = False
        self.clinic_tz: str = ""
        self.pending_booking_ack: dict | None = None
        self._booking_job: dict | None = None
        self.provider = settings.PRIMARY_LLM_PROVIDER
        self.model = (
            settings.GROQ_MODEL
            if settings.PRIMARY_LLM_PROVIDER == "groq" and settings.GROQ_API_KEY
            else settings.GEMINI_MODEL
        )
        self.llm_plugin_provider = self.provider
        self.llm_plugin_model = self.model

    def _use_llm_route(self, route) -> None:
        from app.services.voice.providers.llm_factory import build_llm_for_route

        self._llm = build_llm_for_route(route)
        self.provider = route.provider
        self.model = route.model
        self.llm_plugin_provider = route.provider
        self.llm_plugin_model = route.model

    @property
    def llm_route_key(self) -> str:
        from app.services.voice.providers.router import route_key

        return route_key(self.provider, self.model)

    def _llm_output_cap(self) -> int:
        return (
            settings.VOICE_GROQ_MAX_COMPLETION_TOKENS
            if self.provider == "groq"
            else settings.VOICE_LLM_MAX_OUTPUT_TOKENS
        )

    async def _reserve_llm_on_chain(self, payload: str):
        from fastapi import HTTPException

        from app.services.voice.providers.budget import reserve_llm
        from app.services.voice.providers.circuit_breaker import circuit_breaker
        from app.services.voice.providers.router import provider_router

        tried: set[str] = set()
        while self.llm_route_key not in tried:
            tried.add(self.llm_route_key)
            try:
                return await reserve_llm(
                    payload,
                    provider=self.provider,
                    model=self.model,
                    max_completion_tokens=self._llm_output_cap(),
                )
            except HTTPException as exc:
                logger.warning(
                    "Voice LLM reservation failed call=%s provider=%s model=%s status=%s detail=%s",
                    self.call_session_id,
                    self.provider,
                    self.model,
                    exc.status_code,
                    exc.detail,
                )
                circuit_breaker.record_failure(self.llm_route_key, status_code=exc.status_code, retry_after=60)
                next_route = provider_router.next_route(self.llm_route_key)
                if next_route is None:
                    return None
                self._use_llm_route(next_route)
        return None

    async def _publish_room_tool(self, action: str) -> None:
        if not self.room or not self.room.local_participant:
            return
        payload = json.dumps(
            {
                "type": "tool",
                "action": action,
                "call_id": str(self.call_session_id) if self.call_session_id else None,
            }
        ).encode("utf-8")
        with suppress(Exception):
            await self.room.local_participant.publish_data(payload, reliable=True)

    @property
    def workflow_stage(self) -> str:
        return self.workflow.stage.value

    @workflow_stage.setter
    def workflow_stage(self, stage_val: WorkflowStage | str):
        self.workflow.transition_to(stage_val)

    @property
    def state(self) -> VoiceWorkflowState:
        return self.workflow

    def observe_caller_turn(self, event_id, text):
        if event_id != self.confirmation.turn_id:
            self.workflow.pending_slot_search_response = False
            self.workflow.pending_booking_readback = False
            self.pending_booking_ack = None
        self.confirmation.observe(event_id, text)

    async def stt_node(self, audio, model_settings):
        async for event in _tap_stt_node(self, audio, model_settings):
            yield event

    async def on_user_turn_completed(self, turn_ctx, new_message):
        pending = getattr(self, "pending_language_switch", None)
        if pending is not None:
            await pending
            self.pending_language_switch = None
        disambig = getattr(self, "disambig_coordinator", None)
        disambig_consumed = False
        if disambig is not None:
            try:
                disambig_consumed = await disambig.maybe_handle_turn(
                    self,
                    text=new_message.text_content or "",
                )
            except Exception:
                logger.exception("Disambig coordinator handler failed")
        handler = getattr(self, "turn_language_handler", None)
        if handler is not None and not disambig_consumed:
            await handler(turn_ctx, new_message)
        _sync_turn_context(turn_ctx, self.instructions, isolate_turns=False)
        self.observe_caller_turn(new_message.id, new_message.text_content or "")

    async def llm_node(self, chat_ctx, tools, model_settings):
        try:
            async for chunk in self._llm_node_impl(chat_ctx, tools, model_settings):
                yield chunk
        except (asyncio.CancelledError, StopResponse):
            raise
        except Exception:
            logger.exception("Voice reply generation crashed call=%s", self.call_session_id)
            yield phrase("connection", self.language)

    async def _llm_node_impl(self, chat_ctx, tools, model_settings):
        if self.workflow.agent_paused or self.workflow.service_unavailable:
            return
        from app.services.voice.workflow.responses import (
            booking_readback_response,
            clarify_name_response,
            farewell_response,
            slot_search_response,
        )
        from app.services.voice.workflow.router import (
            match_cancellation,
            match_emergency,
            match_faq,
            match_offered_slot,
            match_reschedule,
            match_transfer,
            match_yes_no,
        )

        response_only = getattr(model_settings, "tool_choice", None) == "none"
        latest_text = self._latest_user_text(chat_ctx)
        if self._is_post_tool_turn(chat_ctx):
            reply = self._deterministic_post_tool_reply()
            if reply:
                yield reply
                return
        if not latest_text or response_only:
            if self.workflow.pending_slot_search_response:
                self.workflow.pending_slot_search_response = False
                yield slot_search_response(self.workflow.last_slot_search or {}, language=self.language)
                return
            if self.workflow.pending_booking_readback:
                self.workflow.pending_booking_readback = False
                yield booking_readback_response(self.confirmation.proposal or {}, language=self.language)
                return
        if latest_text and self.workflow.stage == WorkflowStage.RECOVERY and self.recovery_context:
            outcome: dict = {}
            async for chunk in self._handle_recovery_turn(latest_text, outcome):
                yield chunk
            if outcome.get("consumed"):
                return

        if (
            latest_text
            and not getattr(self, "last_turn_unsupported", False)
            and not getattr(self, "last_turn_low_confidence", False)
        ):
            if match_emergency(latest_text):
                result = await self.deflect_emergency(emergency_details=latest_text)
                yield phrase("emergency", self.language) if self.language != "en" else result
                return
            if self._is_closing_turn(latest_text):
                self._request_hangup()
                yield phrase("goodbye", self.language) if self.language != "en" else farewell_response()
                return
            if match_transfer(latest_text):
                if await self._transfer_to_staff("caller_requested"):
                    yield "Connecting you with our reception desk right now, please hold for just a moment."
                elif self.language == "en":
                    yield "I can't connect you to reception right now. Please contact the clinic directly."
                else:
                    yield phrase("busy", self.language)
                return
            if not self.workflow.patient_verified:
                recent = self._recent_user_text(chat_ctx)
                if match_cancellation(recent):
                    self.workflow.intent = "cancel"
                elif match_reschedule(recent):
                    self.workflow.intent = "reschedule"

        if self._booking_job is not None and not response_only:
            async for chunk in self._commit_booking_with_progress():
                yield chunk
            return

        if (
            latest_text
            and self.workflow.reschedule_new_slot
            and self.workflow.reschedule_target_appointment_id
            and not response_only
        ):
            from app.services.voice.workflow.spoken import (
                ask_new_time_reply,
                booking_failed_reply,
                confirmation_intent,
                moved_reply,
            )

            lang = self.language or "en"
            new_slot = dict(self.workflow.reschedule_new_slot)
            decision = confirmation_intent(latest_text)
            if decision is False:
                self.workflow.reschedule_new_slot = None
                yield ask_new_time_reply(lang)
                return
            if decision is True:
                target_id = str(self.workflow.reschedule_target_appointment_id)
                self.workflow.reschedule_new_slot = None
                res: dict = {}
                try:
                    async with AsyncSessionLocal() as db:
                        res = await execute_tool_call(
                            tool_name="reschedule_appointment",
                            arguments={
                                "operation_key": (
                                    f"voice-reschedule:{self.call_session_id}:{target_id}:"
                                    f"{new_slot['slot_date']}:{new_slot['slot_time']}"
                                ),
                                "appointment_id": target_id,
                                "new_date": new_slot["slot_date"],
                                "new_time": new_slot["slot_time"],
                            },
                            db=db,
                            org_id=self.org_id,
                            clean_phone=self.caller_phone,
                            call_session_id=self.call_session_id,
                        )
                except Exception:
                    logger.warning("Agreed-slot reschedule failed call=%s", self.call_session_id, exc_info=True)
                if isinstance(res, dict) and res.get("status") == "success":
                    self.outcome_tracker["call_outcome"] = "appointment_rescheduled"
                    self.workflow.target_date = new_slot["slot_date"]
                    self.workflow.reschedule_target_appointment_id = None
                    self.workflow.intent = None
                    self.workflow.transition_to(WorkflowStage.INTAKE)
                    self.workflow.awaiting_anything_else = True
                    await self._publish_room_tool("reschedule_appointment")
                    yield moved_reply(new_slot, lang, self.clinic_tz) or booking_failed_reply(lang)
                    return
                yield booking_failed_reply(lang)
                return
            self.workflow.reschedule_new_slot = None

        if latest_text and self.workflow.pending_existing_choice and not response_only:
            from app.services.voice.workflow.responses import booking_readback_response
            from app.services.voice.workflow.router import classify_existing_choice
            from app.services.voice.workflow.spoken import (
                ask_new_time_reply,
                confirm_move_reply,
                existing_appointment_reply,
                keep_existing_reply,
                readback_reply,
            )

            choice = self.workflow.pending_existing_choice
            lang = self.language or "en"
            decision = classify_existing_choice(latest_text)
            if decision == "another":
                self.workflow.pending_existing_choice = None
                self.confirmation.propose(choice["payload"])
                self.workflow.transition_to(WorkflowStage.BOOKING_CONFIRMATION)
                self.workflow.pending_booking_readback = False
                yield readback_reply(choice["payload"], lang, self.clinic_tz) or booking_readback_response(
                    choice["payload"], language=lang
                )
                return
            if decision == "change":
                patient_id_raw = choice.get("patient_id")
                if self.call_session_id and self.org_id and patient_id_raw:
                    try:
                        from sqlalchemy import select

                        from app.models.call import Call

                        async with AsyncSessionLocal() as db:
                            call = await db.scalar(
                                select(Call).where(Call.id == self.call_session_id, Call.org_id == self.org_id)
                            )
                            if call is not None:
                                call.patient_id = UUID(str(patient_id_raw))
                                await db.commit()
                    except Exception:
                        logger.warning("Could not mark patient verified on change choice", exc_info=True)
                self.workflow.patient_id = str(patient_id_raw) if patient_id_raw else None
                self.workflow.patient_verified = bool(patient_id_raw)
                self.workflow.reschedule_target_appointment_id = choice.get("appointment_id")
                self.workflow.intent = "reschedule"
                self.workflow.pending_existing_choice = None
                self.confirmation.proposal = None
                self.workflow.pending_booking_readback = False
                self.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
                payload = choice.get("payload") or {}
                agreed = {
                    "slot_date": str(payload.get("slot_date") or ""),
                    "slot_time": str(payload.get("slot_time") or ""),
                }
                move_line = (
                    confirm_move_reply(choice, agreed, lang, self.clinic_tz)
                    if agreed["slot_date"] and agreed["slot_time"]
                    else None
                )
                if move_line:
                    self.workflow.reschedule_new_slot = agreed
                    yield move_line
                    return
                self.workflow.reschedule_new_slot = None
                yield ask_new_time_reply(lang)
                return
            if decision == "keep":
                self.workflow.pending_existing_choice = None
                self.workflow.booking_patient_name = None
                self.confirmation.proposal = None
                self.workflow.pending_booking_readback = False
                self.workflow.transition_to(WorkflowStage.INTAKE)
                self.workflow.awaiting_anything_else = True
                yield keep_existing_reply(choice, lang, self.clinic_tz)
                return
            if not choice.get("reasked"):
                choice["reasked"] = True
                choice["announced"] = True
                yield existing_appointment_reply(choice, lang, self.clinic_tz)
                return
            self.workflow.pending_existing_choice = None

        if (
            latest_text
            and self.language != "en"
            and not response_only
            and self.workflow.stage == WorkflowStage.BOOKING_CONFIRMATION
            and self.confirmation.proposal
            and not getattr(self, "last_turn_unsupported", False)
            and not getattr(self, "last_turn_low_confidence", False)
        ):
            from app.services.voice.workflow.spoken import (
                booking_declined_reply,
                confirmation_intent,
            )

            yn = confirmation_intent(latest_text)
            if yn is True and self.confirmation.permits(self.confirmation.proposal):
                async for chunk in self._commit_booking_with_progress():
                    yield chunk
                return
            if yn is False:
                self.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
                self.confirmation.proposal = None
                self.workflow.booking_patient_name = None
                self.workflow.pending_booking_readback = False
                yield booking_declined_reply(self.language)
                return

        if (
            latest_text
            and self.language == "en"
            and not getattr(self, "last_turn_unsupported", False)
            and not getattr(self, "last_turn_low_confidence", False)
        ):
            faq_key = match_faq(latest_text)
            if faq_key and self.workflow.stage in (WorkflowStage.INTAKE, WorkflowStage.AVAILABILITY):
                holder: dict = {}
                async for chunk in self._run_inline(
                    lambda: self.lookup_clinic_faq(query=faq_key), "lookup_clinic_faq", holder
                ):
                    yield chunk
                yield holder["result"] if holder["ok"] and holder["result"] else FAQ_FALLBACK_ANSWER
                return

            if match_cancellation(latest_text):
                if self.workflow.booking_confirmed and self.workflow.pending_cancellation_appointment_id:
                    self.workflow.transition_to(WorkflowStage.CANCEL_CONFIRMATION)
                    date_phrase = (
                        format_friendly_date(self.workflow.target_date)
                        if self.workflow.target_date
                        else "the appointment we just booked"
                    )
                    time_phrase = f" at {self.workflow.target_time}" if self.workflow.target_time else ""
                    yield f"I can cancel the appointment for {date_phrase}{time_phrase}. Should I cancel it?"
                    return
                self.workflow.transition_to(WorkflowStage.IDENTITY_LOOKUP)
                yield "To cancel your appointment, could you please tell me your first and last name?"
                return

            if (
                self.workflow.stage == WorkflowStage.CANCEL_CONFIRMATION
                and self.workflow.pending_cancellation_appointment_id
            ):
                appt_id = self.workflow.pending_cancellation_appointment_id
                yn = match_yes_no(latest_text)
                if yn is True:
                    holder = {}

                    async def already_cancelled():
                        return await self._appointment_is_cancelled(appt_id)

                    async for chunk in self._run_inline(
                        lambda: self.cancel_appointment(appointment_id=appt_id),
                        "cancel_appointment",
                        holder,
                        attempts=2,
                        timeout=BOOKING_ATTEMPT_TIMEOUT_SECONDS,
                        is_failure=_is_system_failure,
                        already_done=already_cancelled,
                    ):
                        yield chunk
                    status_value = str((_parse_json_dict(holder["result"]) or {}).get("status") or "")
                    self.workflow.pending_cancellation_appointment_id = None
                    if holder["ok"] and (holder["result"] is None or status_value in ("cancelled", "success")):
                        self.outcome_tracker["call_outcome"] = "appointment_cancelled"
                        self.workflow.transition_to(WorkflowStage.CLOSING)
                        yield "Your appointment has been cancelled. Is there anything else I can help you with?"
                        return
                    self.workflow.transition_to(WorkflowStage.INTAKE)
                    if not holder["ok"]:
                        self.outcome_tracker["call_outcome"] = "cancellation_failed"
                        self.outcome_tracker["chief_complaint"] = (
                            f"Cancellation NOT saved (system error). Call back to cancel appointment {appt_id}."
                        )
                    yield "I could not cancel that appointment just now. Please contact reception for help."
                    return
                elif yn is False:
                    self.workflow.transition_to(WorkflowStage.INTAKE)
                    self.workflow.pending_cancellation_appointment_id = None
                    yield "Understood, your appointment remains scheduled. How else may I assist you?"
                    return

            if self.workflow.stage == WorkflowStage.IDENTITY_LOOKUP:
                first_name, last_name, cleaned_name = _spoken_full_name(latest_text)
                holder = {}
                async for chunk in self._run_inline(
                    lambda: self.verify_patient_identity(first_name=first_name, last_name=last_name),
                    "verify_patient_identity",
                    holder,
                    attempts=2,
                    is_failure=_is_identity_failure,
                ):
                    yield chunk
                if not holder["ok"]:
                    self.workflow.transition_to(WorkflowStage.INTAKE)
                    yield phrase("busy", self.language)
                    return
                res_json = _parse_json_dict(holder["result"]) or {}
                if res_json.get("verified"):
                    appts = res_json.get("active_appointments") or []
                    if appts:
                        target = appts[0]
                        self.workflow.pending_cancellation_appointment_id = target.get("appointment_id")
                        self.workflow.transition_to(WorkflowStage.CANCEL_CONFIRMATION)
                        yield f"I found your appointment on {target.get('appointment_date')} at {target.get('appointment_time')} with {target.get('doctor_name')}. Are you sure you want to cancel it?"
                        return
                    else:
                        self.workflow.transition_to(WorkflowStage.INTAKE)
                        yield f"I verified your record for {cleaned_name}, but you have no upcoming appointments to cancel. How else may I help?"
                        return
                else:
                    self.workflow.transition_to(WorkflowStage.INTAKE)
                    yield f"I could not locate an appointment under {cleaned_name}. Would you like to speak with reception?"
                    return

            if self.workflow.stage == WorkflowStage.BOOKING_CONFIRMATION and self.confirmation.proposal:
                corrected_reply = reply_corrects_name(self.confirmation.proposal, latest_text)
                if corrected_reply or _is_name_correction(latest_text):
                    first_name, last_name, corrected_name = _spoken_full_name(corrected_reply or latest_text)
                    if not last_name:
                        yield "Please tell me your first and last name."
                        return
                    proposal = self.confirmation.proposal
                    self.workflow.caller_name = corrected_name
                    self.outcome_tracker["caller_name"] = corrected_name
                    await self.prepare_appointment_booking(
                        first_name=first_name,
                        last_name=last_name,
                        slot_date=proposal["slot_date"],
                        slot_time=proposal["slot_time"],
                        doctor_name=proposal.get("doctor_name", ""),
                        chief_complaint=proposal.get("chief_complaint", ""),
                        booking_mode=proposal.get("booking_mode", "appointment"),
                    )
                    self.workflow.pending_booking_readback = False
                    yield booking_readback_response(self.confirmation.proposal or {}, language=self.language)
                    return
                if self.confirmation.permits(self.confirmation.proposal):
                    async for chunk in self._commit_booking_with_progress():
                        yield chunk
                    return
                if match_yes_no(latest_text) is False:
                    self.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
                    self.confirmation.proposal = None
                    self.workflow.booking_patient_name = None
                    self.workflow.pending_booking_readback = False
                    yield "No problem, I will not book that. Would you like to check a different day or time?"
                    return

        if (
            latest_text
            and not getattr(self, "last_turn_unsupported", False)
            and not getattr(self, "last_turn_low_confidence", False)
        ):
            offers = (self.workflow.last_slot_search or {}).get("offers", [])
            if offers and self.workflow.stage in (
                WorkflowStage.SLOT_SELECTION,
                WorkflowStage.INTAKE,
                WorkflowStage.IDENTITY_VERIFIED,
            ):
                matched_slot = match_offered_slot(latest_text, offers)
                if matched_slot is None and match_yes_no(latest_text) is True:
                    matched_slot = offers[0]
                if matched_slot:
                    self.workflow.pending_slot_search_response = False
                    slot_label = str(matched_slot.get("label") or matched_slot.get("time") or "")
                    last_search = self.workflow.last_slot_search or {}
                    slot_date = str(last_search.get("date") or self.workflow.target_date or "")
                    doc_name = str(last_search.get("doctor") or self.workflow.preferred_doctor or "the doctor")
                    patient_name = self.workflow.booking_patient_name
                    if patient_name and slot_date:
                        from app.services.voice.workflow.spoken import existing_appointment_reply, readback_reply

                        first_name, last_name, _ = _spoken_full_name(str(patient_name))
                        await self.prepare_appointment_booking(
                            first_name=first_name,
                            last_name=last_name,
                            slot_date=slot_date,
                            slot_time=slot_label,
                            doctor_name=doc_name,
                        )
                        self.workflow.pending_booking_readback = False
                        if self.workflow.pending_existing_choice:
                            self.workflow.pending_existing_choice["announced"] = True
                            yield existing_appointment_reply(
                                self.workflow.pending_existing_choice, self.language or "en", self.clinic_tz
                            )
                            return
                        if self.confirmation.proposal:
                            yield readback_reply(
                                self.confirmation.proposal, self.language or "en", self.clinic_tz
                            ) or booking_readback_response(self.confirmation.proposal, language=self.language)
                            return
                    else:
                        self.workflow.selected_slot_time = slot_label
                        self.workflow.transition_to(WorkflowStage.BOOKING_DETAILS)
                        yield clarify_name_response(language=self.language)
                        return

            if self.workflow.stage == WorkflowStage.BOOKING_DETAILS:
                from datetime import date as _date

                from app.services.voice.workflow.names import is_placeholder_name
                from app.services.voice.workflow.spoken import (
                    ask_patient_name_reply,
                    existing_appointment_reply,
                    readback_reply,
                )

                first_name, last_name, cleaned_name = _spoken_full_name(latest_text)
                if match_yes_no(cleaned_name) is not False and len(cleaned_name.split()) >= 1:
                    last_search = self.workflow.last_slot_search or {}
                    slot_time = self.workflow.selected_slot_time
                    raw_date = last_search.get("date") or self.workflow.target_date
                    valid_date = False
                    if raw_date:
                        try:
                            _date.fromisoformat(str(raw_date))
                            valid_date = True
                        except ValueError:
                            valid_date = False
                    if slot_time and valid_date:
                        if not is_placeholder_name(first_name, last_name):
                            self.workflow.booking_patient_name = cleaned_name
                            self.workflow.caller_name = cleaned_name
                            self.outcome_tracker["caller_name"] = cleaned_name
                        doc_name = str(last_search.get("doctor") or self.workflow.preferred_doctor or "the doctor")
                        await self.prepare_appointment_booking(
                            first_name=first_name,
                            last_name=last_name,
                            slot_date=str(raw_date),
                            slot_time=slot_time,
                            doctor_name=doc_name,
                        )
                        self.workflow.pending_booking_readback = False
                        if self.workflow.pending_existing_choice:
                            self.workflow.pending_existing_choice["announced"] = True
                            yield existing_appointment_reply(
                                self.workflow.pending_existing_choice, self.language or "en", self.clinic_tz
                            )
                            return
                        if self.confirmation.proposal:
                            yield readback_reply(
                                self.confirmation.proposal, self.language or "en", self.clinic_tz
                            ) or booking_readback_response(self.confirmation.proposal, language=self.language)
                            return
                        yield ask_patient_name_reply(self.language or "en")
                        return

        from app.services.voice.providers.budget import settle_llm

        effective_tools = [] if response_only else self._tools_for_stage(tools or [])
        bounded_ctx = chat_ctx
        if isinstance(chat_ctx, llm.ChatContext):
            bounded_ctx = chat_ctx.copy().truncate(max_items=settings.VOICE_LLM_MAX_HISTORY_TURNS * 2 + 4)
            from app.services.voice.session.prompts import build_state_summary

            state_summary = build_state_summary(self.workflow, self.confirmation, self.outcome_tracker)
            if state_summary:
                try:
                    bounded_ctx.add_message(role="system", content=state_summary)
                except Exception:
                    try:
                        from livekit.agents.llm.chat_context import ChatMessage

                        bounded_ctx.items.append(ChatMessage(role="system", content=[state_summary]))
                    except Exception:
                        logger.debug("STATE block injection skipped — incompatible ChatContext", exc_info=True)
        content = json.dumps(bounded_ctx.to_dict(), default=str, ensure_ascii=False)
        try:
            from livekit.agents.llm.tool_context import ToolContext

            serialized_tools = (
                json.dumps(
                    ToolContext(effective_tools).parse_function_tools("openai"),
                    separators=(",", ":"),
                )
                if effective_tools
                else ""
            )
        except Exception:
            serialized_tools = "".join(str(getattr(t, "__annotations__", {})) for t in effective_tools)
        tool_chars = len(serialized_tools)
        messages = (
            bounded_ctx.messages()
            if callable(getattr(bounded_ctx, "messages", None))
            else getattr(bounded_ctx, "messages", [])
        )
        if not messages and hasattr(bounded_ctx, "to_dict"):
            dict_rep = bounded_ctx.to_dict()
            messages = dict_rep.get("items", []) or dict_rep.get("messages", [])
        history_count = len(messages) if isinstance(messages, list) else 0
        instruction_chars = len(self.instructions)
        history_chars = len(content)
        tool_names = [
            getattr(getattr(t, "info", None), "name", getattr(t, "__name__", str(t))) for t in effective_tools
        ]
        tool_result_chars = 0
        for m in messages:
            role = getattr(m, "role", "") if not isinstance(m, dict) else m.get("role", "")
            if role in ("tool", "tool_call", "function"):
                tool_result_chars += len(
                    str(getattr(m, "content", "") if not isinstance(m, dict) else m.get("content", ""))
                )
        if getattr(self, "telemetry", None):
            self.telemetry.stage_request_shape(
                workflow_stage=self.workflow.stage.value,
                provider=getattr(self, "provider", settings.PRIMARY_LLM_PROVIDER),
                model=getattr(self, "model", settings.GEMINI_MODEL),
                tool_names=tool_names,
                tool_count=len(tool_names),
                history_item_count=history_count,
                instruction_characters=instruction_chars,
                serialized_history_characters=history_chars,
                serialized_tool_schema_characters=tool_chars,
                tool_result_characters=tool_result_chars,
            )
        from app.services.voice.providers.router import provider_router

        active_route = provider_router.select_route()
        if not active_route.degraded and (active_route.provider, active_route.model) != (
            self.llm_plugin_provider,
            self.llm_plugin_model,
        ):
            self._use_llm_route(active_route)
        reservation = await self._reserve_llm_on_chain(content + serialized_tools)
        if reservation is None:
            self.workflow.service_unavailable = True
            yield phrase("busy", self.language)
            return
        yielded_any = False
        actual_tokens = 0
        completion_chars = 0
        retried = False
        try:
            while True:
                attempt_started = asyncio.get_running_loop().time()
                try:
                    async for chunk in Agent.default.llm_node(self, bounded_ctx, effective_tools, model_settings):
                        usage = getattr(chunk, "usage", None)
                        if usage:
                            actual_tokens = max(actual_tokens, int(getattr(usage, "total_tokens", 0) or 0))
                        delta = getattr(chunk, "content", "") or ""
                        if isinstance(delta, str):
                            completion_chars += len(delta)
                        yielded_any = True
                        yield chunk
                    if not yielded_any:
                        yield phrase("connection", self.language)
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    from app.services.voice.providers.circuit_breaker import circuit_breaker
                    from app.services.voice.providers.diagnostics import classify_provider_error, unwrap_root_cause

                    if isinstance(unwrap_root_cause(exc), asyncio.CancelledError):
                        raise
                    diag = classify_provider_error(exc)
                    circuit_breaker.record_failure(
                        self.llm_route_key, status_code=diag.status_code, retry_after=diag.retry_after
                    )
                    elapsed_ms = round((asyncio.get_running_loop().time() - attempt_started) * 1000)
                    retry_route = None if (retried or yielded_any) else provider_router.next_route(self.llm_route_key)
                    if retry_route is not None:
                        logger.warning(
                            "Voice LLM attempt failed call=%s route=%s elapsed_ms=%s; retrying on %s",
                            self.call_session_id,
                            self.llm_route_key,
                            elapsed_ms,
                            retry_route.circuit_key,
                        )
                        retried = True
                        if reservation:
                            with suppress(Exception):
                                await settle_llm(reservation, 0)
                            reservation = None
                        self._use_llm_route(retry_route)
                        reservation = await self._reserve_llm_on_chain(content + serialized_tools)
                        if reservation is not None:
                            continue
                    logger.warning(
                        "Voice LLM turn failed call=%s provider=%s elapsed_ms=%s retried=%s",
                        self.call_session_id,
                        self.provider,
                        elapsed_ms,
                        retried,
                    )
                    self.workflow.service_unavailable = True
                    yield phrase("connection", self.language)
                    break
        finally:
            if reservation:
                reconciled_tokens = actual_tokens
                if reconciled_tokens <= 0 and yielded_any:
                    from app.services.voice.providers.budget import voice_tokenizer

                    input_est = len(voice_tokenizer().encode(content, disallowed_special=()))
                    comp_est = max(1, math.ceil(completion_chars / 3.75))
                    reconciled_tokens = input_est + comp_est
                try:
                    await settle_llm(reservation, reconciled_tokens if yielded_any else 0)
                except Exception:
                    logger.exception("Could not reconcile voice token usage call=%s", self.call_session_id)

    _OPERATIONAL_TOOLS: frozenset[str] = frozenset(
        {
            "search_doctor_slots",
            "confirm_appointment_booking",
            "lookup_clinic_faq",
            "check_doctor_live_status",
            "verify_patient_identity",
            "transfer_to_reception",
            "deflect_emergency",
            "end_call",
        }
    )
    _IDENTITY_LOOKUP_TOOLS: frozenset[str] = frozenset(
        {
            "verify_patient_identity",
            "transfer_to_reception",
            "deflect_emergency",
            "end_call",
        }
    )
    _POST_IDENTITY_EXTRAS: frozenset[str] = frozenset(
        {
            "reschedule_appointment",
            "cancel_appointment",
        }
    )

    def _tools_for_stage(self, tools):
        if self.workflow.stage == WorkflowStage.IDENTITY_LOOKUP:
            allowed = self._IDENTITY_LOOKUP_TOOLS
        else:
            allowed = self._OPERATIONAL_TOOLS
            if self.workflow.booking_confirmed or self.workflow.patient_verified:
                allowed = allowed | self._POST_IDENTITY_EXTRAS
        return [
            tool
            for tool in tools
            if getattr(getattr(tool, "info", None), "name", getattr(tool, "__name__", "")) in allowed
        ]

    @staticmethod
    def _is_post_tool_turn(chat_ctx) -> bool:
        items = list(getattr(chat_ctx, "items", []) or [])
        return bool(items) and getattr(items[-1], "type", None) == "function_call_output"

    def _deterministic_post_tool_reply(self) -> str | None:
        from app.services.voice.workflow.spoken import (
            booked_reply,
            existing_appointment_reply,
            readback_reply,
            slot_reply,
        )

        lang = self.language or "en"
        pending_choice = self.workflow.pending_existing_choice
        if isinstance(pending_choice, dict) and not pending_choice.get("announced"):
            pending_choice["announced"] = True
            return existing_appointment_reply(pending_choice, lang, self.clinic_tz)
        if self.pending_booking_ack:
            details, self.pending_booking_ack = self.pending_booking_ack, None
            return booked_reply(details, lang, self.clinic_tz)
        if self.workflow.pending_booking_readback:
            self.workflow.pending_booking_readback = False
            return readback_reply(self.confirmation.proposal or {}, lang, self.clinic_tz)
        if self.workflow.pending_slot_search_response:
            self.workflow.pending_slot_search_response = False
            return slot_reply(
                self.workflow.last_slot_search or {},
                lang,
                self.clinic_tz,
                caller_name=self.workflow.booking_patient_name,
            )
        return None

    @staticmethod
    def _latest_user_text(chat_ctx):
        items = list(getattr(chat_ctx, "items", []) or [])
        for item in reversed(items):
            if getattr(item, "role", None) != "user":
                continue
            text = getattr(item, "text_content", "")
            text = text() if callable(text) else text
            if isinstance(text, str) and text.strip():
                return text.strip()
        return ""

    @staticmethod
    def _recent_user_text(chat_ctx):
        parts: list[str] = []
        for item in reversed(list(getattr(chat_ctx, "items", []) or [])):
            role = getattr(item, "role", None)
            if role == "assistant":
                break
            if role != "user":
                continue
            text = getattr(item, "text_content", "")
            text = text() if callable(text) else text
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
        return " ".join(reversed(parts))

    async def tts_node(self, text, model_settings):
        from app.services.voice.providers.budget import reserve_budget, settle_llm

        try:
            reservation = await reserve_budget(
                "voice-tts-characters", TTS_SEGMENT_MAX_CHARS, daily_units=settings.VOICE_TTS_DAILY_CHARACTERS
            )
        except Exception:
            self.workflow.service_unavailable = True
            self.workflow.failure_reason = "tts_budget_exhausted"
            logger.error("TTS budget refused call=%s", self.call_session_id)
            return
        sent_chars = 0
        locked_lang = (self.language or "en").lower()
        requires_indic = locked_lang in {"hi", "mr", "bn", "ta", "te", "kn", "gu"}

        async def bounded_text():
            remaining = TTS_SEGMENT_MAX_CHARS
            async for chunk in text:
                if remaining <= 0:
                    break
                spoken = chunk[:remaining]
                remaining -= len(spoken)
                yield spoken

        async def guarded_text():
            buffered = ""
            yielded_any = False
            SCRIPT_PROBE_CHARS = 24
            async for chunk in bounded_text():
                if yielded_any:
                    yield chunk
                    continue
                buffered += chunk
                if len(buffered) < SCRIPT_PROBE_CHARS:
                    continue
                from app.services.voice.language.controller import has_indic_script

                if requires_indic and not has_indic_script(buffered):
                    from app.services.voice.language.localization import phrase

                    logger.warning(
                        "TTS script guard tripped call=%s locked=%s preview=%r",
                        self.call_session_id,
                        locked_lang,
                        buffered[:40],
                    )
                    try:
                        filler = phrase("reprompt_primary", locked_lang)
                    except Exception:
                        filler = ""
                    if filler:
                        yield filler
                    return
                yielded_any = True
                yield buffered
                buffered = ""
            if not yielded_any and buffered:
                if requires_indic:
                    from app.services.voice.language.controller import has_indic_script

                    if not has_indic_script(buffered):
                        from app.services.voice.language.localization import phrase

                        try:
                            filler = phrase("reprompt_primary", locked_lang)
                        except Exception:
                            filler = ""
                        if filler:
                            yield filler
                        return
                yield buffered

        async def counted_text():
            nonlocal sent_chars
            async for chunk in guarded_text():
                sent_chars += len(chunk)
                yield chunk

        try:
            async for frame in Agent.default.tts_node(self, counted_text(), model_settings):
                yield frame
        except Exception:
            self.workflow.service_unavailable = True
            self.workflow.failure_reason = "tts_failure"
            logger.warning("TTS node partial failure for call=%s", self.call_session_id)
        finally:
            with suppress(Exception):
                await settle_llm(reservation, max(1, sent_chars))

    async def prepare_appointment_booking(
        self,
        first_name: str,
        last_name: str,
        slot_date: str,
        slot_time: str,
        doctor_name: str = "",
        chief_complaint: str = "",
        booking_mode: str = "appointment",
    ) -> str:
        from app.services.voice.workflow.names import is_placeholder_name
        from app.services.voice.workflow.spoken import ask_patient_name_reply, existing_appointment_reply

        clean_first = first_name.strip()
        clean_last = last_name.strip()
        if not clean_first or not clean_last or is_placeholder_name(clean_first, clean_last):
            self.workflow.name_attempts += 1
            if self.workflow.name_attempts >= 3:
                return json.dumps(
                    {
                        "status": "transfer_required",
                        "message": "I need your full name to complete a booking. Let me transfer you to our reception desk.",
                    }
                )
            prompt_msg = ask_patient_name_reply(self.language or "en")
            return json.dumps(
                {
                    "status": "name_required",
                    "message": (
                        f"Ask who the appointment is for and get their first and last name; never invent a name. "
                        f"Say: '{prompt_msg}'"
                    ),
                }
            )
        self.workflow.name_attempts = 0
        latin_err = _validate_latin_args(first_name=clean_first, last_name=clean_last, chief_complaint=chief_complaint)
        if latin_err:
            return latin_err
        payload = {
            "first_name": clean_first,
            "last_name": clean_last,
            "slot_date": slot_date,
            "slot_time": slot_time,
            "doctor_name": doctor_name,
            "chief_complaint": chief_complaint,
            "booking_mode": booking_mode,
        }
        if self.call_session_id and self.org_id:
            from app.models.call import Call

            async with AsyncSessionLocal() as db:
                from sqlalchemy import select

                call = await db.scalar(
                    select(Call).where(Call.id == self.call_session_id, Call.org_id == self.org_id).with_for_update()
                )
                if not call or call.org_id != self.org_id or call.ended_at:
                    return "This call has ended. No booking was made."
        norm_name_key = " ".join(f"{clean_first} {clean_last}".casefold().split())
        if self.caller_phone and self.org_id and norm_name_key not in self.workflow.existing_checked_names:
            self.workflow.existing_checked_names.append(norm_name_key)
            try:
                async with AsyncSessionLocal() as db:
                    lookup = await execute_tool_call(
                        tool_name="find_existing_appointments",
                        arguments={"first_name": clean_first, "last_name": clean_last},
                        db=db,
                        org_id=self.org_id,
                        clean_phone=self.caller_phone,
                        call_session_id=self.call_session_id,
                        call_preverified=True,
                    )
                if isinstance(lookup, dict) and lookup.get("status") == "found":
                    self.workflow.pending_existing_choice = {**lookup, "payload": payload}
                    msg = existing_appointment_reply(
                        self.workflow.pending_existing_choice, self.language or "en", self.clinic_tz
                    )
                    return json.dumps({"status": "existing_appointment", "message": msg})
            except Exception:
                logger.warning("Existing appointment check failed; continuing booking", exc_info=True)
        self.confirmation.propose(payload)
        self.workflow.transition_to(WorkflowStage.BOOKING_CONFIRMATION)
        self.workflow.pending_booking_readback = True
        from app.services.voice.workflow.responses import booking_readback_response

        readback_prompt = booking_readback_response(payload, language=self.language or "en")
        instruction = f"Read these exact details aloud to the caller and ask for confirmation: '{readback_prompt}'. Do not recite raw database keys or say empty."
        if self.language and self.language != "en":
            from app.services.voice.session.prompts import LANGUAGE_NAMES

            lang_name = LANGUAGE_NAMES.get(self.language, self.language)
            instruction = f"In warm, conversational {lang_name}, read back: '{readback_prompt}'. Ask if they would like to confirm. Do not recite raw database keys or say empty."
        return json.dumps(
            {
                "status": "awaiting_confirmation",
                "details": payload,
                "readback_prompt": readback_prompt,
                "instruction": instruction,
            }
        )

    @llm.function_tool(
        description="Search available clinic appointment slots by chief complaint, date, and preferred time. The clinic has a single doctor; do not ask for a doctor name."
    )
    @_with_delayed_voice_filler("search_doctor_slots", read_only=True)
    async def search_doctor_slots(
        self,
        specialty_or_complaint: str,
        target_date: str,
        target_time: str = "",
    ) -> str:
        async with AsyncSessionLocal() as db:
            self.workflow.slot_search_attempts += 1
            if self.workflow.slot_search_attempts > 4:
                return json.dumps(
                    {
                        "available": False,
                        "reason": "MAX_ATTEMPTS",
                        "message": "I could not find a matching time. Let me transfer you to our reception desk.",
                    }
                )
            self.workflow.target_date = target_date
            self.workflow.chief_complaint = specialty_or_complaint or None

            res = await execute_tool_call(
                tool_name="search_doctor_slots",
                arguments={
                    "specialty_or_complaint": specialty_or_complaint,
                    "target_date": target_date,
                    "target_time": target_time,
                },
                db=db,
                org_id=self.org_id,
                clean_phone=self.caller_phone,
                call_session_id=self.call_session_id,
            )
            target_st = (
                WorkflowStage.IDENTITY_VERIFIED if self.workflow.patient_verified else WorkflowStage.SLOT_SELECTION
            )
            self.workflow.transition_to(target_st)
            if isinstance(res, dict):
                if res.get("available"):
                    from app.services.voice.workflow.spoken import select_offers

                    offers, requested_available = select_offers(res.get("slots") or [], target_time)
                    res["voice_offers"] = [{"time": o.get("time") or o.get("start_time")} for o in offers]
                    res["requested_time"] = target_time or None
                    res["requested_time_available"] = requested_available
                    if not target_time:
                        res["speak_instruction"] = (
                            "The caller has not chosen a time. Tell them the free time ranges from free_ranges "
                            "(for example morning 9 AM to 12 PM and evening 6 PM to 8 PM) and ask what time suits them. "
                            "Do not read out individual slots. When they name a time, call search_doctor_slots again "
                            "with that target_time."
                        )
                self.workflow.last_slot_search = res
                self.workflow.pending_slot_search_response = True
                await self._publish_room_tool("check_availability")
                if self.language and self.language != "en":
                    from app.services.voice.session.prompts import LANGUAGE_NAMES

                    lang_name = LANGUAGE_NAMES.get(self.language, self.language)
                    time_rule = (
                        f"Say every clock time and number as spoken words in {lang_name} (for example, six in the evening for 6:00 PM). "
                        "Never use digits or English AM/PM."
                        if self.language in EARLY_ACCESS_SPOKEN_LANGUAGES
                        else "Keep appointment clock times in English exactly as supplied, including AM/PM (for example, '6:00 PM')."
                    )
                    res["language_instruction"] = (
                        f"Present explanations strictly in {lang_name} ({self.language}) using its native script. "
                        + time_rule
                    )
                return json.dumps(res)
            return str(res)

    @llm.function_tool(
        description="Confirm and book the clinic appointment in the database. Call this tool when the patient confirms their booking details. The clinic has a single doctor; do not ask for a doctor name."
    )
    @_with_delayed_voice_filler("confirm_appointment_booking")
    async def confirm_appointment_booking(
        self,
        first_name: str,
        last_name: str,
        slot_date: str,
        slot_time: str,
        chief_complaint: str = "",
        booking_mode: str = "appointment",
        custom_fields: dict | str | None = None,
    ) -> str:
        from app.services.voice.workflow.names import is_placeholder_name
        from app.services.voice.workflow.spoken import ask_patient_name_reply, existing_appointment_reply

        doctor_name = str((self.confirmation.proposal or {}).get("doctor_name") or "")
        clean_first = (first_name or "").strip()
        clean_last = (last_name or "").strip()
        if not clean_first or not clean_last or is_placeholder_name(clean_first, clean_last):
            self.workflow.name_attempts += 1
            if self.workflow.name_attempts >= 3:
                return json.dumps(
                    {
                        "status": "transfer_required",
                        "message": "I need your full name to complete a booking. Let me transfer you to our reception desk.",
                    }
                )
            prompt_msg = ask_patient_name_reply(self.language or "en")
            return json.dumps(
                {
                    "status": "name_required",
                    "message": (
                        f"Ask who the appointment is for and get their first and last name; never invent a name. "
                        f"Say: '{prompt_msg}'"
                    ),
                }
            )
        self.workflow.name_attempts = 0
        latin_err = _validate_latin_args(first_name=clean_first, last_name=clean_last, chief_complaint=chief_complaint)
        if latin_err:
            return latin_err
        payload = {
            "first_name": clean_first,
            "last_name": clean_last,
            "slot_date": slot_date,
            "slot_time": slot_time,
            "doctor_name": doctor_name,
            "chief_complaint": chief_complaint,
            "booking_mode": booking_mode,
        }
        if not self.confirmation.permits(payload):
            norm_name_key = " ".join(f"{clean_first} {clean_last}".casefold().split())
            if self.caller_phone and self.org_id and norm_name_key not in self.workflow.existing_checked_names:
                self.workflow.existing_checked_names.append(norm_name_key)
                try:
                    async with AsyncSessionLocal() as db:
                        lookup = await execute_tool_call(
                            tool_name="find_existing_appointments",
                            arguments={"first_name": clean_first, "last_name": clean_last},
                            db=db,
                            org_id=self.org_id,
                            clean_phone=self.caller_phone,
                            call_session_id=self.call_session_id,
                            call_preverified=True,
                        )
                    if isinstance(lookup, dict) and lookup.get("status") == "found":
                        self.workflow.pending_existing_choice = {**lookup, "payload": payload}
                        msg = existing_appointment_reply(
                            self.workflow.pending_existing_choice, self.language or "en", self.clinic_tz
                        )
                        return json.dumps({"status": "existing_appointment", "message": msg})
                except Exception:
                    logger.warning("Existing appointment check failed; continuing booking", exc_info=True)
            self.confirmation.propose(payload)
            self.workflow.transition_to(WorkflowStage.BOOKING_CONFIRMATION)
            self.workflow.pending_booking_readback = True
            from app.services.voice.workflow.responses import booking_readback_response

            readback_prompt = booking_readback_response(payload, language=self.language or "en")
            return json.dumps(
                {
                    "status": "awaiting_confirmation",
                    "details": payload,
                    "readback_prompt": readback_prompt,
                    "instruction": f"Read back to caller: '{readback_prompt}' and wait for their confirmation.",
                }
            )
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            from app.models.call import Call

            call = await db.scalar(
                select(Call).where(Call.id == self.call_session_id, Call.org_id == self.org_id).with_for_update()
            )
            if not call or call.org_id != self.org_id or call.ended_at:
                return "This call has ended. No booking was made."
            parsed_custom: dict | None = None
            if isinstance(custom_fields, dict):
                parsed_custom = custom_fields
            elif isinstance(custom_fields, str) and custom_fields.strip():
                try:
                    loaded = json.loads(custom_fields)
                    if isinstance(loaded, dict):
                        parsed_custom = loaded
                except Exception:
                    parsed_custom = None
            res = await execute_tool_call(
                tool_name="confirm_appointment_booking",
                arguments={
                    "operation_key": f"voice-booking:{self.call_session_id}:{self.caller_phone}:{slot_date}:{slot_time}",
                    "first_name": first_name,
                    "last_name": last_name,
                    "slot_date": slot_date,
                    "slot_time": slot_time,
                    "booking_mode": booking_mode,
                    "doctor_name": "",
                    "chief_complaint": chief_complaint,
                    **({"custom_fields": parsed_custom} if parsed_custom else {}),
                },
                db=db,
                org_id=self.org_id,
                clean_phone=self.caller_phone,
                call_session_id=self.call_session_id,
                call_preverified=True,
            )

            if isinstance(res, dict) and (res.get("status") in ("success", "confirmed")):
                confirmed_name = res.get("patient_name") or f"{first_name} {last_name}".strip()
                self._mark_booking_confirmed(
                    patient_name=confirmed_name,
                    slot_date=slot_date,
                    slot_time=slot_time,
                    doctor_name=doctor_name,
                    chief_complaint=chief_complaint,
                    booking_mode=res.get("booking_mode") or booking_mode,
                    appointment_id=res.get("appointment_id"),
                )
                await self._publish_room_tool("confirm_appointment_booking")

                spoken_d = res.get("spoken_date") or format_friendly_date(slot_date)
                date_phrase = f"for {spoken_d}"
                if self.language and self.language != "en":
                    from app.services.audio.voice_configuration import EARLY_ACCESS_SPOKEN_LANGUAGES
                    from app.services.voice.session.prompts import LANGUAGE_NAMES

                    lang_name = LANGUAGE_NAMES.get(self.language, self.language)
                    time_rule = (
                        f" Say the time {slot_time} as spoken words in {lang_name}; never use digits or English AM/PM."
                        if self.language in EARLY_ACCESS_SPOKEN_LANGUAGES
                        else ""
                    )
                    return json.dumps(
                        {
                            "status": "confirmed",
                            "patient_name": confirmed_name,
                            "doctor_name": doctor_name or "Doctor",
                            "date": slot_date,
                            "time": slot_time,
                            "spoken_date": spoken_d,
                            "language_instruction": f"Acknowledge the confirmed booking warmly and strictly in {lang_name} ({self.language}) using its native script. Mention {confirmed_name}, {doctor_name or 'the doctor'}, {spoken_d}, and {slot_time}.{time_rule} Ask if anything else is needed in {lang_name}. Do NOT speak English.",
                        }
                    )
                if res.get("booking_mode") == "queue":
                    return (
                        f"You're registered for a visit today for {slot_time}. Please check in at reception on arrival."
                    )
                return (
                    f"You're booked for {date_phrase} at {slot_time} with {doctor_name or 'the doctor'}. "
                    f"Please check in on arrival. Is there anything else I can help with?"
                )
            return json.dumps(res, default=str) if isinstance(res, dict) else str(res)

    def _mark_booking_confirmed(
        self,
        *,
        patient_name: str,
        slot_date: str,
        slot_time: str,
        doctor_name: str,
        chief_complaint: str,
        booking_mode: str,
        appointment_id: str | None,
    ) -> None:
        self.outcome_tracker["call_outcome"] = "appointment_booked"
        self.outcome_tracker["caller_name"] = patient_name
        self.outcome_tracker["chief_complaint"] = (
            f"Booked OPD: {chief_complaint} with {doctor_name or 'Doctor'}".strip()
        )
        self.workflow.booking_confirmed = True
        self.workflow.committed_but_not_acknowledged = True
        self.workflow.transition_to(WorkflowStage.INTAKE)
        self.workflow.caller_name = patient_name
        self.workflow.booking_patient_name = None
        self.workflow.target_date = slot_date
        self.workflow.target_time = slot_time
        self.workflow.pending_cancellation_appointment_id = appointment_id
        self.workflow.intent = "appointment_booked"
        self.pending_booking_ack = {
            "patient_name": patient_name,
            "slot_date": slot_date,
            "slot_time": slot_time,
            "doctor_name": doctor_name,
            "booking_mode": booking_mode,
        }

    async def _call_appointment_id(self) -> str | None:
        if not (self.call_session_id and self.org_id):
            return None
        try:
            from sqlalchemy import select

            from app.models.call import Call

            async with AsyncSessionLocal() as db:
                value = await db.scalar(
                    select(Call.appointment_id).where(Call.id == self.call_session_id, Call.org_id == self.org_id)
                )
            return str(value) if value else None
        except Exception:
            logger.warning("Could not read call appointment for call=%s", self.call_session_id, exc_info=True)
            return None

    async def _appointment_is_cancelled(self, appointment_id: str | None) -> bool:
        if not (appointment_id and self.org_id):
            return False
        try:
            from sqlalchemy import select

            from app.models.appointment import Appointment

            async with AsyncSessionLocal() as db:
                value = await db.scalar(
                    select(Appointment.status).where(
                        Appointment.id == UUID(str(appointment_id)), Appointment.org_id == self.org_id
                    )
                )
            return value == "cancelled"
        except Exception:
            logger.warning("Could not read appointment status call=%s", self.call_session_id, exc_info=True)
            return False

    def _booking_verdict(self, task: asyncio.Task) -> str:
        if task.cancelled():
            logger.error("Voice booking attempt timed out call=%s", self.call_session_id)
            return "system"
        exc = task.exception()
        if exc is not None:
            logger.error("Voice booking attempt crashed call=%s", self.call_session_id, exc_info=exc)
            return "system"
        if self.pending_booking_ack:
            return "ok"
        result = task.result()
        try:
            data = json.loads(result) if isinstance(result, str) else result
        except (TypeError, ValueError):
            data = None
        if isinstance(data, dict):
            status_value = str(data.get("status") or "")
            if status_value == "awaiting_confirmation":
                return "readback"
            if status_value in {"validation_error", "name_required", "transfer_required"}:
                return "rejected"
            if status_value == "error" and re.match(r"^4\d\d\b", str(data.get("message") or "")):
                return "rejected"
            logger.error("Voice booking attempt failed call=%s status=%s", self.call_session_id, status_value)
            return "system"
        if "call has ended" in str(result):
            return "rejected"
        logger.error("Voice booking attempt returned unexpected result call=%s", self.call_session_id)
        return "system"

    async def _handle_recovery_turn(self, text: str, outcome: dict):
        from app.services.voice.workflow.names import names_match
        from app.services.voice.workflow.recovery import (
            apply_recovery_preferences,
            clear_resume_state,
            decline_recovery_offer,
        )
        from app.services.voice.workflow.responses import booking_readback_response
        from app.services.voice.workflow.router import match_yes_no
        from app.services.voice.workflow.spoken import confirmation_intent, readback_reply, resume_ask_name_reply

        ctx = self.recovery_context
        lang = self.language or "en"
        if self.workflow.awaiting_resume_name:
            outcome["consumed"] = True
            self.workflow.awaiting_resume_name = False
            self.recovery_context = None
            await clear_resume_state(self.org_id, self.caller_phone or "")
            _, _, spoken_full = _spoken_full_name(text)
            proposal_name = (
                " ".join(str(ctx.proposal.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
                if ctx and ctx.proposal
                else ""
            )
            saved_name = (ctx.caller_name if ctx else None) or proposal_name
            if ctx and saved_name and names_match(spoken_full, saved_name):
                apply_recovery_preferences(self.workflow, ctx)
                self.workflow.booking_patient_name = saved_name
                if ctx.has_committed_appointment:
                    yield phrase(
                        "already_booked",
                        lang,
                        time=ctx.appointment_time or ctx.target_time or "",
                        doctor=ctx.doctor_name or "the doctor",
                    )
                    return
                if ctx.proposal:
                    self.confirmation.propose(ctx.proposal)
                    self.workflow.transition_to(WorkflowStage.BOOKING_CONFIRMATION)
                    yield readback_reply(ctx.proposal, lang, self.clinic_tz) or booking_readback_response(
                        ctx.proposal, language=lang
                    )
                    return
                if ctx.target_date:
                    yield phrase("resume", lang) + " "
                    yield FlushSentinel()
                    holder: dict = {}
                    async for chunk in self._run_inline(
                        lambda: self.search_doctor_slots(
                            specialty_or_complaint=ctx.chief_complaint or "general consultation",
                            target_date=ctx.target_date,
                            target_time=ctx.target_time or "",
                        ),
                        "search_doctor_slots",
                        holder,
                        attempts=2,
                        is_failure=lambda result: _parse_json_dict(result) is None,
                    ):
                        yield chunk
                    reply = self._deterministic_post_tool_reply() if holder["ok"] else None
                    yield reply or phrase("busy", lang)
                    return
                yield phrase("fresh", lang)
                return
            decline_recovery_offer(self.workflow)
            self.workflow.booking_patient_name = spoken_full or None
            yield phrase("fresh", lang)
            return

        answer = confirmation_intent(text)
        if answer is None:
            answer = match_yes_no(text)
        words = set(re.sub(r"[^a-z ]", " ", text.lower()).split())
        if answer is None and words & {"continue", "resume", "carry"}:
            answer = True
        if answer is None and words & {"fresh", "over", "new"}:
            answer = False
        if answer is True:
            outcome["consumed"] = True
            self.workflow.awaiting_resume_name = True
            yield resume_ask_name_reply(lang)
            return
        self.recovery_context = None
        await clear_resume_state(self.org_id, self.caller_phone or "")
        decline_recovery_offer(self.workflow)
        if answer is False:
            outcome["consumed"] = True
            yield phrase("fresh", lang)
        return

    def _is_closing_turn(self, text: str) -> bool:
        from app.services.voice.workflow.closing import is_closing_reply, is_explicit_goodbye

        if self._booking_job is not None or self.workflow.stage == WorkflowStage.RECOVERY:
            return False
        if self.workflow.awaiting_anything_else and is_closing_reply(text):
            return True
        return is_explicit_goodbye(text)

    def _request_hangup(self) -> None:
        self.workflow.call_completed = True
        self.workflow.hangup_requested = True
        self.workflow.awaiting_anything_else = False
        if self.outcome_tracker.get("call_outcome") in (None, "inquiry"):
            self.outcome_tracker["call_outcome"] = "completed"

    async def _record_backend_outcome(self, ok: bool) -> None:
        if ok:
            self.workflow.consecutive_backend_failures = 0
            return
        self.workflow.consecutive_backend_failures += 1
        if self.workflow.consecutive_backend_failures < MAX_CONSECUTIVE_BACKEND_FAILURES:
            return
        logger.error(
            "Voice backend failed %d times in a row call=%s; ending call",
            self.workflow.consecutive_backend_failures,
            self.call_session_id,
        )
        if await self._transfer_to_staff("backend_unavailable", announce=True):
            return
        self.workflow.service_unavailable = True
        self.workflow.failure_reason = "backend_unavailable"

    def _cancel_hangup(self) -> None:
        self.workflow.call_completed = False
        self.workflow.hangup_requested = False

    def _spawn_inline(self, make_call) -> asyncio.Task:
        from app.services.voice.session.filler import INLINE_PROGRESS

        token = INLINE_PROGRESS.set(True)
        try:
            return asyncio.create_task(make_call())
        finally:
            INLINE_PROGRESS.reset(token)

    async def _progress_until_done(self, task: asyncio.Task, scenario_key: str, deadline: float, *, first: bool):
        from app.services.voice.session.filler import (
            FILLER_FIRST_DELAY_SECONDS,
            FILLER_REPEAT_SECONDS,
            MAX_FILLERS_PER_TOOL,
            _picker_for,
        )

        loop = asyncio.get_running_loop()
        next_cue = FILLER_FIRST_DELAY_SECONDS
        cues = 0
        while not task.done():
            remaining = deadline - loop.time()
            if remaining <= 0:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return
            done, _ = await asyncio.wait({task}, timeout=min(next_cue, remaining))
            if done:
                return
            if cues < MAX_FILLERS_PER_TOOL and next_cue <= remaining:
                cue = _picker_for(self).pick(self.language or "en", scenario_key, first=first and cues == 0)
                yield cue + " "
                yield FlushSentinel()
                cues += 1
            next_cue = FILLER_REPEAT_SECONDS

    async def _run_inline(
        self,
        make_call,
        scenario_key: str,
        holder: dict,
        *,
        attempts: int = 1,
        timeout: float = INLINE_READ_TIMEOUT_SECONDS,
        is_failure=None,
        already_done=None,
    ):
        from app.services.voice.workflow.spoken import retry_reply

        holder["ok"] = False
        holder["result"] = None
        loop = asyncio.get_running_loop()
        for attempt in range(attempts):
            if attempt:
                if already_done is not None and await already_done():
                    holder["ok"] = True
                    await self._record_backend_outcome(True)
                    return
                if getattr(self, "telemetry", None) is not None:
                    self.telemetry.record_quality_event("repeat_request")
                yield retry_reply(self.language or "en") + " "
                yield FlushSentinel()
            task = self._spawn_inline(make_call)
            async for chunk in self._progress_until_done(task, scenario_key, loop.time() + timeout, first=attempt == 0):
                yield chunk
            if task.cancelled():
                logger.error("Voice %s timed out call=%s", scenario_key, self.call_session_id)
                continue
            if task.exception() is not None:
                logger.error("Voice %s crashed call=%s", scenario_key, self.call_session_id, exc_info=task.exception())
                continue
            holder["result"] = task.result()
            if is_failure is not None and is_failure(holder["result"]):
                logger.error("Voice %s failed call=%s", scenario_key, self.call_session_id)
                continue
            holder["ok"] = True
            await self._record_backend_outcome(True)
            return
        await self._record_backend_outcome(False)

    async def _commit_booking_with_progress(self):
        from app.services.voice.workflow.responses import booking_readback_response
        from app.services.voice.workflow.spoken import (
            booked_reply,
            booking_failed_reply,
            booking_handoff_reply,
            readback_reply,
            retry_reply,
        )

        lang = self.language or "en"
        job = self._booking_job
        if job is None:
            proposal = dict(self.confirmation.proposal or {})
            self.workflow.pending_booking_readback = False
            self.pending_booking_ack = None
            job = {
                "proposal": proposal,
                "prior": await self._call_appointment_id(),
                "attempt": 0,
                "task": None,
                "deadline": 0.0,
            }
            self._booking_job = job
        proposal = job["proposal"]
        args = {k: v for k, v in proposal.items() if k != "doctor_name"}
        loop = asyncio.get_running_loop()
        verdict = "system"
        spoken_result = ""
        while job["attempt"] < BOOKING_ATTEMPTS:
            if job["task"] is None:
                if job["attempt"]:
                    committed = await self._call_appointment_id()
                    if committed and committed != job["prior"]:
                        self._mark_booking_confirmed(
                            patient_name=f"{proposal.get('first_name', '')} {proposal.get('last_name', '')}".strip(),
                            slot_date=str(proposal.get("slot_date") or ""),
                            slot_time=str(proposal.get("slot_time") or ""),
                            doctor_name=str(proposal.get("doctor_name") or ""),
                            chief_complaint=str(proposal.get("chief_complaint") or ""),
                            booking_mode=str(proposal.get("booking_mode") or "appointment"),
                            appointment_id=committed,
                        )
                        verdict = "ok"
                        break
                    yield retry_reply(lang) + " "
                    yield FlushSentinel()
                job["task"] = self._spawn_inline(lambda: self.confirm_appointment_booking(**args))
                job["deadline"] = loop.time() + BOOKING_ATTEMPT_TIMEOUT_SECONDS
            task = job["task"]
            async for chunk in self._progress_until_done(
                task, "confirm_appointment_booking", job["deadline"], first=job["attempt"] == 0
            ):
                yield chunk
            job["attempt"] += 1
            job["task"] = None
            verdict = self._booking_verdict(task)
            if verdict == "ok":
                result = task.result()
                if isinstance(result, str) and not result.lstrip().startswith("{"):
                    spoken_result = result
            if verdict != "system":
                break
        self._booking_job = None
        if verdict in {"ok", "system"}:
            await self._record_backend_outcome(verdict == "ok")

        if verdict == "ok":
            details, self.pending_booking_ack = self.pending_booking_ack, None
            details = details or {}
            if lang == "en" and spoken_result:
                yield spoken_result
                return
            yield booked_reply(details, lang, self.clinic_tz) or phrase(
                "already_booked",
                lang,
                time=str(details.get("slot_time") or ""),
                doctor=str(details.get("doctor_name") or "doctor"),
            )
            return
        if verdict == "readback":
            self.workflow.pending_booking_readback = False
            yield readback_reply(self.confirmation.proposal or {}, lang, self.clinic_tz) or booking_readback_response(
                self.confirmation.proposal or {}, language=lang
            )
            return
        self.confirmation.proposal = None
        self.workflow.booking_patient_name = None
        if verdict == "rejected":
            self.workflow.transition_to(WorkflowStage.SLOT_SELECTION)
            yield booking_failed_reply(lang)
            return
        caller = f"{proposal.get('first_name', '')} {proposal.get('last_name', '')}".strip() or "the caller"
        self.workflow.transition_to(WorkflowStage.INTAKE)
        self.outcome_tracker["call_outcome"] = "booking_failed"
        self.outcome_tracker["caller_name"] = caller
        self.outcome_tracker["chief_complaint"] = (
            f"Booking NOT saved (system error). Call back {caller} to confirm "
            f"{proposal.get('slot_date', '')} at {proposal.get('slot_time', '')}."
        )
        yield booking_handoff_reply(lang)

    @llm.function_tool()
    @_with_delayed_voice_filler("verify_patient_identity", read_only=True)
    async def verify_patient_identity(
        self,
        first_name: str,
        last_name: str,
    ) -> str:
        async with AsyncSessionLocal() as db:
            res = await execute_tool_call(
                tool_name="verify_patient_identity",
                arguments={
                    "first_name": first_name,
                    "last_name": last_name,
                },
                db=db,
                org_id=self.org_id,
                clean_phone=self.caller_phone,
                call_session_id=self.call_session_id,
            )
            if isinstance(res, dict) and res.get("verified"):
                self.workflow.patient_verified = True
                self.workflow.caller_name = res.get("patient_name")
                self.workflow.active_appointments = res.get("active_appointments", [])
                self.workflow.transition_to(WorkflowStage.IDENTITY_VERIFIED)
            return json.dumps(res)

    @llm.function_tool()
    @_with_delayed_voice_filler("reschedule_appointment")
    async def reschedule_appointment(
        self,
        new_date: str,
        new_time: str,
        appointment_id: str = "",
    ) -> str:
        async with AsyncSessionLocal() as db:
            res = await execute_tool_call(
                tool_name="reschedule_appointment",
                arguments={
                    "operation_key": f"voice-reschedule:{self.call_session_id}:{appointment_id}:{new_date}:{new_time}",
                    "appointment_id": appointment_id,
                    "new_date": new_date,
                    "new_time": new_time,
                },
                db=db,
                org_id=self.org_id,
                clean_phone=self.caller_phone,
                call_session_id=self.call_session_id,
            )
            if isinstance(res, dict) and res.get("status") == "success":
                self.outcome_tracker["call_outcome"] = "appointment_rescheduled"
                self.workflow.target_date = new_date
                self.workflow.reschedule_new_slot = None
                self.workflow.reschedule_target_appointment_id = None
                await self._publish_room_tool("reschedule_appointment")
            return json.dumps(res)

    @llm.function_tool()
    @_with_delayed_voice_filler("cancel_appointment")
    async def cancel_appointment(
        self,
        appointment_id: str = "",
        cancellation_reason: str = "Patient request via voice",
    ) -> str:
        async with AsyncSessionLocal() as db:
            res = await execute_tool_call(
                tool_name="cancel_appointment",
                arguments={
                    "operation_key": f"voice-cancel:{self.call_session_id}:{appointment_id}",
                    "appointment_id": appointment_id,
                    "cancellation_reason": cancellation_reason,
                },
                db=db,
                org_id=self.org_id,
                clean_phone=self.caller_phone,
                call_session_id=self.call_session_id,
            )
            if isinstance(res, dict) and res.get("status") in ("cancelled", "success"):
                self.outcome_tracker["call_outcome"] = "appointment_cancelled"
                await self._publish_room_tool("cancel_appointment")
            return json.dumps(res)

    @llm.function_tool()
    @_with_delayed_voice_filler("lookup_clinic_faq", read_only=True)
    async def lookup_clinic_faq(
        self,
        query: str,
    ) -> str:
        try:
            async with AsyncSessionLocal() as db:
                res = await execute_tool_call(
                    tool_name="lookup_clinic_faq",
                    arguments={"query": query},
                    db=db,
                    org_id=self.org_id,
                    clean_phone=self.caller_phone,
                    call_session_id=self.call_session_id,
                )
                if isinstance(res, dict) and res.get("answer"):
                    return str(res["answer"])
                return FAQ_FALLBACK_ANSWER
        except Exception:
            logger.warning("FAQ lookup failed call=%s", self.call_session_id, exc_info=True)
            return FAQ_FALLBACK_ANSWER

    @llm.function_tool()
    @_with_delayed_voice_filler("check_doctor_live_status", read_only=True)
    async def check_doctor_live_status(
        self,
        doctor_name_or_specialty: str,
    ) -> str:
        async with AsyncSessionLocal() as db:
            res = await execute_tool_call(
                tool_name="check_doctor_live_status",
                arguments={"doctor_name_or_specialty": doctor_name_or_specialty},
                db=db,
                org_id=self.org_id,
                clean_phone=self.caller_phone,
                call_session_id=self.call_session_id,
            )
            return str(res)

    @llm.function_tool()
    async def end_call(
        self,
        context: RunContext,
        farewell_message: str = "",
    ) -> str:
        await context.wait_for_playout()
        farewell = farewell_message.strip()[:240] or phrase("goodbye", self.language)
        await context.session.say(farewell, allow_interruptions=False).wait_for_playout()
        if self.outcome_tracker.get("call_outcome") != "appointment_booked":
            self.outcome_tracker["call_outcome"] = "completed"
        self.workflow.call_completed = True
        context.session.shutdown(drain=True)
        raise StopResponse()

    @llm.function_tool()
    async def deflect_emergency(
        self,
        emergency_details: str,
    ) -> str:
        self.outcome_tracker["call_outcome"] = "emergency_deflected"
        self.outcome_tracker["chief_complaint"] = emergency_details
        self.workflow.call_completed = True
        from app.services.infra.websocket_manager import ws_manager

        if self.org_id:
            await ws_manager.broadcast_to_org(
                str(self.org_id),
                {
                    "event": "EMERGENCY_SOS_ALERT",
                    "call_id": str(self.call_session_id) if self.call_session_id else None,
                    "org_id": str(self.org_id),
                    "caller_phone": self.caller_phone,
                    "chief_complaint": emergency_details,
                    "emergency_phone": self.emergency_phone,
                    "triage_status": "emergency",
                },
            )
        action = f"call {self.emergency_phone}" if self.emergency_phone else "contact local emergency services"
        return (
            f"Emergency noted. Immediately and firmly instruct the caller: "
            f"'This sounds like an urgent medical situation. Please hang up immediately and {action} or go to the nearest emergency room.' "
            f"Do not offer an appointment or put them on hold. Conclude the call."
        )

    @llm.function_tool()
    async def transfer_to_reception(
        self,
        reason: str = "",
    ) -> str:
        if self.workflow.intent in {"reschedule", "cancel"} and not self.workflow.patient_verified:
            return (
                f"Do not transfer. The caller wants to {self.workflow.intent} an existing appointment and you can do that. "
                "Ask for the patient's first and last name, then call `verify_patient_identity`."
            )
        if await self._transfer_to_staff(reason):
            return (
                "Staff member is connected in the clinic room. State: 'Connecting you with our reception desk right now, please hold for just a moment.' "
                "Then pause and allow staff to speak."
            )
        return (
            "No receptionist is currently connected; unavailable for a live transfer. "
            "Say: 'I can't connect you to reception right now. Please contact the clinic directly to change or cancel your appointment.' "
            "You can still check public opening times or availability. Do not promise a callback, "
            "claim a message was saved, or say the appointment was changed or cancelled."
        )

    async def _transfer_to_staff(self, reason: str = "", announce: bool = False) -> bool:
        staff_present = False
        if self.room and hasattr(self.room, "remote_participants"):
            for p in self.room.remote_participants.values():
                identity = getattr(p, "identity", "") or ""
                metadata = getattr(p, "metadata", "") or ""
                if identity.startswith("staff_") or '"role":"staff"' in metadata or '"role": "staff"' in metadata:
                    staff_present = True
                    break
        if staff_present:
            self.outcome_tracker["call_outcome"] = "transferred_to_staff"
            self.workflow.agent_paused = True
            if self.room and hasattr(self.room, "local_participant") and self.room.local_participant:
                payload = json.dumps(
                    {
                        "type": "staff_transfer_requested",
                        "call_id": str(self.call_session_id) if self.call_session_id else None,
                        "reason": reason,
                    }
                ).encode("utf-8")
                with suppress(Exception):
                    await self.room.local_participant.publish_data(payload, reliable=True)
            return True
        requester = getattr(self, "reception_requester", None)
        if requester is not None:
            try:
                if await requester(reason or "caller_requested", announce):
                    return True
            except Exception:
                logger.warning("Reception request failed call=%s", self.call_session_id, exc_info=True)
        self.outcome_tracker["call_outcome"] = "staff_transfer_unavailable"
        return False
