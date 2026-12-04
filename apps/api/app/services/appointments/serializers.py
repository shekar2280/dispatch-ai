from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.schemas.appointment import AppointmentResponse
from app.services.billing.payment import bill_line_total

_STATUS_UI_MAP = {"booked": "scheduled"}


def _can_see_clinical(user: User | None) -> bool:
    if user is None:
        return True
    return user.role == "doctor" or bool(user.is_platform_admin)


async def build_single_appointment_response(
    db: AsyncSession,
    appt: Appointment,
    org_id: UUID,
    patient: Patient | None = None,
    doctor: User | None = None,
    org_tz: str | None = None,
    current_user: User | None = None,
) -> AppointmentResponse:
    clinical = _can_see_clinical(current_user)
    if patient is None and appt.patient_id:
        patient = await db.get(Patient, appt.patient_id)
    if doctor is None and appt.doctor_id:
        doctor = await db.get(User, appt.doctor_id)
    if org_tz is None:
        org_obj = await db.get(Organization, org_id)
        org_tz = require_clinic_timezone(org_obj)

    payments_res = await db.execute(
        select(Payment).where(
            Payment.org_id == org_id,
            Payment.appointment_id == appt.id,
            Payment.status == "paid",
        )
    )
    payments = payments_res.scalars().all()
    amount_paid = sum(float(p.amount) for p in payments)

    bill_items = appt.bill_items or []
    total_fee = float(sum((bill_line_total(item) for item in bill_items), Decimal("0.00")))
    balance_due = max(0.0, total_fee - amount_paid)

    appointment_date = None
    appointment_time = None
    if appt.scheduled_at:
        local_dt = appt.scheduled_at.astimezone(ZoneInfo(org_tz))
        appointment_date = local_dt.date().isoformat()
        appointment_time = local_dt.strftime("%H:%M")

    raw_status = str(getattr(appt.status, "value", appt.status))
    ui_status = _STATUS_UI_MAP.get(raw_status, raw_status)

    return AppointmentResponse(
        id=appt.id,
        org_id=appt.org_id,
        patient_id=appt.patient_id,
        doctor_id=appt.doctor_id,
        scheduled_at=appt.scheduled_at,
        arrived_at=appt.arrived_at,
        billed_on=getattr(appt, "billed_on", None),
        billed_at=getattr(appt, "billed_at", None),
        cancellation_reason=getattr(appt, "cancellation_reason", None),
        source=str(getattr(appt.source, "value", appt.source)),
        status=ui_status,
        chief_complaint=appt.chief_complaint,
        notes=appt.notes if clinical else None,
        vitals=appt.vitals if clinical else None,
        prescription=appt.prescription if clinical else None,
        bill_items=bill_items,
        custom_fields=(getattr(appt, "custom_fields", None) or {}),
        created_at=appt.created_at,
        updated_at=appt.updated_at,
        patient_name=patient.full_name if patient else "Unknown Patient",
        patient_phone=patient.phone if patient else "",
        doctor_name=doctor.full_name if doctor else None,
        amount_paid=amount_paid,
        total_fee=total_fee,
        fee=total_fee,
        balance_due=balance_due,
        appointment_date=appointment_date,
        appointment_time=appointment_time,
    )


async def build_appointment_list_response(
    db: AsyncSession,
    appointments: list[Appointment],
    org_id: UUID,
    current_user: User | None = None,
) -> list[AppointmentResponse]:
    if not appointments:
        return []

    patient_ids = {a.patient_id for a in appointments if a.patient_id}
    doctor_ids = {a.doctor_id for a in appointments if a.doctor_id}

    patients_by_id = {}
    if patient_ids:
        res = await db.execute(select(Patient).where(Patient.id.in_(patient_ids)))
        patients_by_id = {p.id: p for p in res.scalars().all()}

    doctors_by_id = {}
    if doctor_ids:
        res = await db.execute(select(User).where(User.id.in_(doctor_ids)))
        doctors_by_id = {u.id: u for u in res.scalars().all()}

    org_obj = await db.get(Organization, org_id)
    org_tz = require_clinic_timezone(org_obj)

    return [
        await build_single_appointment_response(
            db=db,
            appt=a,
            org_id=org_id,
            patient=patients_by_id.get(a.patient_id),
            doctor=doctors_by_id.get(a.doctor_id),
            org_tz=org_tz,
            current_user=current_user,
        )
        for a in appointments
    ]
