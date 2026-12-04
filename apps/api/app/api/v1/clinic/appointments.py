from datetime import UTC, date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.clinic.dashboard import router as dashboard_router
from app.core.clinic_config import in_clinic_timezone, require_clinic_timezone
from app.core.database import get_db
from app.core.security import get_current_tenant_org, get_current_user, require_clinic_administrator
from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.user import User
from app.schemas.appointment import (
    AppointmentResponse,
    ClinicArriveRequest,
    ClinicRescheduleRequest,
    ClinicScheduledBookingRequest,
    ClinicWalkinBookingRequest,
)
from app.services.appointments.booking import (
    book_clinic_scheduled_appointment,
    book_clinic_walkin_appointment,
)
from app.services.appointments.encounter import (
    cancel,
    get_clinic_appointment,
    mark_arrived,
    mark_completed,
    mark_no_show,
    reschedule,
)
from app.services.appointments.queue import get_clinic_queue
from app.services.appointments.schedule import get_slots
from app.services.appointments.serializers import (
    build_appointment_list_response,
    build_single_appointment_response,
)


def _is_doctor(user: User) -> bool:
    return user.role == "doctor" or bool(user.is_platform_admin)


router = APIRouter()
router.include_router(dashboard_router)


@router.get("/slots")
async def get_daily_slots(
    target_date: date | None = Query(None),
    doctor_id: UUID | None = Query(None),
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Clinic not found.")
    tz = ZoneInfo(require_clinic_timezone(org))
    resolved_date = target_date or datetime.now(tz).date()
    return await get_slots(db, org, resolved_date, doctor_id=doctor_id)


@router.post("/book", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
async def create_scheduled_booking(
    req: ClinicScheduledBookingRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await book_clinic_scheduled_appointment(db, org_id, req, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.post("/walkin", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
async def create_walkin_booking(
    req: ClinicWalkinBookingRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await book_clinic_walkin_appointment(db, org_id, req, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.get("/queue", response_model=list[AppointmentResponse])
async def list_active_queue(
    doctor_id: UUID | None = None,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    queue = await get_clinic_queue(db, org_id, doctor_id)
    return await build_appointment_list_response(db, queue, org_id, current_user=current_user)


@router.get("", response_model=list[AppointmentResponse])
async def list_appointments(
    target_date: date | None = Query(None),
    patient_id: UUID | None = None,
    doctor_id: UUID | None = None,
    status_filter: str | None = Query(None, alias="status"),
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(Appointment).where(Appointment.org_id == org_id)

    if target_date:
        org = await db.get(Organization, org_id)
        tz_str = require_clinic_timezone(org)
        tz = ZoneInfo(tz_str)
        day_start_utc = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(UTC)
        day_end_utc = datetime.combine(target_date, time.max, tzinfo=tz).astimezone(UTC)
        query = query.where(Appointment.scheduled_at >= day_start_utc, Appointment.scheduled_at <= day_end_utc)

    if patient_id:
        query = query.where(Appointment.patient_id == patient_id)
    if doctor_id:
        query = query.where(Appointment.doctor_id == doctor_id)
    if status_filter:
        query = query.where(Appointment.status == status_filter)

    query = query.order_by(Appointment.scheduled_at.asc())
    res = await db.execute(query)
    appointments = list(res.scalars().all())
    return await build_appointment_list_response(db, appointments, org_id, current_user=current_user)


@router.get("/doctors")
async def list_clinic_doctors(
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    query = select(User).where(
        User.org_id == org_id,
        User.role == "doctor",
        User.is_active.is_(True),
    )
    res = await db.execute(query)
    users = res.scalars().all()
    return [{"id": str(u.id), "name": u.full_name or "Doctor"} for u in users]


@router.get("/arrival-options")
async def arrival_options(
    target_date: date,
    doctor_id: UUID | None = None,
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Clinic not found.")
    slot_data = await get_slots(db, org, target_date, doctor_id=doctor_id)
    available = [s["time"] for s in slot_data.get("slots", []) if s.get("available")]
    return {"available_slots": available, "is_open": slot_data.get("is_open", True)}


@router.get("/billing", response_model=list[AppointmentResponse])
async def list_billing_visits(
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = (
        select(Appointment)
        .where(
            Appointment.org_id == org_id,
            Appointment.status.in_(["completed", "arrived"]),
        )
        .order_by(Appointment.scheduled_at.desc())
    )
    res = await db.execute(query)
    appointments = list(res.scalars().all())
    return await build_appointment_list_response(db, appointments, org_id, current_user=current_user)


@router.get("/patient-lookup")
async def patient_lookup(
    phone: str = Query(..., min_length=1),
    name: str = Query(default=""),
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    clean_phone = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
    query = select(Patient).where(Patient.org_id == org_id)
    if clean_phone:
        query = query.where(Patient.phone.contains(clean_phone))
    res = await db.execute(query)
    patients = res.scalars().all()
    if name.strip():
        clean_name = name.strip().lower()
        patients = [p for p in patients if clean_name in (p.full_name or "").lower()]
    return [
        {
            "id": str(p.id),
            "name": p.full_name,
            "phone": p.phone,
            "dob": p.dob.isoformat() if p.dob else None,
            "gender": p.gender,
        }
        for p in patients
    ]


class BulkRescheduleItem(BaseModel):
    appointment_id: UUID
    scheduled_at: datetime
    doctor_id: UUID | None = None


class BulkRescheduleRequest(BaseModel):
    items: list[BulkRescheduleItem] | None = None
    appointment_ids: list[UUID] | None = None
    scheduled_at: datetime | None = None
    doctor_id: UUID | None = None
    preserve_time_of_day: bool = False


class BulkNoShowRequest(BaseModel):
    appointment_ids: list[UUID]


class BulkCancelRequest(BaseModel):
    appointment_ids: list[UUID]
    reason: str | None = None


class BulkResultItem(BaseModel):
    appointment_id: UUID
    ok: bool
    error: str | None = None


class BulkResultResponse(BaseModel):
    succeeded: int
    failed: int
    results: list[BulkResultItem]


@router.post("/bulk/reschedule", response_model=BulkResultResponse)
async def bulk_reschedule_route(
    req: BulkRescheduleRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    results: list[BulkResultItem] = []
    org = await db.get(Organization, org_id)
    tz = ZoneInfo(require_clinic_timezone(org))

    plan: list[tuple[UUID, datetime, UUID | None]] = []
    if req.items:
        for it in req.items:
            plan.append((it.appointment_id, it.scheduled_at, it.doctor_id or req.doctor_id))
    elif req.appointment_ids and req.scheduled_at:
        base_dt = in_clinic_timezone(org, req.scheduled_at)
        for appt_id in req.appointment_ids:
            target_dt = base_dt
            if req.preserve_time_of_day:
                try:
                    existing = await get_clinic_appointment(db, org_id, appt_id)
                    prev_local = existing.scheduled_at.astimezone(tz)
                    new_date_local = base_dt.astimezone(tz).date()
                    target_dt = datetime.combine(new_date_local, prev_local.timetz()).astimezone(UTC)
                except Exception:
                    pass
            plan.append((appt_id, target_dt, req.doctor_id))
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either `items` or `appointment_ids` + `scheduled_at`.",
        )

    for appt_id, target_dt, doctor_id in plan:
        try:
            single_req = ClinicRescheduleRequest(scheduled_at=target_dt, doctor_id=doctor_id)
            await reschedule(db, org_id, appt_id, single_req, actor_user_id=current_user.id)
            results.append(BulkResultItem(appointment_id=appt_id, ok=True))
        except HTTPException as exc:
            results.append(BulkResultItem(appointment_id=appt_id, ok=False, error=str(exc.detail)))
        except Exception as exc:
            results.append(BulkResultItem(appointment_id=appt_id, ok=False, error=str(exc)))

    return BulkResultResponse(
        succeeded=sum(1 for r in results if r.ok),
        failed=sum(1 for r in results if not r.ok),
        results=results,
    )


@router.post("/bulk/no-show", response_model=BulkResultResponse)
async def bulk_no_show_route(
    req: BulkNoShowRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    results: list[BulkResultItem] = []
    for appt_id in req.appointment_ids:
        try:
            await mark_no_show(db, org_id, appt_id, actor_user_id=current_user.id)
            results.append(BulkResultItem(appointment_id=appt_id, ok=True))
        except HTTPException as exc:
            results.append(BulkResultItem(appointment_id=appt_id, ok=False, error=str(exc.detail)))
        except Exception as exc:
            results.append(BulkResultItem(appointment_id=appt_id, ok=False, error=str(exc)))
    return BulkResultResponse(
        succeeded=sum(1 for r in results if r.ok),
        failed=sum(1 for r in results if not r.ok),
        results=results,
    )


@router.post("/bulk/cancel", response_model=BulkResultResponse)
async def bulk_cancel_route(
    req: BulkCancelRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    results: list[BulkResultItem] = []
    reason = (req.reason or "").strip()
    for appt_id in req.appointment_ids:
        try:
            await cancel(db, org_id, appt_id, reason=reason, actor_user_id=current_user.id)
            results.append(BulkResultItem(appointment_id=appt_id, ok=True))
        except HTTPException as exc:
            results.append(BulkResultItem(appointment_id=appt_id, ok=False, error=str(exc.detail)))
        except Exception as exc:
            results.append(BulkResultItem(appointment_id=appt_id, ok=False, error=str(exc)))
    return BulkResultResponse(
        succeeded=sum(1 for r in results if r.ok),
        failed=sum(1 for r in results if not r.ok),
        results=results,
    )


@router.get("/leave-collisions")
async def leave_collisions(
    start_date: date = Query(...),
    end_date: date = Query(...),
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date must be on or after start_date")
    if (end_date - start_date).days > 366:
        raise HTTPException(status_code=422, detail="Date range is limited to one year")
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Clinic not found.")
    from app.services.appointments.schedule import count_active_appointments_between

    return {"count": await count_active_appointments_between(db, org, start_date, end_date)}


@router.get("/{appointment_id}", response_model=AppointmentResponse)
async def get_appointment_detail(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await get_clinic_appointment(db, org_id, appointment_id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.post("/{appointment_id}/arrive", response_model=AppointmentResponse)
async def mark_appointment_arrived_route(
    appointment_id: UUID,
    req: ClinicArriveRequest | None = Body(default=None),
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await mark_arrived(db, org_id, appointment_id, actor_user_id=current_user.id, req=req)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.post("/{appointment_id}/complete", response_model=AppointmentResponse)
async def mark_appointment_completed_route(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await mark_completed(db, org_id, appointment_id, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.post("/{appointment_id}/requeue", response_model=AppointmentResponse)
async def requeue_appointment_route(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.appointments.encounter import requeue

    appt = await requeue(db, org_id, appointment_id, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


class CancelAppointmentRequest(BaseModel):
    reason: str | None = None


@router.post("/{appointment_id}/cancel", response_model=AppointmentResponse)
async def cancel_appointment_route(
    appointment_id: UUID,
    req: CancelAppointmentRequest | None = None,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    reason = (req.reason if req else "") or ""
    appt = await cancel(db, org_id, appointment_id, reason=reason, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.post("/{appointment_id}/no-show", response_model=AppointmentResponse)
async def mark_appointment_no_show_route(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await mark_no_show(db, org_id, appointment_id, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.patch("/{appointment_id}/reschedule", response_model=AppointmentResponse)
@router.post("/{appointment_id}/reschedule", response_model=AppointmentResponse)
async def reschedule_appointment_route(
    appointment_id: UUID,
    req: ClinicRescheduleRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    appt = await reschedule(db, org_id, appointment_id, req, actor_user_id=current_user.id)
    return await build_single_appointment_response(db, appt, org_id, current_user=current_user)


@router.get("/{appointment_id}/events")
async def list_appointment_events(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.appointment_event import AppointmentEvent

    appt = await get_clinic_appointment(db, org_id, appointment_id)
    res = await db.execute(
        select(AppointmentEvent, User.full_name)
        .outerjoin(User, AppointmentEvent.actor_user_id == User.id)
        .where(AppointmentEvent.appointment_id == appt.id)
        .order_by(AppointmentEvent.created_at.asc())
    )
    rows = list(res.all())
    can_see_detail = _is_doctor(current_user)
    return [
        {
            "id": str(event.id),
            "event_type": event.event_type,
            "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
            "actor_user_name": actor_name,
            "actor_call_id": str(event.actor_call_id) if event.actor_call_id else None,
            "reason": event.reason if can_see_detail else None,
            "metadata": (event.metadata_json or {}) if can_see_detail else {},
            "created_at": event.created_at.isoformat() if event.created_at else None,
            "actor_label": (
                actor_name if event.actor_user_id else ("Voice agent" if event.actor_call_id else "System")
            ),
        }
        for event, actor_name in rows
    ]


@router.get("/{appointment_id}/receipt/pdf")
async def download_receipt_pdf(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    from app.models.payment import Payment
    from app.services.billing.receipt_pdf import generate_receipt_pdf

    appt = await get_clinic_appointment(db, org_id, appointment_id)
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Clinic not found.")
    patient = await db.get(Patient, appt.patient_id) if appt.patient_id else None
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found.")
    doctor = await db.get(User, appt.doctor_id) if appt.doctor_id else None
    receipts = list(
        (
            await db.scalars(
                select(Payment)
                .where(Payment.org_id == org_id, Payment.appointment_id == appt.id)
                .order_by(Payment.created_at.asc())
            )
        ).all()
    )
    currency_symbols = {"INR": "Rs.", "USD": "$", "EUR": "EUR ", "GBP": "GBP "}
    symbol = currency_symbols.get((org.currency_code or "INR").upper(), f"{org.currency_code or 'INR'} ")
    pdf_bytes = generate_receipt_pdf(
        org,
        appt,
        patient,
        doctor,
        receipts,
        bill_items=appt.bill_items,
        currency_symbol=symbol,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="receipt-{str(appointment_id)[:8]}.pdf"'},
    )
