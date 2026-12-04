from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_tenant_org, get_current_user, require_clinic_administrator
from app.models.user import User
from app.schemas.appointment import (
    ClinicClinicalUpdate,
    ClinicPatientNoteRequest,
    ClinicPaymentUpdate,
)
from app.services.appointments.encounter import get_called_in, set_called_in
from app.services.billing.payment import (
    collect_appointment_fee,
    get_clinic_revenue_data,
    list_visit_payment_receipts_service,
)
from app.services.billing.reconciliation import get_daily_cash_reconciliation
from app.services.clinic.dashboard import (
    get_clinic_analytics_data,
    get_clinic_live_dashboard,
    get_clinic_patients_service,
)
from app.services.patients.notes import save_patient_ehr_note_service, update_clinic_doctor_notes

router = APIRouter()

CLINICAL_RESPONSE_FIELDS = {
    "doctor_notes",
    "diagnosis",
    "notes",
    "previous_visits",
    "note_entries",
}


def _redact_clinical(value):
    if isinstance(value, list):
        return [_redact_clinical(item) for item in value]
    if isinstance(value, dict):
        return {key: _redact_clinical(item) for key, item in value.items() if key not in CLINICAL_RESPONSE_FIELDS}
    return value


class CalledInRequest(BaseModel):
    appointment_id: UUID | None = None


def _called_in_payload(appt) -> dict:
    return {
        "appointment_id": str(appt.id) if appt else None,
        "called_in_at": appt.called_in_at.isoformat() if appt and appt.called_in_at else None,
    }


@router.get("/called-in")
async def get_called_in_patient(
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    return _called_in_payload(await get_called_in(db, org_id))


@router.put("/called-in")
async def put_called_in_patient(
    req: CalledInRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role not in {"doctor", "receptionist"} and not current_user.is_platform_admin:
        raise HTTPException(status_code=403, detail="Not allowed to change who is in the room")
    return _called_in_payload(await set_called_in(db, org_id, req.appointment_id, actor_user_id=current_user.id))


@router.get("/{appointment_id}/payments")
async def list_visit_payments(
    appointment_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    return await list_visit_payment_receipts_service(db, org_id, appointment_id)


@router.get("/dashboard/live")
async def get_live_dashboard(
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = await get_clinic_live_dashboard(db, org_id)
    is_clinician = current_user.role == "doctor" or bool(current_user.is_platform_admin)
    return data if is_clinician else _redact_clinical(data)


@router.patch("/{appointment_id}/notes")
async def update_doctor_notes(
    appointment_id: UUID,
    req: ClinicClinicalUpdate,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Only a clinician may edit clinical notes")
    notes_value = req.doctor_notes if req.doctor_notes is not None else req.notes
    return await update_clinic_doctor_notes(
        db=db,
        org_id=org_id,
        appointment_id=appointment_id,
        notes=notes_value,
        bill_items=req.bill_items,
    )


@router.get("/patients")
async def list_clinic_patients(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    search: str = Query("", max_length=120),
    patient_id: UUID | None = None,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    is_clinician = current_user.role == "doctor"
    data = await get_clinic_patients_service(
        db,
        org_id,
        limit,
        offset,
        search,
        patient_id,
        include_clinical_search=is_clinician,
    )
    return data if is_clinician else _redact_clinical(data)


@router.post("/patients/{patient_id}/notes")
async def save_patient_note(
    patient_id: UUID,
    req: ClinicPatientNoteRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Only a clinician may edit clinical notes")
    if not req.note or not req.note.strip():
        raise HTTPException(status_code=422, detail="Note content is required")
    return await save_patient_ehr_note_service(
        db,
        org_id,
        patient_id,
        req.note,
        author_id=current_user.id,
        author_name=current_user.full_name,
    )


@router.get("/analytics/data")
@router.get("/analytics")
async def get_analytics(
    period: str = "month",
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    return await get_clinic_analytics_data(db, org_id, period)


@router.get("/revenue/data")
@router.get("/revenue")
async def get_revenue(
    period: str = "today",
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    return await get_clinic_revenue_data(db, org_id, period)


@router.get("/billing/daily-reconciliation")
async def get_billing_daily_reconciliation(
    target_date: date = Query(..., description="Date in YYYY-MM-DD"),
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    return await get_daily_cash_reconciliation(db, org_id, target_date)


@router.patch("/{appointment_id}/collect-fee")
async def collect_visit_fee(
    appointment_id: UUID,
    req: ClinicPaymentUpdate,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await collect_appointment_fee(
        db=db,
        appointment_id=appointment_id,
        req=req,
        org_id=org_id,
        received_by_id=current_user.id,
    )
