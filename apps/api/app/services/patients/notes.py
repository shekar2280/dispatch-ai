from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment
from app.models.patient import Patient


async def save_patient_ehr_note_service(
    db: AsyncSession,
    org_id: UUID,
    patient_id: UUID,
    note: str,
    author_id: UUID | None = None,
    author_name: str | None = None,
) -> dict[str, Any]:
    patient = await db.get(Patient, patient_id)
    if not patient or patient.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic patient not found.",
        )

    clean_note = note.strip()
    if not clean_note or len(clean_note) > 5000:
        raise HTTPException(422, "Write a note between 1 and 5,000 characters.")

    patient.notes = clean_note
    await db.commit()
    await db.refresh(patient)
    return {"status": "saved", "patient_id": str(patient.id), "note": clean_note}


async def update_clinic_doctor_notes(
    db: AsyncSession,
    org_id: UUID,
    appointment_id: UUID,
    notes: str | None = None,
    bill_items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    appt = await db.get(Appointment, appointment_id)
    if not appt or appt.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic appointment not found.",
        )

    if notes is not None:
        appt.notes = notes.strip()
    if bill_items is not None:
        appt.bill_items = [
            b if isinstance(b, dict) else (b.model_dump() if hasattr(b, "model_dump") else dict(b)) for b in bill_items
        ]
    await db.commit()
    await db.refresh(appt)
    return {
        "status": "saved",
        "appointment_id": str(appt.id),
        "notes": appt.notes,
        "bill_items": appt.bill_items or [],
    }
