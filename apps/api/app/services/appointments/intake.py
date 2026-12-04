from datetime import date

from fastapi import HTTPException


def validate_intake(patient, request, today: date):
    requested_name = getattr(request, "patient_name", None)
    if requested_name is not None:
        normalized_name = " ".join(requested_name.split())
        if not normalized_name:
            raise HTTPException(422, "Enter the patient's name before proceeding")
        patient.full_name = normalized_name

    phone = getattr(request, "patient_phone", None) or patient.phone
    if not phone or not phone.strip():
        raise HTTPException(422, "A valid contact phone number is required")
    patient.phone = phone.strip()

    requested_dob = getattr(request, "dob", None)
    if requested_dob:
        if requested_dob > today or (today.year - requested_dob.year) > 130:
            raise HTTPException(422, "Enter a valid date of birth")
        patient.dob = requested_dob

    gender = getattr(request, "gender", None)
    if gender and str(gender).strip():
        patient.gender = str(gender).strip()

    notes = getattr(request, "notes", None)
    if notes and str(notes).strip():
        patient.notes = str(notes).strip()
