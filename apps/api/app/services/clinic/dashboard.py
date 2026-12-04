import zoneinfo
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import Integer, cast, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.services.billing.payment import bill_line_total


async def get_clinic_live_dashboard(db: AsyncSession, org_id: UUID) -> dict[str, Any]:
    clinic_org = await db.get(Organization, org_id)
    if not clinic_org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic organization not found",
        )

    tz_str = require_clinic_timezone(clinic_org)
    tz = zoneinfo.ZoneInfo(tz_str)
    now_local = datetime.now(tz)
    today_local = now_local.date()

    day_start = datetime.combine(today_local, time.min, tzinfo=tz).astimezone(UTC)
    day_end = datetime.combine(today_local + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)

    appts_query = (
        select(Appointment, Patient)
        .outerjoin(Patient, Appointment.patient_id == Patient.id)
        .where(
            Appointment.org_id == org_id,
            Appointment.scheduled_at >= day_start,
            Appointment.scheduled_at < day_end,
            Appointment.status != "cancelled",
        )
        .order_by(Appointment.scheduled_at.asc())
    )
    res = await db.execute(appts_query)
    rows = res.all()

    all_today: list[dict[str, Any]] = []
    active_patient: dict[str, Any] | None = None
    next_patient: dict[str, Any] | None = None
    waiting_queue: list[dict[str, Any]] = []

    completed_count = 0
    no_show_count = 0
    today_revenue_collected = 0.0
    today_revenue_pending = 0.0

    appt_ids = [appt.id for appt, _ in rows]
    paid_appts = set()
    if appt_ids:
        paid_res = await db.execute(
            select(Payment.appointment_id).where(
                Payment.appointment_id.in_(appt_ids),
                Payment.status == "paid",
            )
        )
        paid_appts = set(paid_res.scalars().all())

    consult_fee = float(clinic_org.consultation_fee or 0)

    for appt, patient in rows:
        p_name = patient.full_name if patient else "Walk-in Patient"
        p_phone = patient.phone if patient else ""

        fee_val = consult_fee
        if appt.bill_items and isinstance(appt.bill_items, list):
            fee_val = float(sum((bill_line_total(item) for item in appt.bill_items), Decimal("0.00")))

        is_paid = appt.id in paid_appts
        if is_paid:
            today_revenue_collected += fee_val
        else:
            today_revenue_pending += fee_val

        if appt.status == "completed":
            completed_count += 1
        elif appt.status == "no_show":
            no_show_count += 1

        local_time_str = appt.scheduled_at.astimezone(tz).strftime("%I:%M %p") if appt.scheduled_at else ""

        age_str = ""
        if patient and patient.dob:
            age_years = (
                today_local.year
                - patient.dob.year
                - ((today_local.month, today_local.day) < (patient.dob.month, patient.dob.day))
            )
            age_str = f"{age_years} yrs"

        item = {
            "appointment_id": str(appt.id),
            "patient_id": str(appt.patient_id) if appt.patient_id else "",
            "patient_name": p_name,
            "patient_phone": p_phone,
            "appointment_time": local_time_str,
            "scheduled_at": appt.scheduled_at.isoformat() if appt.scheduled_at else "",
            "arrived_at": appt.arrived_at.isoformat() if appt.arrived_at else "",
            "status": appt.status,
            "notes": appt.notes or "",
            "fee": fee_val,
            "payment_status": "paid" if is_paid else "pending",
            "source": appt.source,
            "gender": patient.gender if patient and patient.gender else "N/A",
            "age": age_str,
            "dob": patient.dob.isoformat() if patient and patient.dob else "",
        }
        item["called_in_at"] = appt.called_in_at.isoformat() if appt.called_in_at else ""
        item["carry_over"] = False
        all_today.append(item)

    from app.services.appointments.queue import get_clinic_queue

    items_by_id = {item["appointment_id"]: item for item in all_today}
    queue_appts = await get_clinic_queue(db, org_id)
    carry_over = [a for a in queue_appts if str(a.id) not in items_by_id]
    if carry_over:
        patient_ids = {a.patient_id for a in carry_over if a.patient_id}
        patients = {}
        if patient_ids:
            patients = {
                p.id: p for p in (await db.execute(select(Patient).where(Patient.id.in_(patient_ids)))).scalars()
            }
        for appt in carry_over:
            patient = patients.get(appt.patient_id)
            items_by_id[str(appt.id)] = {
                "appointment_id": str(appt.id),
                "patient_id": str(appt.patient_id) if appt.patient_id else "",
                "patient_name": patient.full_name if patient else "Walk-in Patient",
                "patient_phone": patient.phone if patient else "",
                "appointment_time": appt.scheduled_at.astimezone(tz).strftime("%I:%M %p") if appt.scheduled_at else "",
                "scheduled_at": appt.scheduled_at.isoformat() if appt.scheduled_at else "",
                "arrived_at": appt.arrived_at.isoformat() if appt.arrived_at else "",
                "status": appt.status,
                "notes": appt.notes or "",
                "fee": float(sum((bill_line_total(i) for i in appt.bill_items or []), Decimal("0.00")))
                if appt.bill_items
                else consult_fee,
                "payment_status": "pending",
                "source": appt.source,
                "gender": patient.gender if patient and patient.gender else "N/A",
                "age": "",
                "dob": patient.dob.isoformat() if patient and patient.dob else "",
                "called_in_at": appt.called_in_at.isoformat() if appt.called_in_at else "",
                "carry_over": True,
            }

    for appt in queue_appts:
        item = items_by_id[str(appt.id)]
        if appt.called_in_at is not None and active_patient is None:
            active_patient = {**item, "status": "in_progress"}
        else:
            waiting_queue.append(item)

    if waiting_queue:
        next_patient = waiting_queue[0]

    doctor_res = await db.scalar(
        select(User.full_name)
        .where(
            User.org_id == org_id,
            User.role == "doctor",
            User.is_active.is_(True),
        )
        .order_by(User.created_at.asc())
        .limit(1)
    )

    emergency_calls = (
        await db.execute(
            select(Call)
            .where(
                Call.org_id == org_id,
                Call.outcome == "emergency",
                Call.started_at >= day_start,
                Call.started_at < day_end,
            )
            .order_by(Call.started_at.desc())
            .limit(10)
        )
    ).scalars()
    emergency_callbacks = [
        {
            "session_id": str(call.id),
            "caller_phone": call.caller_phone,
            "call_time": call.started_at.astimezone(tz).strftime("%I:%M %p").lstrip("0"),
            "emergency_reason": call.summary or "Caller described a medical emergency",
        }
        for call in emergency_calls
    ]

    return {
        "doctor_name": doctor_res or "",
        "clinic_name": clinic_org.name,
        "specialty": clinic_org.specialty or "",
        "today_date": today_local.isoformat(),
        "today_date_label": today_local.strftime("%A, %d %B"),
        "summary": {
            "total_today": len(all_today),
            "completed_count": completed_count,
            "in_room_count": 1 if active_patient else 0,
            "waiting_count": len(waiting_queue),
            "no_show_count": no_show_count,
            "revenue_collected": round(today_revenue_collected, 2),
            "revenue_pending": round(today_revenue_pending, 2),
        },
        "active_patient": active_patient,
        "next_patient": next_patient,
        "waiting_queue": waiting_queue,
        "emergency_callbacks": emergency_callbacks,
    }


async def get_clinic_patients_service(
    db: AsyncSession,
    org_id: UUID,
    limit: int = 50,
    offset: int = 0,
    search: str = "",
    patient_id: UUID | None = None,
    include_clinical_search: bool = False,
) -> list[dict[str, Any]]:
    query = select(Patient).where(Patient.org_id == org_id)
    if patient_id:
        query = query.where(Patient.id == patient_id)
    for token in search.split():
        query = query.where(
            or_(
                Patient.full_name.ilike(f"%{token}%"),
                Patient.phone.ilike(f"%{token}%"),
            )
        )
    patients = (
        (await db.execute(query.order_by(Patient.created_at.desc(), Patient.id).limit(limit).offset(offset)))
        .scalars()
        .all()
    )
    if not patients:
        return []

    p_ids = [p.id for p in patients]
    all_appts = (
        (
            await db.execute(
                select(Appointment)
                .where(Appointment.org_id == org_id, Appointment.patient_id.in_(p_ids))
                .order_by(Appointment.scheduled_at.desc())
            )
        )
        .scalars()
        .all()
    )

    appts_by_patient: dict[UUID, list[Appointment]] = {}
    for a in all_appts:
        appts_by_patient.setdefault(a.patient_id, []).append(a)

    today = datetime.now(UTC).date()
    result = []
    for p in patients:
        p_appts = appts_by_patient.get(p.id, [])
        total_visits = len(p_appts)
        last_visit = "Never"
        if p_appts:
            latest = p_appts[0]
            if latest.scheduled_at:
                last_visit = latest.scheduled_at.strftime("%d %b %Y")

        notes = [p.notes.strip()] if p.notes and p.notes.strip() else []
        for a in p_appts:
            if a.notes and a.notes.strip() and a.notes.strip() not in notes:
                notes.append(a.notes.strip())

        age_gender = "Adult"
        if p.dob:
            age = (today - p.dob).days // 365
            age_gender = f"{age} / {p.gender[0].upper()}" if p.gender else str(age)
        elif p.gender:
            age_gender = p.gender

        result.append(
            {
                "id": str(p.id),
                "name": p.full_name,
                "phone": p.phone,
                "dob": p.dob.isoformat() if p.dob else None,
                "gender": p.gender or "",
                "age_gender": age_gender,
                "last_visit": last_visit,
                "total_visits": total_visits,
                "notes": notes,
                "address": getattr(p, "address", None) or "",
            }
        )
    return result


async def save_patient_ehr_note_service(
    db: AsyncSession,
    org_id: UUID,
    patient_id: UUID,
    note: str,
) -> dict[str, Any]:
    patient = await db.get(Patient, patient_id)
    if not patient or patient.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic patient not found",
        )

    clean_note = note.strip()
    if clean_note:
        if patient.notes:
            patient.notes = f"{patient.notes}\n{clean_note}"
        else:
            patient.notes = clean_note
        await db.commit()
        await db.refresh(patient)

    return {"status": "saved", "patient_id": str(patient.id), "note": clean_note}


async def get_clinic_analytics_data(
    db: AsyncSession,
    org_id: UUID,
    period: str = "month",
) -> dict[str, Any]:
    clinic_org = await db.get(Organization, org_id)
    if not clinic_org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic organization not found",
        )
    tz_str = require_clinic_timezone(clinic_org)
    tz = zoneinfo.ZoneInfo(tz_str)
    now_local = datetime.now(tz)
    today = now_local.date()

    if period == "week":
        days_back = 7
    elif period == "year":
        days_back = 365
    else:
        period = "month"
        days_back = 30

    start_date = today - timedelta(days=days_back)
    start_dt = datetime.combine(start_date, time.min, tzinfo=tz).astimezone(UTC)

    stats_query = select(
        func.count(Appointment.id).label("total"),
        func.sum(cast(Appointment.status == "completed", Integer)).label("completed"),
        func.sum(cast(Appointment.status.in_(["no_show", "cancelled"]), Integer)).label("no_shows"),
        func.sum(cast(Appointment.source == "voice", Integer)).label("voice_ai"),
        func.sum(cast(Appointment.source == "walkin", Integer)).label("walk_in"),
    ).where(Appointment.org_id == org_id, Appointment.scheduled_at >= start_dt)

    stats_res = await db.execute(stats_query)
    stats_row = stats_res.first()

    total_period = stats_row.total or 0
    completed_period = stats_row.completed or 0
    no_show_period = stats_row.no_shows or 0
    voice_ai_period = stats_row.voice_ai or 0
    walkin_period = stats_row.walk_in or 0

    rev_query = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.org_id == org_id,
        Payment.status == "paid",
        Payment.received_at >= start_dt,
    )
    total_revenue = float(await db.scalar(rev_query) or 0)

    evaluated = completed_period + no_show_period
    no_show_rate = round((no_show_period / evaluated * 100), 1) if evaluated > 0 else 0.0
    completion_rate = round((completed_period / total_period * 100), 1) if total_period > 0 else 0.0

    pat_query = select(func.count(Patient.id)).where(Patient.org_id == org_id)
    total_patients_registered = (await db.execute(pat_query)).scalar() or 0

    daily_days = 6 if period == "week" else min(days_back - 1, 29)
    trends = []
    for day_i in range(daily_days, -1, -1):
        d = today - timedelta(days=day_i)
        d_start = datetime.combine(d, time.min, tzinfo=tz).astimezone(UTC)
        d_end = datetime.combine(d + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)

        t_res = await db.execute(
            select(
                func.count(Appointment.id),
                func.sum(cast(Appointment.status == "completed", Integer)),
                func.sum(cast(Appointment.status == "no_show", Integer)),
            ).where(
                Appointment.org_id == org_id,
                Appointment.scheduled_at >= d_start,
                Appointment.scheduled_at < d_end,
            )
        )
        t_row = t_res.first()
        trends.append(
            {
                "date": d.isoformat(),
                "day_label": d.strftime("%a") if period == "week" else d.strftime("%d %b"),
                "total": t_row[0] or 0,
                "completed": t_row[1] or 0,
                "no_show": t_row[2] or 0,
            }
        )

    doctor_res = await db.scalar(
        select(User.full_name)
        .where(
            User.org_id == org_id,
            User.role == "doctor",
            User.is_active.is_(True),
        )
        .order_by(User.created_at.asc())
        .limit(1)
    )

    return {
        "org_id": str(org_id),
        "clinic_name": clinic_org.name,
        "lead_doctor_name": doctor_res or "",
        "period": period,
        "total_appointments": total_period,
        "completed_count": completed_period,
        "completion_rate_pct": completion_rate,
        "no_show_rate_pct": no_show_rate,
        "slot_utilization_pct": 0.0,
        "total_patients_registered": total_patients_registered,
        "total_revenue": total_revenue,
        "upi_revenue": 0,
        "cash_revenue": 0,
        "source_breakdown": {
            "ai_voice": voice_ai_period,
            "walk_in": walkin_period,
            "manual": max(0, total_period - voice_ai_period - walkin_period),
        },
        "daily_trends": trends,
        "total_appointments_30d": total_period,
        "completed_count_30d": completed_period,
    }
