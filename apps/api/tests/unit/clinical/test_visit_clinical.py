from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.user import User


@pytest.mark.asyncio
async def test_update_appointment_clinical(db_session):
    org_id = uuid4()
    doctor_id = uuid4()
    patient_id = uuid4()
    appt_id = uuid4()

    org = Organization(id=org_id, name="Test Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    doc = User(id=doctor_id, org_id=org_id, email="doc@test.com", full_name="Dr. Smith", role="doctor")
    pat = Patient(id=patient_id, org_id=org_id, full_name="John Doe", phone="+919876543210")
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=datetime.now(UTC),
        status="arrived",
    )
    db_session.add_all([org, doc, pat, appt])
    await db_session.commit()

    appt.vitals = {"bp_systolic": 120, "bp_diastolic": 80}
    appt.prescription = [{"medicine_name": "Paracetamol", "dosage": "500mg"}]
    appt.notes = "Patient recovering well"
    await db_session.commit()
    await db_session.refresh(appt)

    assert appt.vitals["bp_systolic"] == 120
    assert len(appt.prescription) == 1
    assert appt.notes == "Patient recovering well"
