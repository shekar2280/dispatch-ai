from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.models.appointment import Appointment
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.user import User
from app.services.appointments.queue import get_clinic_queue


@pytest.mark.asyncio
async def test_clinic_queue_ordering(db_session):
    org_id = uuid4()
    doctor_id = uuid4()
    p1_id = uuid4()
    p2_id = uuid4()

    org = Organization(id=org_id, name="Queue Clinic", timezone="UTC", currency_code="INR", country_code="IN")
    doc = User(id=doctor_id, org_id=org_id, email="doc@queue.com", full_name="Dr. Queue", role="doctor")
    p1 = Patient(id=p1_id, org_id=org_id, full_name="First Arrived", phone="+919876543221")
    p2 = Patient(id=p2_id, org_id=org_id, full_name="Second Arrived", phone="+919876543222")
    db_session.add_all([org, doc, p1, p2])
    await db_session.commit()

    now = datetime.now(UTC)
    appt1 = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=p1_id,
        doctor_id=doctor_id,
        scheduled_at=now,
        status="arrived",
        arrived_at=now - timedelta(minutes=10),
    )
    appt2 = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=p2_id,
        doctor_id=doctor_id,
        scheduled_at=now,
        status="arrived",
        arrived_at=now - timedelta(minutes=5),
    )
    appt_other = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=p1_id,
        doctor_id=doctor_id,
        scheduled_at=now,
        status="scheduled",
    )
    db_session.add_all([appt1, appt2, appt_other])
    await db_session.commit()

    queue = await get_clinic_queue(db_session, org_id, doctor_id)
    assert len(queue) == 2
    assert queue[0].id == appt1.id
    assert queue[1].id == appt2.id
