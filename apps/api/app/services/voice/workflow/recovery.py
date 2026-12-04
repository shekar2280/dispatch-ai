import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.config import settings
from app.services.voice.workflow.state import VoiceWorkflowState, WorkflowStage

logger = logging.getLogger(__name__)

RESUME_TTL_SECONDS = 1800
PLACEHOLDER_PHONES = frozenset({"", "+1000000000"})
COMPLETED_END_REASONS = frozenset({"completed"})


@dataclass
class RecoveryContext:
    original_call_id: str
    saved_at: float
    language: str = "en"
    stage: str = "intake"
    intent: str | None = None
    caller_name: str | None = None
    target_date: str | None = None
    target_time: str | None = None
    chief_complaint: str | None = None
    proposal: dict[str, Any] | None = None
    has_committed_appointment: bool = False
    appointment_id: str | None = None
    appointment_time: str | None = None
    doctor_name: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _resume_key(org_id: UUID | str, caller_phone: str) -> str:
    digest = hashlib.sha256(f"{org_id}:{caller_phone.strip()}".encode()).hexdigest()[:32]
    return f"voice:resume:{digest}"


def resumable_phone(caller_phone: str | None) -> bool:
    return bool(caller_phone) and caller_phone.strip() not in PLACEHOLDER_PHONES


def build_snapshot(agent) -> dict[str, Any] | None:
    workflow: VoiceWorkflowState = agent.workflow
    proposal = getattr(agent.confirmation, "proposal", None)
    booked = bool(workflow.booking_confirmed)
    if workflow.call_completed or not (booked or proposal or workflow.target_date):
        return None
    return {
        "original_call_id": str(agent.call_session_id or ""),
        "saved_at": time.time(),
        "language": agent.language or "en",
        "stage": workflow.stage.value,
        "intent": workflow.intent,
        "caller_name": workflow.booking_patient_name or workflow.caller_name,
        "target_date": workflow.target_date,
        "target_time": workflow.target_time,
        "chief_complaint": workflow.chief_complaint,
        "proposal": dict(proposal) if proposal and not booked else None,
        "has_committed_appointment": booked,
        "appointment_id": workflow.pending_cancellation_appointment_id if booked else None,
        "appointment_time": workflow.target_time if booked else None,
        "doctor_name": (proposal or {}).get("doctor_name") or workflow.preferred_doctor,
    }


async def _client():
    if not settings.VOICE_RECOVERY_ENABLED:
        return None
    from app.services.infra.redis_cache import distributed_redis

    return await distributed_redis.get_client()


async def save_resume_state(org_id: UUID | str, caller_phone: str, snapshot: dict[str, Any]) -> bool:
    if not resumable_phone(caller_phone):
        return False
    try:
        client = await _client()
        if client is None:
            return False
        await client.set(_resume_key(org_id, caller_phone), json.dumps(snapshot, default=str), ex=RESUME_TTL_SECONDS)
        return True
    except Exception:
        logger.warning("Could not save voice resume state", exc_info=True)
        return False


async def clear_resume_state(org_id: UUID | str, caller_phone: str) -> None:
    if not resumable_phone(caller_phone):
        return
    try:
        client = await _client()
        if client is not None:
            await client.delete(_resume_key(org_id, caller_phone))
    except Exception:
        logger.warning("Could not clear voice resume state", exc_info=True)


async def load_recovery_context(org_id: UUID | str, caller_phone: str) -> RecoveryContext | None:
    if not resumable_phone(caller_phone):
        return None
    try:
        client = await _client()
        if client is None:
            return None
        raw = await client.get(_resume_key(org_id, caller_phone))
    except Exception:
        logger.warning("Could not load voice resume state", exc_info=True)
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or time.time() - float(data.get("saved_at") or 0) > RESUME_TTL_SECONDS:
        return None
    known = set(RecoveryContext.__dataclass_fields__) - {"extra"}
    return RecoveryContext(**{k: v for k, v in data.items() if k in known})


async def persist_call_end(agent, org_id: UUID | str, caller_phone: str, end_reason: str) -> None:
    if end_reason in COMPLETED_END_REASONS or agent.workflow.call_completed:
        await clear_resume_state(org_id, caller_phone)
        return
    snapshot = build_snapshot(agent)
    if snapshot is None:
        await clear_resume_state(org_id, caller_phone)
        return
    await save_resume_state(org_id, caller_phone, snapshot)


def build_recovery_greeting(clinic_name: str, ctx: RecoveryContext, language: str = "en") -> str:
    from app.services.voice.language.localization import phrase

    return phrase("recovery", language, clinic=clinic_name)


def apply_recovery_preferences(workflow: VoiceWorkflowState, ctx: RecoveryContext) -> None:
    workflow.recovery_accepted = True
    workflow.intent = ctx.intent or workflow.intent
    workflow.caller_name = ctx.caller_name or workflow.caller_name
    workflow.target_date = ctx.target_date or workflow.target_date
    workflow.target_time = ctx.target_time or workflow.target_time
    workflow.chief_complaint = ctx.chief_complaint or workflow.chief_complaint
    if ctx.has_committed_appointment:
        workflow.booking_confirmed = True
        workflow.pending_cancellation_appointment_id = ctx.appointment_id
    workflow.transition_to(WorkflowStage.INTAKE)


def decline_recovery_offer(workflow: VoiceWorkflowState) -> None:
    workflow.recovery_accepted = False
    workflow.transition_to(WorkflowStage.INTAKE)
