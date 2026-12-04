from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.models.appointment import Appointment
from app.models.patient import Patient
from app.services.voice.handlers.clinic_tool_handler import _find_existing_appointments


async def test_find_existing_appointments_shared_phone(make_clinic, db):
    clinic = await make_clinic(timezone="Asia/Kolkata")
    phone = f"+9198{uuid4().int % 10**8:08d}"

    rohan = Patient(org_id=clinic.org.id, phone=phone, full_name="Rohan Joshi")
    priya = Patient(org_id=clinic.org.id, phone=phone, full_name="Priya Joshi")
    db.add_all([rohan, priya])
    await db.flush()

    tomorrow_10am_utc = (datetime.now(UTC) + timedelta(days=1)).replace(hour=4, minute=30, second=0, microsecond=0)
    appt = Appointment(
        org_id=clinic.org.id,
        patient_id=rohan.id,
        doctor_id=clinic.doctor.id,
        source="voice",
        status="booked",
        scheduled_at=tomorrow_10am_utc,
        chief_complaint="General Consultation",
    )
    db.add(appt)
    await db.commit()

    found = await _find_existing_appointments(
        {"first_name": "Rohan", "last_name": "Joshy"},
        db,
        clinic.org.id,
        clinic.org,
        phone,
        None,
    )
    assert found["status"] == "found"
    assert found["patient_name"] == "Rohan Joshi"
    assert found["slot_time"] == "10:00 AM"
    assert found["more_count"] == 0

    priya_res = await _find_existing_appointments(
        {"first_name": "Priya", "last_name": "Joshi"},
        db,
        clinic.org.id,
        clinic.org,
        phone,
        None,
    )
    assert priya_res == {"status": "none"}

    unknown_res = await _find_existing_appointments(
        {"first_name": "Amit", "last_name": "Verma"},
        db,
        clinic.org.id,
        clinic.org,
        phone,
        None,
    )
    assert unknown_res == {"status": "none"}

    rohan_dup = Patient(org_id=clinic.org.id, phone=phone, full_name="Rohan Joshee")
    db.add(rohan_dup)
    await db.commit()

    ambiguous_res = await _find_existing_appointments(
        {"first_name": "Rohan", "last_name": "Joshy"},
        db,
        clinic.org.id,
        clinic.org,
        phone,
        None,
    )
    assert ambiguous_res == {"status": "none"}
