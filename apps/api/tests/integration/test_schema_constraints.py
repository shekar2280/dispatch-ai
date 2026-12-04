from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models.appointment import Appointment
from app.models.appointment_event import AppointmentEvent
from app.models.clinic_exception import ClinicException
from app.models.patient import Patient
from app.models.user import User


async def _expect_rejected(db, *objects):
    db.add_all(objects)
    with pytest.raises((IntegrityError, DBAPIError)):
        await db.commit()
    await db.rollback()


async def test_appointment_cannot_reference_another_clinics_patient(db, make_clinic):
    clinic_a = await make_clinic("Clinic A")
    clinic_b = await make_clinic("Clinic B")
    patient_b = Patient(org_id=clinic_b.org.id, phone="+919800000001", full_name="Asha Rao")
    db.add(patient_b)
    await db.commit()

    await _expect_rejected(
        db,
        Appointment(
            org_id=clinic_a.org.id,
            patient_id=patient_b.id,
            source="staff",
            status="booked",
            scheduled_at=datetime.now(UTC) + timedelta(days=1),
        ),
    )


async def test_appointment_event_requires_an_actor(db, make_clinic):
    clinic = await make_clinic()
    patient = Patient(org_id=clinic.org.id, phone="+919800000002", full_name="Vikram Iyer")
    db.add(patient)
    await db.flush()
    visit = Appointment(org_id=clinic.org.id, patient_id=patient.id, source="staff", scheduled_at=datetime.now(UTC))
    db.add(visit)
    await db.commit()

    await _expect_rejected(db, AppointmentEvent(org_id=clinic.org.id, appointment_id=visit.id, event_type="booked"))


async def test_unknown_appointment_status_is_rejected(db, make_clinic):
    clinic = await make_clinic()
    patient = Patient(org_id=clinic.org.id, phone="+919800000003", full_name="Meera Nair")
    db.add(patient)
    await db.commit()
    with pytest.raises(DBAPIError):
        await db.execute(
            text(
                "insert into appointments (org_id, patient_id, source, status, scheduled_at) "
                "values (:org, :patient, 'staff', 'in_consult', now())"
            ),
            {"org": clinic.org.id, "patient": patient.id},
        )
    await db.rollback()


async def test_weekly_hours_must_be_an_object(db, make_clinic):
    clinic = await make_clinic()
    with pytest.raises(IntegrityError):
        await db.execute(
            text("update organizations set weekly_hours = '[]'::jsonb where id = :id"), {"id": clinic.org.id}
        )
        await db.commit()
    await db.rollback()


async def test_closed_exception_cannot_carry_hours(db, make_clinic):
    clinic = await make_clinic()
    await _expect_rejected(
        db,
        ClinicException(
            org_id=clinic.org.id,
            starts_on=date.today(),
            ends_on=date.today(),
            is_closed=True,
            opens_at=time(9, 0),
            closes_at=time(12, 0),
        ),
    )


async def test_clinic_staff_must_have_org_and_role(db):
    user_id = uuid4()
    await db.execute(
        text("insert into auth.users (id, email) values (:id, :email)"),
        {"id": user_id, "email": f"{user_id}@example.com"},
    )
    await db.commit()
    await _expect_rejected(
        db, User(id=user_id, org_id=None, email=f"{user_id}@example.com", full_name="No Clinic", role=None)
    )


async def test_deleting_a_clinic_removes_all_of_its_data(db, make_clinic):
    clinic = await make_clinic()
    patient = Patient(org_id=clinic.org.id, phone="+919800000004", full_name="Kiran Das")
    db.add(patient)
    await db.flush()
    db.add(Appointment(org_id=clinic.org.id, patient_id=patient.id, source="walk_in", scheduled_at=datetime.now(UTC)))
    await db.commit()

    await db.execute(text("delete from organizations where id = :id"), {"id": clinic.org.id})
    await db.commit()
    for table in ("patients", "appointments", "users", "clinic_exceptions", "subscriptions"):
        remaining = await db.scalar(text(f"select count(*) from {table} where org_id = :id"), {"id": clinic.org.id})
        assert remaining == 0, table
