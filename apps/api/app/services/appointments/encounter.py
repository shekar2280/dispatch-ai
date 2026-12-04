import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import in_clinic_timezone, require_clinic_timezone
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.schemas.appointment import ClinicArriveRequest
from app.services.appointments.events import record_appointment_event
from app.services.appointments.schedule import lock_and_verify_slot


async def _invalidate_and_broadcast(
    org_id: UUID,
    org_tz: str,
    affected_dates: set[str],
    doctor_id: UUID | None,
    event_payload: dict,
) -> None:
    from app.services.infra.redis_cache import distributed_redis
    from app.services.infra.websocket_manager import ws_manager

    doc_str = str(doctor_id) if doctor_id else None
    redis_tasks = [distributed_redis.invalidate_slots_for_day(str(org_id), d, doc_str) for d in affected_dates]
    try:
        await asyncio.gather(*redis_tasks, return_exceptions=True)
    except Exception:
        pass
    try:
        await ws_manager.broadcast_to_org(str(org_id), event_payload)
    except Exception:
        pass


async def get_clinic_appointment(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
) -> Appointment:
    appt = await db.get(Appointment, appointment_id)
    if not appt or appt.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found in this clinic.",
        )
    return appt


async def mark_arrived(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    actor_user_id: UUID | None = None,
    actor_call_id: UUID | None = None,
    req: ClinicArriveRequest | None = None,
) -> Appointment:
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    if appt.status == "arrived":
        return appt
    if appt.status in {"completed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot mark {appt.status} appointment as arrived.",
        )
    if appt.scheduled_at is not None:
        org = await db.get(Organization, org_id)
        tz = ZoneInfo(require_clinic_timezone(org))
        booked_day = appt.scheduled_at.astimezone(tz).date()
        if booked_day > datetime.now(tz).date():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"This appointment is for {booked_day.isoformat()}. Reschedule it to today before checking in.",
            )

    if req is not None:
        if req.doctor_id is not None:
            appt.doctor_id = req.doctor_id
        if req.chief_complaint is not None:
            appt.chief_complaint = req.chief_complaint.strip() or None
        if req.custom_fields is not None:
            existing = dict(appt.custom_fields or {})
            existing.update(req.custom_fields)
            appt.custom_fields = existing
        if appt.patient_id:
            patient = await db.get(Patient, appt.patient_id)
            if patient is not None:
                if req.patient_name is not None and req.patient_name.strip():
                    patient.full_name = req.patient_name.strip()
                if req.patient_phone is not None:
                    patient.phone = req.patient_phone
                if req.dob is not None:
                    patient.dob = req.dob
                if req.gender is not None:
                    patient.gender = req.gender.strip() or None

    now = datetime.now(UTC)
    appt.status = "arrived"
    appt.arrived_at = now
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appt.id,
        event_type="arrived",
        actor_user_id=actor_user_id,
        actor_call_id=actor_call_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


async def mark_completed(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    actor_user_id: UUID | None = None,
    actor_call_id: UUID | None = None,
) -> Appointment:
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    if appt.status == "completed":
        return appt
    if appt.status in {"cancelled", "no_show"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot complete a {appt.status} appointment.",
        )

    org = await db.get(Organization, org_id)
    now_utc = datetime.now(UTC)
    tz = ZoneInfo(require_clinic_timezone(org))

    appt.status = "completed"
    appt.called_in_at = None
    if not appt.billed_at:
        appt.billed_at = now_utc
        appt.billed_on = now_utc.astimezone(tz).date()
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appt.id,
        event_type="completed",
        actor_user_id=actor_user_id,
        actor_call_id=actor_call_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


async def cancel(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    reason: str = "",
    actor_user_id: UUID | None = None,
    actor_call_id: UUID | None = None,
) -> Appointment:
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    if appt.status == "cancelled":
        return appt
    if appt.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot cancel a completed appointment.",
        )
    appt.status = "cancelled"
    appt.called_in_at = None
    clean_reason = (reason or "").strip() or None
    if clean_reason:
        appt.cancellation_reason = clean_reason
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appt.id,
        event_type="cancelled",
        actor_user_id=actor_user_id,
        actor_call_id=actor_call_id,
        reason=clean_reason,
    )
    await db.commit()
    await db.refresh(appt)

    if appt.scheduled_at:
        org = await db.get(Organization, org_id)
        tz_str = require_clinic_timezone(org)
        local_date_str = appt.scheduled_at.astimezone(ZoneInfo(tz_str)).date().isoformat()
        asyncio.create_task(
            _invalidate_and_broadcast(
                org_id=org_id,
                org_tz=tz_str,
                affected_dates={local_date_str},
                doctor_id=appt.doctor_id,
                event_payload={"event": "APPOINTMENT_CANCELLED", "appointment_id": str(appt.id)},
            )
        )

    return appt


async def mark_no_show(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    actor_user_id: UUID | None = None,
    actor_call_id: UUID | None = None,
) -> Appointment:
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    if appt.status == "no_show":
        return appt
    if appt.status in {"completed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot mark {appt.status} appointment as no-show.",
        )
    appt.status = "no_show"
    appt.called_in_at = None
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appt.id,
        event_type="no_show",
        actor_user_id=actor_user_id,
        actor_call_id=actor_call_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


async def reschedule(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    scheduled_at_or_req: Any,
    actor_user_id: UUID | None = None,
    actor_call_id: UUID | None = None,
) -> Appointment:
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    if appt.status in {"completed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot reschedule a {appt.status} appointment.",
        )

    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found.")

    if isinstance(scheduled_at_or_req, datetime):
        new_dt = scheduled_at_or_req
        new_doc_id = None
    else:
        new_dt = scheduled_at_or_req.scheduled_at
        new_doc_id = getattr(scheduled_at_or_req, "doctor_id", None)

    new_dt = in_clinic_timezone(org, new_dt)
    target_doctor_id = new_doc_id if new_doc_id is not None else appt.doctor_id
    is_avail, slot_reason = await lock_and_verify_slot(
        db, org, new_dt, doctor_id=target_doctor_id, exclude_appointment_id=appt.id
    )
    if not is_avail:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=slot_reason)

    prev_dt = appt.scheduled_at
    prev_doctor_id = appt.doctor_id
    appt.scheduled_at = new_dt
    if new_doc_id is not None:
        appt.doctor_id = new_doc_id
    appt.status = "booked"
    appt.called_in_at = None
    appt.arrived_at = None
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appt.id,
        event_type="rescheduled",
        actor_user_id=actor_user_id,
        actor_call_id=actor_call_id,
        metadata={
            "previous_scheduled_at": prev_dt.isoformat() if prev_dt else None,
            "new_scheduled_at": new_dt.isoformat(),
        },
    )
    await db.commit()
    await db.refresh(appt)

    tz_str = require_clinic_timezone(org)
    tz = ZoneInfo(tz_str)
    affected = set()
    if prev_dt:
        affected.add(prev_dt.astimezone(tz).date().isoformat())
    affected.add(new_dt.astimezone(tz).date().isoformat())
    asyncio.create_task(
        _invalidate_and_broadcast(
            org_id=org_id,
            org_tz=tz_str,
            affected_dates=affected,
            doctor_id=target_doctor_id,
            event_payload={
                "event": "APPOINTMENT_RESCHEDULED",
                "appointment_id": str(appt.id),
                "scheduled_at": new_dt.isoformat(),
            },
        )
    )
    if prev_dt and prev_doctor_id and prev_doctor_id != target_doctor_id:
        from app.services.infra.redis_cache import distributed_redis

        await distributed_redis.invalidate_slots_for_day(
            str(org_id), prev_dt.astimezone(tz).date().isoformat(), str(prev_doctor_id)
        )

    return appt


cancel_clinic_appointment = cancel
reschedule_clinic_appointment = reschedule


async def requeue(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    actor_user_id: UUID | None = None,
) -> Appointment:
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    if appt.status != "arrived":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only checked-in patients can be moved to the end of the queue.",
        )
    previous = appt.arrived_at
    appt.arrived_at = datetime.now(UTC)
    appt.called_in_at = None
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appt.id,
        event_type="requeued",
        actor_user_id=actor_user_id,
        metadata={"previous_arrived_at": previous.isoformat() if previous else None},
    )
    await db.commit()
    await db.refresh(appt)
    return appt


async def get_called_in(db: AsyncSession, org_id: UUID, doctor_id: UUID | None = None) -> Appointment | None:
    from sqlalchemy import select

    query = select(Appointment).where(
        Appointment.org_id == org_id,
        Appointment.status == "arrived",
        Appointment.called_in_at.is_not(None),
    )
    if doctor_id is not None:
        query = query.where(Appointment.doctor_id == doctor_id)
    return await db.scalar(query.order_by(Appointment.called_in_at.desc()).limit(1))


async def set_called_in(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID | None,
    actor_user_id: UUID | None = None,
) -> Appointment | None:
    target = None
    if appointment_id is not None:
        target = await get_clinic_appointment(db, org_id, appointment_id)
        if target.status != "arrived":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only checked-in patients can be called in.",
            )
    clear = update(Appointment).where(
        Appointment.org_id == org_id,
        Appointment.called_in_at.is_not(None),
    )
    if target is not None:
        clear = clear.where(Appointment.id != target.id)
        if target.doctor_id is not None:
            clear = clear.where((Appointment.doctor_id == target.doctor_id) | Appointment.doctor_id.is_(None))
    await db.execute(clear.values(called_in_at=None).execution_options(synchronize_session="fetch"))
    if target is not None and target.called_in_at is None:
        target.called_in_at = datetime.now(UTC)
        await record_appointment_event(
            db,
            org_id=org_id,
            appointment_id=target.id,
            event_type="called_in",
            actor_user_id=actor_user_id,
        )
    await db.commit()
    if target is not None:
        await db.refresh(target)
    try:
        from app.services.infra.websocket_manager import ws_manager

        await ws_manager.broadcast_to_org(
            str(org_id),
            {"event": "APPOINTMENT_CALLED_IN", "appointment_id": str(target.id) if target else None},
        )
    except Exception:
        pass
    return target
