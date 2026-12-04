from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment_event import AppointmentEvent


async def record_appointment_event(
    db: AsyncSession,
    *,
    org_id: UUID,
    appointment_id: UUID,
    event_type: str,
    actor_user_id: UUID | None = None,
    actor_call_id: UUID | None = None,
    reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AppointmentEvent:
    """Append a who-did-what row for an appointment.

    Exactly one of actor_user_id / actor_call_id should be supplied:
    human actions set actor_user_id; voice-agent actions set actor_call_id.
    No commit here — the caller commits as part of the transaction that
    mutated the appointment.
    """
    event = AppointmentEvent(
        org_id=org_id,
        appointment_id=appointment_id,
        event_type=event_type,
        actor_user_id=actor_user_id,
        actor_call_id=actor_call_id,
        reason=(reason.strip() if reason else None),
        metadata_json=metadata or {},
    )
    db.add(event)
    return event
