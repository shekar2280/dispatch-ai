import json
import logging
import time
from typing import Any

from app.services.infra.redis_cache import distributed_redis
from app.services.infra.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

TRANSFER_WAIT_SECONDS = 45
HOLD_REPEAT_SECONDS = 12
TRANSFER_KEY_TTL_SECONDS = TRANSFER_WAIT_SECONDS + 60

_INTENT_TEXT = {
    "book": "book an appointment",
    "booking": "book an appointment",
    "appointment_booked": "book an appointment",
    "reschedule": "reschedule an appointment",
    "cancel": "cancel an appointment",
    "emergency": "get help with an urgent symptom",
}

_REASON_TEXT = {
    "caller_requested": "Caller asked to speak to a person.",
    "unsupported_language": "Caller is speaking a language the AI does not support.",
    "unintelligible_first_turn": "The AI could not understand the caller.",
    "language_limit": "The AI could not understand the caller.",
    "disambig_give_up": "The AI could not understand the caller.",
    "backend_unavailable": "The booking system kept failing, so the AI could not finish the request.",
    "provider_unavailable": "The AI voice service failed during the call.",
    "provider_limit": "The AI voice service is over its limit.",
    "stt_failure": "The AI could not hear the caller (speech service failed).",
}


def _transfer_key(org_id: str, call_id: str) -> str:
    return f"voice:transfer:{org_id}:{call_id}"


def _patient_name(workflow, proposal: dict | None) -> str | None:
    if proposal and (proposal.get("first_name") or proposal.get("last_name")):
        return f"{proposal.get('first_name', '')} {proposal.get('last_name', '')}".strip()
    return workflow.booking_patient_name or workflow.caller_name


def _progress_line(agent) -> str:
    workflow = agent.workflow
    proposal = getattr(getattr(agent, "confirmation", None), "proposal", None)
    if workflow.booking_confirmed:
        when = " ".join(p for p in (workflow.target_date, workflow.target_time) if p)
        return f"Appointment already booked{(' for ' + when) if when else ''}."
    if proposal:
        return (
            f"Was confirming a booking for {_patient_name(workflow, proposal) or 'the patient'} on "
            f"{proposal.get('slot_date', '?')} at {proposal.get('slot_time', '?')} - NOT booked yet."
        )
    search = workflow.last_slot_search or {}
    if search:
        day = search.get("target_date") or workflow.target_date or "the requested day"
        if not search.get("available"):
            return f"Checked {day}: no free slots ({search.get('reason') or 'unavailable'})."
        ranges = search.get("free_ranges") or []
        free = ", ".join(f"{r.get('start')}-{r.get('end')}" for r in ranges) or "some slots"
        asked = search.get("requested_time")
        asked_text = ""
        if asked:
            asked_text = f"; asked for {asked} ({'free' if search.get('requested_time_available') else 'not free'})"
        return f"Checked {day}: free {free}{asked_text}. Nothing booked yet."
    if workflow.patient_verified:
        appts = workflow.active_appointments or []
        if appts:
            first = appts[0]
            return (
                f"Patient verified; upcoming appointment {first.get('appointment_date', '')} "
                f"{first.get('appointment_time', '')}. No change made yet."
            )
        return "Patient verified; no upcoming appointments. No change made yet."
    return "No booking steps completed yet."


def build_transfer_summary(agent, reason: str) -> list[str]:
    from app.services.voice.language.controller import language_display_name

    workflow = agent.workflow
    proposal = getattr(getattr(agent, "confirmation", None), "proposal", None)
    name = _patient_name(workflow, proposal)
    language = language_display_name(getattr(agent, "language", None) or "en")
    want = _INTENT_TEXT.get(str(workflow.intent or ""), "a general enquiry")
    complaint = f" ({workflow.chief_complaint})" if workflow.chief_complaint else ""
    who = name or "Caller (name not given)"
    first = f"{who} wants {want}{complaint}; speaking {language}."
    if want == "a general enquiry":
        first = f"{who} has {want}{complaint}; speaking {language}."
    third = _REASON_TEXT.get(reason, f"AI handed over ({reason}).")
    return [first, _progress_line(agent), third]


async def publish_transfer_request(org_id: str, call_id: str, payload: dict[str, Any]) -> bool:
    record = {**payload, "call_id": call_id, "requested_at": time.time(), "expires_in": TRANSFER_WAIT_SECONDS}
    try:
        client = await distributed_redis.get_client()
        if client is None:
            return False
        await client.set(_transfer_key(org_id, call_id), json.dumps(record), ex=TRANSFER_KEY_TTL_SECONDS)
        await ws_manager.broadcast_to_org(org_id, {"event": "CALL_TRANSFER_REQUESTED", **record})
        return True
    except Exception:
        logger.warning("Could not publish transfer request call=%s", call_id, exc_info=True)
        return False


async def clear_transfer_request(org_id: str, call_id: str, event: str, **extra) -> None:
    try:
        client = await distributed_redis.get_client()
        if client is not None:
            await client.delete(_transfer_key(org_id, call_id))
        await ws_manager.broadcast_to_org(org_id, {"event": event, "call_id": call_id, **extra})
    except Exception:
        logger.warning("Could not clear transfer request call=%s", call_id, exc_info=True)


async def get_transfer_request(org_id: str, call_id: str) -> dict[str, Any] | None:
    client = await distributed_redis.get_client()
    if client is None:
        return None
    raw = await client.get(_transfer_key(org_id, call_id))
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


async def list_transfer_requests(org_id: str) -> list[dict[str, Any]]:
    client = await distributed_redis.get_client()
    if client is None:
        return []
    items: list[dict[str, Any]] = []
    cursor = 0
    while True:
        cursor, keys = await client.scan(cursor, match=_transfer_key(org_id, "*"), count=100)
        for key in keys:
            raw = await client.get(key)
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if isinstance(data, dict):
                items.append(data)
        if cursor == 0:
            break
    return sorted(items, key=lambda item: item.get("requested_at") or 0)
