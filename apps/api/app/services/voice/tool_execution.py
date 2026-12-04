import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.services.voice.handlers.clinic_tool_handler import dispatch_clinic_tool
from app.services.voice.handlers.emergency_tools import (
    handle_trigger_emergency_protocol,
    handle_update_live_emergency_intake,
)

logger = logging.getLogger(__name__)

SUPPORTED_TOOLS = {
    "verify_patient_identity",
    "search_doctor_slots",
    "confirm_appointment_booking",
    "reschedule_appointment",
    "cancel_appointment",
    "lookup_clinic_faq",
    "check_doctor_live_status",
    "transfer_to_human_operator",
    "trigger_emergency_protocol",
    "update_live_emergency_intake",
    "find_existing_appointments",
}

TOOL_REGISTRY = SUPPORTED_TOOLS


async def dispatch_tool_execution(
    tool_name: str,
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    clean_phone: str | None = None,
    call_session_id: UUID | None = None,
    call_preverified: bool = False,
) -> dict[str, Any]:
    logger.info(f"[TOOL ROUTER] '{tool_name}' | args={list(arguments.keys())}")

    if tool_name not in SUPPORTED_TOOLS:
        logger.warning(f"[TOOL ROUTER] Unknown tool '{tool_name}'. Returning error.")
        return {"error": f"Unknown tool: {tool_name}"}

    from app.models.call import Call
    from app.models.organization import Organization

    if call_session_id and not call_preverified:
        call = await db.scalar(
            select(Call).where(
                Call.id == call_session_id,
                Call.org_id == org_id,
                Call.ended_at.is_(None),
            )
        )
        if not call:
            return {"status": "unavailable", "message": "This call is no longer active."}
        if tool_name in {"trigger_emergency_protocol", "update_live_emergency_intake"}:
            return {
                "status": "reception_required",
                "message": "Please contact reception for existing appointment details or changes.",
            }

    org_res = await db.execute(select(Organization).where(Organization.id == org_id))
    org_obj = org_res.scalar_one_or_none()
    if not org_obj:
        return {"status": "unavailable", "message": "Clinic configuration is unavailable."}
    valid_org_id = org_obj.id

    if tool_name in ("trigger_emergency_protocol", "update_live_emergency_intake"):
        if tool_name == "trigger_emergency_protocol":
            return await handle_trigger_emergency_protocol(arguments, db, valid_org_id, clean_phone)
        return await handle_update_live_emergency_intake(arguments, db, valid_org_id, clean_phone)

    return await dispatch_clinic_tool(
        tool_name=tool_name,
        arguments=arguments,
        db=db,
        org_id=valid_org_id,
        clean_phone=clean_phone,
        call_session_id=call_session_id,
    )


async def execute_tool_call(
    tool_name: str,
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    clean_phone: str | None = None,
    call_session_id: UUID | None = None,
    call_preverified: bool = False,
) -> dict[str, Any]:
    return await dispatch_tool_execution(
        tool_name=tool_name,
        arguments=arguments,
        db=db,
        org_id=org_id,
        clean_phone=clean_phone,
        call_session_id=call_session_id,
        call_preverified=call_preverified,
    )
