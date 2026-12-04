from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.appointment import Appointment
from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.user import User
from app.schemas.appointment import ClinicScheduledBookingRequest, ClinicWalkinBookingRequest
from app.services.appointments.booking import (
    book_clinic_scheduled_appointment,
    book_clinic_walkin_appointment,
    book_voice_appointment,
)


def _build_org(org_id, quota=1, slot_duration=15):
    org = MagicMock(spec=Organization)
    org.id = org_id
    org.timezone = "Asia/Kolkata"
    org.slot_minutes = slot_duration
    org.consultation_fee = 500.0
    org.patients_per_slot = quota
    return org


@pytest.mark.asyncio
async def test_walkin_queue_accuracy():
    org_id = uuid4()
    org = _build_org(org_id)

    patient = Patient(
        id=uuid4(),
        org_id=org_id,
        full_name="Ravi Teja",
        phone="+919876500001",
        dob=date(1990, 5, 20),
    )
    doctor = User(
        id=uuid4(),
        org_id=org_id,
        role="doctor",
        full_name="Dr. Sunita Rao",
    )

    db = AsyncMock()
    db.get.return_value = org

    req = ClinicWalkinBookingRequest(
        patient_name="Ravi Teja",
        patient_phone="+919876500001",
        doctor_id=doctor.id,
        notes="Severe migraine",
    )

    with (
        patch("app.services.appointments.booking.find_or_create_patient", new_callable=AsyncMock) as mock_find_patient,
        patch("app.services.appointments.booking.walk_in_block_reason", new=AsyncMock(return_value=None)),
    ):
        mock_find_patient.return_value = patient

        def _mock_add(instance):
            if hasattr(instance, "id") and instance.id is None:
                instance.id = uuid4()

        db.add = MagicMock(side_effect=_mock_add)
        db.flush = AsyncMock()
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        appt = await book_clinic_walkin_appointment(db, org_id, req)

        assert appt.source == "walk_in"
        assert appt.status == "arrived"
        assert appt.arrived_at is not None
        assert db.add.called
        created = [c[0][0] for c in db.add.call_args_list if isinstance(c[0][0], Appointment)][0]
        assert created.patient_id == patient.id
        assert created.doctor_id == doctor.id


@pytest.mark.asyncio
async def test_slot_collision_lock_rejects_second_concurrent_caller():
    tz = ZoneInfo("Asia/Kolkata")
    org_id = uuid4()
    org = _build_org(org_id, quota=1)
    target_dt = datetime.now(tz) + timedelta(days=2)
    target_dt = target_dt.replace(hour=10, minute=0, second=0, microsecond=0)

    patient1 = Patient(id=uuid4(), org_id=org_id, full_name="A One", phone="+919876500011")
    patient2 = Patient(id=uuid4(), org_id=org_id, full_name="B Two", phone="+919876500022")
    doctor = User(id=uuid4(), org_id=org_id, role="doctor", full_name="Dr. Sunita Rao")

    db = AsyncMock()
    db.get.return_value = org

    req1 = ClinicScheduledBookingRequest(
        patient_name="A One",
        patient_phone="+919876500011",
        doctor_id=doctor.id,
        scheduled_at=target_dt,
        notes="Checkup",
    )
    req2 = ClinicScheduledBookingRequest(
        patient_name="B Two",
        patient_phone="+919876500022",
        doctor_id=doctor.id,
        scheduled_at=target_dt,
        notes="Follow-up",
    )

    with (
        patch("app.services.appointments.booking.lock_and_verify_slot", new_callable=AsyncMock) as mock_lock,
        patch("app.services.appointments.booking.find_or_create_patient", new_callable=AsyncMock) as mock_find_patient,
    ):
        mock_find_patient.side_effect = [patient1, patient2]
        mock_lock.side_effect = [
            (True, "Available"),
            (False, "Slot is fully booked"),
        ]

        def _mock_add_appt(instance):
            if hasattr(instance, "id") and instance.id is None:
                instance.id = uuid4()
            if hasattr(instance, "created_at") and instance.created_at is None:
                instance.created_at = datetime.now(UTC)

        db.add = MagicMock(side_effect=_mock_add_appt)
        db.flush = AsyncMock()
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        resp1 = await book_clinic_scheduled_appointment(db, org_id, req1)
        assert resp1.status == "booked"

        with pytest.raises(HTTPException) as exc:
            await book_clinic_scheduled_appointment(db, org_id, req2)
        assert exc.value.status_code == 409
        assert "fully booked" in exc.value.detail


@pytest.mark.asyncio
async def test_voice_booking_attaches_to_call():
    org_id = uuid4()
    call_id = uuid4()
    org = _build_org(org_id)
    scheduled_at = datetime.now(UTC) + timedelta(days=1)

    patient = Patient(id=uuid4(), org_id=org_id, full_name="Voice Caller", phone="+919876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="+919876543210")

    db = AsyncMock()
    db.get.side_effect = lambda model, pk: org if model == Organization else (call if model == Call else None)

    with (
        patch("app.services.appointments.booking.lock_and_verify_slot", new_callable=AsyncMock) as mock_lock,
        patch("app.services.appointments.booking.find_or_create_patient", new_callable=AsyncMock) as mock_find_patient,
    ):
        mock_lock.return_value = (True, "Available")
        mock_find_patient.return_value = patient

        def _mock_add(instance):
            if hasattr(instance, "id") and instance.id is None:
                instance.id = uuid4()

        db.add = MagicMock(side_effect=_mock_add)
        db.flush = AsyncMock()
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        appt = await book_voice_appointment(
            db=db,
            org_id=org_id,
            caller_phone="+919876543210",
            patient_name="Voice Caller",
            scheduled_at=scheduled_at,
            call_id=call_id,
        )

        assert appt.source == "voice"
        assert appt.status == "booked"
        assert call.appointment_id == appt.id
        assert call.patient_id == patient.id
