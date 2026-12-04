from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import in_clinic_timezone, require_clinic_timezone
from app.models.appointment import Appointment
from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.schemas.appointment import ClinicScheduledBookingRequest, ClinicWalkinBookingRequest
from app.services.appointments.events import record_appointment_event
from app.services.appointments.schedule import lock_and_verify_slot, walk_in_block_reason


def capacity_window(dt: datetime, duration_minutes: int = 30) -> tuple[datetime, datetime]:
    duration = max(1, duration_minutes)
    total_minutes = dt.hour * 60 + dt.minute
    bucket_start_minute = (total_minutes // duration) * duration
    start = dt.replace(hour=bucket_start_minute // 60, minute=bucket_start_minute % 60, second=0, microsecond=0)
    end = start + timedelta(minutes=duration)
    return start, end


async def find_or_create_patient(
    db: AsyncSession,
    org_id: UUID,
    phone: str,
    full_name: str,
    dob: date | None = None,
    gender: str | None = None,
    notes: str | None = None,
    country_code: str | None = None,
) -> Patient:
    from app.services.patients.patient import patient_phone_forms, storage_phone

    norm_phone = storage_phone(phone, country_code)
    query = select(Patient).where(Patient.org_id == org_id, Patient.phone.in_(patient_phone_forms(phone, country_code)))
    res = await db.execute(query)
    candidates = list(res.scalars().all())

    matched = None
    clean_name = " ".join(full_name.split()).casefold() if full_name else ""
    if clean_name:
        matches = [c for c in candidates if " ".join((c.full_name or "").split()).casefold() == clean_name]
        if dob:
            dob_matches = [c for c in matches if c.dob == dob]
            if dob_matches:
                matches = dob_matches
        if len(matches) > 1:
            raise HTTPException(
                status_code=409, detail="Multiple patient profiles match. Please select a patient record."
            )
        if len(matches) == 1:
            matched = matches[0]
    elif candidates:
        matched = candidates[0]

    if matched:
        if full_name and not matched.full_name:
            matched.full_name = " ".join(full_name.split())
        if dob and not matched.dob:
            matched.dob = dob
        if gender and not matched.gender:
            matched.gender = gender.strip()
        if notes and not matched.notes:
            matched.notes = notes.strip()
        return matched

    patient = Patient(
        org_id=org_id,
        phone=norm_phone,
        full_name=" ".join(full_name.split()) if full_name else "",
        dob=dob,
        gender=gender.strip() if gender else None,
        notes=notes.strip() if notes else None,
    )
    db.add(patient)
    await db.flush()
    return patient


async def _resolve_patient(
    db: AsyncSession,
    org_id: UUID,
    req_or_phone: Any = "",
    phone_or_name: str = "",
    **kwargs,
) -> Patient:
    if hasattr(req_or_phone, "patient_id") and req_or_phone.patient_id:
        patient = await db.get(Patient, req_or_phone.patient_id)
        if not patient or patient.org_id != org_id:
            raise HTTPException(status_code=404, detail="Patient not found in this clinic")
        return patient
    if hasattr(req_or_phone, "patient_name"):
        name = getattr(req_or_phone, "patient_name", "")
        dob = getattr(req_or_phone, "dob", None)
        phone = phone_or_name
        return await find_or_create_patient(db=db, org_id=org_id, phone=phone, full_name=name, dob=dob)
    phone = str(req_or_phone) if req_or_phone else phone_or_name
    name = phone_or_name if phone != phone_or_name else kwargs.get("full_name", "")
    return await find_or_create_patient(db=db, org_id=org_id, phone=phone, full_name=name, **kwargs)


async def book_clinic_scheduled_appointment(
    db: AsyncSession,
    org_id: UUID,
    req: ClinicScheduledBookingRequest,
    actor_user_id: UUID | None = None,
) -> Appointment:
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found.")

    req.scheduled_at = in_clinic_timezone(org, req.scheduled_at)
    is_avail, reason = await lock_and_verify_slot(db, org, req.scheduled_at, doctor_id=req.doctor_id)
    if not is_avail:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)

    patient = await find_or_create_patient(
        db=db,
        org_id=org_id,
        phone=req.patient_phone,
        full_name=req.patient_name,
        dob=req.dob,
        gender=req.gender,
        notes=req.notes,
        country_code=getattr(org, "country_code", None),
    )

    bill_items = req.bill_items
    if bill_items is None:
        fee = float(org.consultation_fee) if org.consultation_fee is not None else 0.0
        bill_items = [{"name": "Consultation Fee", "price": fee, "qty": 1}]

    appointment = Appointment(
        org_id=org_id,
        patient_id=patient.id,
        doctor_id=req.doctor_id,
        source="staff",
        status="booked",
        scheduled_at=req.scheduled_at,
        arrived_at=None,
        chief_complaint=(req.chief_complaint or None),
        notes=req.notes,
        bill_items=bill_items,
        custom_fields=(req.custom_fields or {}),
    )
    db.add(appointment)
    await db.flush()
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appointment.id,
        event_type="booked",
        actor_user_id=actor_user_id,
        metadata={"source": "staff"},
    )
    await db.commit()
    await db.refresh(appointment)

    try:
        from app.services.infra.redis_cache import distributed_redis

        tz_str = require_clinic_timezone(org)
        local_date_str = req.scheduled_at.astimezone(ZoneInfo(tz_str)).date().isoformat()
        await distributed_redis.invalidate_slots_for_day(
            str(org_id), local_date_str, str(req.doctor_id) if req.doctor_id else None
        )
    except Exception:
        pass

    try:
        from app.services.infra.websocket_manager import ws_manager

        await ws_manager.broadcast_to_org(
            str(org_id),
            {
                "event": "APPOINTMENT_BOOKED",
                "appointment_id": str(appointment.id),
                "scheduled_at": req.scheduled_at.isoformat(),
                "source": "staff",
            },
        )
    except Exception:
        pass

    return appointment


async def book_clinic_walkin_appointment(
    db: AsyncSession,
    org_id: UUID,
    req: ClinicWalkinBookingRequest,
    actor_user_id: UUID | None = None,
) -> Appointment:
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found.")

    now = datetime.now(UTC)
    blocked = await walk_in_block_reason(db, org, now)
    if blocked:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=blocked)
    patient = await find_or_create_patient(
        db=db,
        org_id=org_id,
        phone=req.patient_phone,
        full_name=req.patient_name,
        dob=req.dob,
        gender=req.gender,
        notes=req.notes,
        country_code=getattr(org, "country_code", None),
    )

    bill_items = req.bill_items
    if bill_items is None:
        fee = float(org.consultation_fee) if org.consultation_fee is not None else 0.0
        bill_items = [{"name": "Consultation Fee", "price": fee, "qty": 1}]

    appointment = Appointment(
        org_id=org_id,
        patient_id=patient.id,
        doctor_id=req.doctor_id,
        source="walk_in",
        status="arrived",
        scheduled_at=now,
        arrived_at=now,
        chief_complaint=(req.chief_complaint or None),
        notes=req.notes,
        bill_items=bill_items,
        custom_fields=(req.custom_fields or {}),
    )
    db.add(appointment)
    await db.flush()
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appointment.id,
        event_type="booked",
        actor_user_id=actor_user_id,
        metadata={"source": "walk_in"},
    )
    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appointment.id,
        event_type="arrived",
        actor_user_id=actor_user_id,
        metadata={"source": "walk_in"},
    )
    await db.commit()
    await db.refresh(appointment)

    try:
        from app.services.infra.redis_cache import distributed_redis

        tz_str = require_clinic_timezone(org)
        local_date_str = now.astimezone(ZoneInfo(tz_str)).date().isoformat()
        await distributed_redis.invalidate_slots_for_day(
            str(org_id), local_date_str, str(req.doctor_id) if req.doctor_id else None
        )
    except Exception:
        pass

    try:
        from app.services.infra.websocket_manager import ws_manager

        await ws_manager.broadcast_to_org(
            str(org_id),
            {
                "event": "APPOINTMENT_BOOKED",
                "appointment_id": str(appointment.id),
                "scheduled_at": now.isoformat(),
                "source": "walk_in",
            },
        )
    except Exception:
        pass

    return appointment


async def book_voice_appointment(
    db: AsyncSession,
    org_id: UUID,
    caller_phone: str,
    patient_name: str,
    scheduled_at: datetime,
    call_id: UUID | None = None,
    doctor_id: UUID | None = None,
    chief_complaint: str | None = None,
    custom_fields: dict[str, Any] | None = None,
) -> Appointment:
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found.")

    is_avail, reason = await lock_and_verify_slot(db, org, scheduled_at, doctor_id=doctor_id)
    if not is_avail:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)

    patient = await find_or_create_patient(
        db=db,
        org_id=org_id,
        phone=caller_phone,
        full_name=patient_name,
        country_code=getattr(org, "country_code", None),
    )

    fee = float(org.consultation_fee) if org.consultation_fee is not None else 0.0
    bill_items = [{"name": "Consultation Fee", "price": fee, "qty": 1}]

    appointment = Appointment(
        org_id=org_id,
        patient_id=patient.id,
        doctor_id=doctor_id,
        source="voice",
        status="booked",
        scheduled_at=scheduled_at,
        arrived_at=None,
        chief_complaint=(chief_complaint.strip() if chief_complaint and chief_complaint.strip() else None),
        bill_items=bill_items,
        custom_fields=(custom_fields or {}),
    )
    db.add(appointment)
    await db.flush()

    if call_id:
        call = await db.get(Call, call_id)
        if call and call.org_id == org_id:
            call.appointment_id = appointment.id
            call.patient_id = patient.id
            if not call.outcome:
                call.outcome = "booking"

    await record_appointment_event(
        db,
        org_id=org_id,
        appointment_id=appointment.id,
        event_type="booked",
        actor_call_id=call_id,
        metadata={"source": "voice"},
    )
    await db.commit()
    await db.refresh(appointment)

    try:
        from app.services.infra.redis_cache import distributed_redis

        tz_str = require_clinic_timezone(org)
        local_date_str = scheduled_at.astimezone(ZoneInfo(tz_str)).date().isoformat()
        await distributed_redis.invalidate_slots_for_day(
            str(org_id), local_date_str, str(doctor_id) if doctor_id else None
        )
        if call_id:
            await distributed_redis.release_slot_offer(
                str(org_id),
                scheduled_at.isoformat(),
                str(call_id),
                str(doctor_id) if doctor_id else None,
            )
    except Exception:
        pass

    try:
        from app.services.infra.websocket_manager import ws_manager

        await ws_manager.broadcast_to_org(
            str(org_id),
            {
                "event": "APPOINTMENT_BOOKED",
                "appointment_id": str(appointment.id),
                "scheduled_at": scheduled_at.isoformat(),
                "source": "voice",
            },
        )
    except Exception:
        pass

    return appointment
