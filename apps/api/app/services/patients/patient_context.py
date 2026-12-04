from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.appointment import Appointment
from app.models.patient import Patient


async def evaluate_returning_patient_context(
    db: AsyncSession,
    org_id: UUID,
    caller_phone: str,
    session_known_name: str | None = None,
    session_known_dob: date | None = None,
    locked_patient_id: str | None = None,
) -> dict[str, Any]:
    clean_phone = "".join(ch for ch in caller_phone if ch.isdigit() or ch == "+")
    if not clean_phone:
        clean_phone = caller_phone.strip()

    if locked_patient_id:
        try:
            p_lock_res = await db.execute(select(Patient).where(Patient.id == UUID(locked_patient_id)))
            locked_patient = p_lock_res.scalars().first()
            if locked_patient:
                appt_res = await db.execute(
                    select(Appointment)
                    .where(
                        Appointment.patient_id == locked_patient.id,
                        Appointment.status.in_(["booked", "arrived"]),
                    )
                    .order_by(Appointment.scheduled_at.asc())
                )
                active_appts = list(appt_res.scalars().all())
                return {
                    "status": "RETURNING_PATIENT",
                    "patient": locked_patient,
                    "patients": [locked_patient],
                    "active_appointments": active_appts,
                    "active_appointment": active_appts[0] if active_appts else None,
                    "has_multiple_active": len(active_appts) > 1,
                    "disambiguation_prompt": None,
                }
        except Exception:
            pass

    p_res = await db.execute(select(Patient).where(Patient.org_id == org_id, Patient.phone == clean_phone))
    patients = list(p_res.scalars().all())

    if not patients:
        matched_patient_by_name = None
        if session_known_name:
            name_query = select(Patient).where(
                Patient.org_id == org_id,
                func.lower(Patient.full_name) == session_known_name.strip().lower(),
            )
            name_res = await db.execute(name_query)
            matched_patient_by_name = name_res.scalars().first()

        if matched_patient_by_name:
            patient = matched_patient_by_name
            patients = [patient]
        else:
            return {
                "status": "NEW_PATIENT",
                "patient": None,
                "patients": [],
                "active_appointments": [],
                "active_appointment": None,
                "has_multiple_active": False,
                "disambiguation_prompt": None,
            }
    else:
        patient = None
        if len(patients) > 1:
            if session_known_name:
                name_lower = session_known_name.strip().lower()
                for p in patients:
                    if p.full_name.strip().lower() in name_lower or name_lower in p.full_name.strip().lower():
                        patient = p
                        break
            if not patient:
                patient = patients[0]
        else:
            patient = patients[0]

    appt_res = await db.execute(
        select(Appointment)
        .where(
            Appointment.patient_id == patient.id,
            Appointment.status.in_(["booked", "arrived"]),
        )
        .order_by(Appointment.scheduled_at.asc())
    )
    active_appts = list(appt_res.scalars().all())

    return {
        "status": "RETURNING_PATIENT",
        "patient": patient,
        "patients": patients,
        "active_appointments": active_appts,
        "active_appointment": active_appts[0] if active_appts else None,
        "has_multiple_active": len(active_appts) > 1,
        "disambiguation_prompt": None,
    }
