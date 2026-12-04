from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_tenant_org, get_current_user
from app.models.user import User
from app.schemas.patient import PatientCreate, PatientResponse, PatientUpdate
from app.services.patients.patient import (
    create_patient,
    get_all_patients,
    get_all_patients_for_phone,
    get_patient_by_id,
    update_patient,
)

router = APIRouter()


def _serialize_patient(patient, current_user: User) -> PatientResponse:
    res = PatientResponse.model_validate(patient)
    if current_user.role != "doctor" and not current_user.is_platform_admin:
        res.notes = None
    return res


@router.get("/lookup", response_model=PatientResponse)
async def lookup_patient(
    phone_number: str,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patients = await get_all_patients_for_phone(db, org_id, phone_number)
    if not patients:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found in database",
        )
    if len(patients) > 1:
        raise HTTPException(status_code=409, detail="Multiple patients share this phone. Select a verified patient ID.")
    return _serialize_patient(patients[0], current_user)


@router.get("/", response_model=list[PatientResponse])
async def list_patients(
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patients = await get_all_patients(db, org_id)
    return [_serialize_patient(p, current_user) for p in patients]


@router.get("/{patient_id}", response_model=PatientResponse)
async def get_patient(
    patient_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    patient = await get_patient_by_id(db, patient_id, org_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found",
        )
    return _serialize_patient(patient, current_user)


@router.post("/", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def register_patient(
    patient_in: PatientCreate,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing_profiles = await get_all_patients_for_phone(db, org_id, patient_in.phone)
    if any(p.full_name.strip().casefold() == patient_in.full_name.strip().casefold() for p in existing_profiles):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This patient profile already exists under the phone number",
        )
    created = await create_patient(db, patient_in, org_id)
    return _serialize_patient(created, current_user)


@router.put("/{patient_id}", response_model=PatientResponse)
async def update_patient_record(
    patient_id: UUID,
    patient_in: PatientUpdate,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if patient_in.notes is not None and current_user.role != "doctor" and not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a clinician may edit patient clinical notes",
        )
    updated = await update_patient(db, patient_id, patient_in, org_id)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found for update",
        )
    return _serialize_patient(updated, current_user)
