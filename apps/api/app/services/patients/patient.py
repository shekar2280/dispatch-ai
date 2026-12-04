import logging
import uuid
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.phone_utils import normalize_phone_e164
from app.models.appointment import Appointment
from app.models.call import Call
from app.models.patient import Patient
from app.models.user import User
from app.schemas.patient import PatientCreate, PatientUpdate

logger = logging.getLogger("app.services.patients.patient")


def canonical_phone(phone: str | None, default_country: str | None = None) -> str:
    raw = (phone or "").strip()
    normalized = normalize_phone_e164(raw, (default_country or "").strip().upper() or None)
    return normalized.e164_phone if normalized.is_valid else raw


def _phone_digits(phone: str | None) -> str:
    return "".join(ch for ch in (phone or "") if ch.isdigit() or ch == "+")


def storage_phone(phone: str | None, default_country: str | None = None) -> str:
    canonical = canonical_phone(phone, default_country)
    return canonical if canonical.startswith("+") else _phone_digits(phone) or canonical


def patient_phone_forms(phone: str | None, default_country: str | None = None) -> set[str]:
    forms = {
        storage_phone(phone, default_country),
        canonical_phone(phone, default_country),
        canonical_phone(phone),
        _phone_digits(phone),
    }
    forms.discard("")
    return forms


def phone_matches_patient(phone: str):
    norm = canonical_phone(phone)
    return Patient.phone == norm


async def get_patient_by_name_and_phone(
    db: AsyncSession,
    org_id: UUID,
    phone_number: str,
    first_name: str,
    last_name: str | None = None,
) -> Patient | None:
    target_phone = canonical_phone(phone_number)
    full = f"{first_name} {last_name or ''}".strip().lower()

    stmt = (
        select(Patient)
        .where(
            Patient.org_id == org_id,
            Patient.phone == target_phone,
            func.lower(Patient.full_name) == full,
        )
        .order_by(Patient.created_at.asc())
    )

    res = await db.execute(stmt)
    matches = res.scalars().all()
    if len(matches) > 1:
        raise HTTPException(status_code=409, detail="Multiple patient profiles match. Verify a patient ID.")
    return matches[0] if matches else None


async def get_all_patients_for_phone(
    db: AsyncSession,
    org_id: UUID,
    phone_number: str,
) -> list[Patient]:
    target_phone = canonical_phone(phone_number)

    stmt = (
        select(Patient)
        .where(
            Patient.org_id == org_id,
            Patient.phone == target_phone,
        )
        .order_by(Patient.created_at.asc())
    )

    res = await db.execute(stmt)
    return list(res.scalars().all())


async def get_or_create_patient_profile(
    db: AsyncSession,
    org_id: UUID,
    phone_number: str,
    first_name: str,
    last_name: str = "",
    created_by_type: str = "VOICE_AI",
    created_by_user_id: UUID | None = None,
) -> Patient:
    target_phone = canonical_phone(phone_number)
    full_name = f"{first_name} {last_name}".strip()

    stmt = select(Patient).where(
        Patient.org_id == org_id,
        Patient.phone == target_phone,
        func.lower(Patient.full_name) == full_name.lower(),
    )
    existing = (await db.execute(stmt)).scalars().first()
    if existing:
        return existing

    new_patient = Patient(
        id=uuid.uuid4(),
        org_id=org_id,
        phone=target_phone,
        full_name=full_name,
    )
    db.add(new_patient)
    await db.commit()
    await db.refresh(new_patient)
    return new_patient


async def get_patient_by_phone(
    db: AsyncSession,
    phone_number: str,
    org_id: UUID | None = None,
) -> Patient | None:
    target_phone = canonical_phone(phone_number)
    stmt = select(Patient).where(Patient.phone == target_phone)
    if org_id:
        stmt = stmt.where(Patient.org_id == org_id)
    stmt = stmt.order_by(Patient.created_at.asc())
    res = await db.execute(stmt)
    matches = res.scalars().all()
    if len(matches) > 1:
        raise HTTPException(409, "Multiple patients share this phone. Select a verified patient ID.")
    return matches[0] if matches else None


async def get_patient_by_id(
    db: AsyncSession,
    patient_id: UUID,
    org_id: UUID | None = None,
    include_archived: bool = False,
) -> Patient | None:
    stmt = select(Patient).where(Patient.id == patient_id)
    if org_id:
        stmt = stmt.where(Patient.org_id == org_id)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


async def get_all_patients(
    db: AsyncSession,
    org_id: UUID,
) -> list[Patient]:
    stmt = select(Patient).where(Patient.org_id == org_id).order_by(Patient.created_at.desc())
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def create_patient(
    db: AsyncSession,
    patient_in: PatientCreate,
    org_id: UUID | None = None,
) -> Patient:
    target_phone = canonical_phone(patient_in.phone)
    resolved_org_id = org_id or patient_in.org_id
    if not resolved_org_id:
        raise HTTPException(status_code=400, detail="Organization ID is required")

    new_patient = Patient(
        id=uuid.uuid4(),
        org_id=resolved_org_id,
        phone=target_phone,
        full_name=patient_in.full_name.strip(),
        dob=patient_in.dob,
        gender=patient_in.gender,
        notes=patient_in.notes,
    )
    db.add(new_patient)
    await db.commit()
    await db.refresh(new_patient)
    return new_patient


async def update_patient(
    db: AsyncSession,
    patient_id: UUID,
    patient_in: PatientUpdate,
    org_id: UUID | None = None,
) -> Patient | None:
    patient = await get_patient_by_id(db, patient_id, org_id)
    if not patient:
        return None

    if patient_in.phone is not None:
        patient.phone = canonical_phone(patient_in.phone)
    if patient_in.full_name is not None:
        patient.full_name = patient_in.full_name.strip()
    if patient_in.dob is not None:
        patient.dob = patient_in.dob
    if patient_in.gender is not None:
        patient.gender = patient_in.gender
    if patient_in.notes is not None:
        patient.notes = patient_in.notes

    await db.commit()
    await db.refresh(patient)
    return patient


async def delete_patient(
    db: AsyncSession,
    patient_id: UUID,
    org_id: UUID,
    user_id: UUID | None = None,
) -> bool:
    patient = await get_patient_by_id(db, patient_id, org_id)
    if not patient:
        return False
    await db.delete(patient)
    await db.commit()
    return True


async def restore_patient(
    db: AsyncSession,
    patient_id: UUID,
    org_id: UUID,
    user_id: UUID | None = None,
) -> Patient | None:
    return await get_patient_by_id(db, patient_id, org_id)


async def find_named_patient(
    db: AsyncSession,
    org_id: UUID,
    phone: str,
    first_name: str,
    last_name: str,
) -> tuple[Patient | None, bool]:
    target_phone = canonical_phone(phone)
    full = f"{first_name} {last_name}".strip().casefold()
    candidates = (
        (
            await db.execute(
                select(Patient).where(
                    Patient.org_id == org_id,
                    Patient.phone == target_phone,
                )
            )
        )
        .scalars()
        .all()
    )
    matches = [p for p in candidates if p.full_name.strip().casefold() == full]
    return (matches[0] if len(matches) == 1 else None, len(matches) > 1)


async def get_or_create_voice_patient(
    db: AsyncSession,
    org_id: UUID,
    phone: str,
    first_name: str,
    last_name: str = "",
    find_named_patient_fn: Any = None,
    has_active_visit_fn: Any = None,
) -> tuple[Patient | None, str | None]:
    target_phone = canonical_phone(phone)
    if not target_phone:
        return None, "missing_phone"
    full_name = f"{first_name} {last_name}".strip()
    finder = find_named_patient_fn or find_named_patient
    patient, ambiguous = await finder(db, org_id, target_phone, first_name, last_name)
    if ambiguous:
        return None, "identity_ambiguous"
    if not patient:
        patient = Patient(
            id=uuid.uuid4(),
            org_id=org_id,
            phone=target_phone,
            full_name=full_name,
        )
        db.add(patient)
        await db.commit()
        await db.refresh(patient)
        return patient, None
    return patient, None


async def verify_patient_identity(
    db: AsyncSession,
    org_id: UUID,
    phone: str,
    first_name: str,
    last_name: str = "",
    call_session_id: UUID | None = None,
    org_obj: Any = None,
    find_named_patient_fn: Any = None,
) -> dict[str, Any]:
    target_phone = canonical_phone(phone)
    finder = find_named_patient_fn or find_named_patient
    patient, ambiguous = await finder(
        db,
        org_id,
        target_phone,
        first_name,
        last_name,
    )
    if ambiguous:
        return {"verified": False, "message": "More than one profile matches. Please contact reception."}

    full_name = f"{first_name} {last_name}".strip()
    if not patient:
        return {
            "verified": False,
            "message": f"No record found for '{full_name}'. We can create a new appointment.",
        }

    if call_session_id:
        call = await db.get(Call, call_session_id)
        if call and call.org_id == org_id:
            call.patient_id = patient.id
            await db.commit()

    now_utc = datetime.now(UTC)
    appt_res = await db.execute(
        select(Appointment, User)
        .outerjoin(User, Appointment.doctor_id == User.id)
        .where(
            Appointment.patient_id == patient.id,
            Appointment.org_id == org_id,
            Appointment.status.in_(["booked", "arrived"]),
            Appointment.scheduled_at >= now_utc,
        )
        .order_by(Appointment.scheduled_at.asc())
    )
    rows = appt_res.all()
    active_appts = []
    for a, doc in rows:
        d_name = doc.full_name.strip() if doc and doc.full_name else "Attending Physician"
        doctor_name = d_name if d_name.lower().startswith(("dr.", "doctor ")) else f"Dr. {d_name}"
        active_appts.append(
            {
                "appointment_id": str(a.id),
                "scheduled_at": a.scheduled_at.isoformat() if a.scheduled_at else None,
                "doctor_name": doctor_name,
                "status": a.status,
            }
        )

    return {
        "verified": True,
        "patient_id": str(patient.id),
        "patient_name": patient.full_name,
        "active_appointments": active_appts,
        "message": f"Identity verified for {patient.full_name}.",
    }
