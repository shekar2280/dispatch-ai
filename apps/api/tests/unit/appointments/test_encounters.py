from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.user import User
from app.services.appointments.encounter import cancel, mark_arrived, mark_completed, mark_no_show


@pytest.mark.asyncio
async def test_appointment_lifecycle_state_transitions(db_session):
    org_id = uuid4()
    doctor_id = uuid4()
    patient_id = uuid4()
    appt_id = uuid4()

    org = Organization(
        id=org_id, name="Lifecycle Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    doc = User(id=doctor_id, org_id=org_id, email="doc@example.com", full_name="Dr. Life", role="doctor")
    pat = Patient(id=patient_id, org_id=org_id, full_name="Jane Doe", phone="+919876543211")
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=datetime.now(UTC),
        status="booked",
    )
    db_session.add_all([org, doc, pat, appt])
    await db_session.commit()

    arrived_appt = await mark_arrived(db_session, org_id, appt_id)
    assert arrived_appt.status == "arrived"
    assert arrived_appt.arrived_at is not None

    completed_appt = await mark_completed(db_session, org_id, appt_id)
    assert completed_appt.status == "completed"


@pytest.mark.asyncio
async def test_appointment_cancel_lifecycle(db_session):
    org_id = uuid4()
    doctor_id = uuid4()
    patient_id = uuid4()
    appt_id = uuid4()

    org = Organization(id=org_id, name="Cancel Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    doc = User(id=doctor_id, org_id=org_id, email="doc2@example.com", full_name="Dr. Life2", role="doctor")
    pat = Patient(id=patient_id, org_id=org_id, full_name="Bob Doe", phone="+919876543212")
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=datetime.now(UTC),
        status="booked",
    )
    db_session.add_all([org, doc, pat, appt])
    await db_session.commit()

    cancelled_appt = await cancel(db_session, org_id, appt_id, "Patient requested cancellation")
    assert cancelled_appt.status == "cancelled"


@pytest.mark.asyncio
async def test_appointment_no_show_lifecycle(db_session):
    org_id = uuid4()
    doctor_id = uuid4()
    patient_id = uuid4()
    appt_id = uuid4()

    org = Organization(id=org_id, name="NoShow Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    doc = User(id=doctor_id, org_id=org_id, email="doc3@example.com", full_name="Dr. Life3", role="doctor")
    pat = Patient(id=patient_id, org_id=org_id, full_name="Alice Doe", phone="+919876543213")
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=datetime.now(UTC),
        status="booked",
    )
    db_session.add_all([org, doc, pat, appt])
    await db_session.commit()

    no_show_appt = await mark_no_show(db_session, org_id, appt_id)
    assert no_show_appt.status == "no_show"


@pytest.mark.asyncio
async def test_reschedule_clears_arrived_at_on_rollover(db_session):
    from datetime import timedelta
    from unittest.mock import AsyncMock, patch

    from app.services.appointments import encounter

    org_id = uuid4()
    doctor_id = uuid4()
    patient_id = uuid4()
    appt_id = uuid4()
    now = datetime.now(UTC)

    org = Organization(
        id=org_id, name="Rollover Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    doc = User(id=doctor_id, org_id=org_id, email="doc_roll@example.com", full_name="Dr. Roll", role="doctor")
    pat = Patient(id=patient_id, org_id=org_id, full_name="Ravule Sharma", phone="+919876543215")
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=now - timedelta(hours=1),
        arrived_at=now - timedelta(minutes=30),
        status="arrived",
    )
    db_session.add_all([org, doc, pat, appt])
    await db_session.commit()

    new_dt = now + timedelta(days=1)
    with patch.object(encounter, "lock_and_verify_slot", AsyncMock(return_value=(True, "ok"))):
        updated = await encounter.reschedule(db_session, org_id, appt_id, new_dt)

    assert updated.status == "booked"
    assert updated.arrived_at is None
