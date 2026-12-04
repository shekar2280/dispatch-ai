from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.services.billing.payment import bill_line_total


async def get_daily_cash_reconciliation(
    db: AsyncSession,
    org_id: UUID,
    target_date: date,
) -> dict[str, Any]:
    org = await db.get(Organization, org_id) if hasattr(db, "get") else None
    tz = ZoneInfo(require_clinic_timezone(org))

    day_start_utc = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(UTC)
    day_end_utc = datetime.combine(target_date, time.max, tzinfo=tz).astimezone(UTC)

    cash_res = await db.execute(
        select(func.count(Payment.id), func.coalesce(func.sum(Payment.amount), Decimal("0.00"))).where(
            Payment.org_id == org_id,
            Payment.method == "Cash",
            Payment.status == "paid",
            Payment.received_at >= day_start_utc,
            Payment.received_at <= day_end_utc,
        )
    )
    cash_count, cash_total = cash_res.one()

    upi_res = await db.execute(
        select(func.count(Payment.id), func.coalesce(func.sum(Payment.amount), Decimal("0.00"))).where(
            Payment.org_id == org_id,
            Payment.method == "UPI",
            Payment.status == "paid",
            Payment.received_at >= day_start_utc,
            Payment.received_at <= day_end_utc,
        )
    )
    upi_count, upi_total = upi_res.one()

    appts_res = await db.execute(
        select(Appointment, Patient, User)
        .outerjoin(Patient, Appointment.patient_id == Patient.id)
        .outerjoin(User, Appointment.doctor_id == User.id)
        .where(
            Appointment.org_id == org_id,
            Appointment.scheduled_at >= day_start_utc,
            Appointment.scheduled_at <= day_end_utc,
            Appointment.status != "cancelled",
        )
    )
    rows = appts_res.all()

    doctor_breakdown: dict[str, dict[str, Any]] = {}
    pending_bills = []

    for appt, _patient, doctor in rows:
        bill_items = getattr(appt, "bill_items", None) or []
        b_rev = float(sum((bill_line_total(item) for item in bill_items), Decimal("0.00")))
        doc_name = getattr(doctor, "full_name", None) or "Unassigned Clinician"
        p_count = 1

        if doc_name not in doctor_breakdown:
            doctor_breakdown[doc_name] = {
                "doctor_name": doc_name,
                "patient_count": 0,
                "billed_revenue": 0.0,
            }
        doctor_breakdown[doc_name]["patient_count"] += p_count
        doctor_breakdown[doc_name]["billed_revenue"] += b_rev

    return {
        "org_id": str(org_id),
        "target_date": target_date.isoformat(),
        "cash_total": float(cash_total or 0.0),
        "cash_count": int(cash_count or 0),
        "upi_total": float(upi_total or 0.0),
        "upi_count": int(upi_count or 0),
        "total_collected": float((cash_total or Decimal("0.00")) + (upi_total or Decimal("0.00"))),
        "total_transactions": int((cash_count or 0) + (upi_count or 0)),
        "doctor_breakdown": list(doctor_breakdown.values()),
        "pending_bills": pending_bills,
    }
