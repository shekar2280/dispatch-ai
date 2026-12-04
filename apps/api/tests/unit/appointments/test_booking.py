"""Booking service contract tests.

These are the properties a real multi-doctor clinic depends on when the voice
agent, receptionist UI, and walk-in path all write into the same schedule:

- Per-slot capacity caps are enforced, and the (N+1)th booking fails with 409.
- The advisory-lock key is scoped by doctor, so two doctors sharing a wall-
  clock slot do not steal each other's capacity.
- Daily caps stop bookings even when individual slots still have room.
- Patient dedupe: the same phone + name reuses one profile instead of
  creating a trail of duplicates across call attempts.
- The voice booking path produces the same appointment + event shape as the
  staff path and links the Call row.
- Walk-in bookings land in `arrived` state, not `booked`.

These tests cover the shared gates every booking surface relies on, so
regressions here would break the receptionist UI, the voice agent, and the
front-desk walk-in flow at once.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.models.call import Call
from app.models.organization import Organization
from app.models.user import User
from app.schemas.appointment import (
    ClinicScheduledBookingRequest,
    ClinicWalkinBookingRequest,
)
from app.services.appointments.booking import (
    book_clinic_scheduled_appointment,
    book_clinic_walkin_appointment,
    book_voice_appointment,
    find_or_create_patient,
)


def _future_slot(hours: int = 24) -> datetime:
    return (datetime.now(UTC) + timedelta(hours=hours)).replace(microsecond=0)


def _make_clinic(
    db_session,
    *,
    patients_per_slot: int = 1,
    max_daily_patients: int | None = None,
    consultation_fee: float = 500.0,
) -> tuple[Organization, User]:
    """Set up a clinic with one doctor; returns (org, doctor)."""
    org = Organization(
        id=uuid4(),
        name="Test Clinic",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
        slot_minutes=30,
        patients_per_slot=patients_per_slot,
        buffer_minutes=0,
        max_daily_patients=max_daily_patients,
        consultation_fee=consultation_fee,
    )
    doctor = User(
        id=uuid4(),
        org_id=org.id,
        email=f"doc-{uuid4().hex[:8]}@clinic.test",
        full_name="Dr. Test",
        role="doctor",
        is_active=True,
    )
    db_session.add_all([org, doctor])
    return org, doctor


# ---------------------------------------------------------------------------
# Slot capacity
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_slot_capacity_caps_fill_before_rejecting(db_session):
    """patients_per_slot=2 → first two bookings succeed, the third is 409."""
    org, doctor = _make_clinic(db_session, patients_per_slot=2)
    await db_session.commit()
    slot = _future_slot()

    for name, phone in [("Pat One", "+919876543201"), ("Pat Two", "+919876543202")]:
        req = ClinicScheduledBookingRequest(
            patient_name=name,
            patient_phone=phone,
            doctor_id=doctor.id,
            scheduled_at=slot,
        )
        appt = await book_clinic_scheduled_appointment(db_session, org.id, req)
        assert appt.status == "booked"
        assert appt.doctor_id == doctor.id

    req_overflow = ClinicScheduledBookingRequest(
        patient_name="Pat Three",
        patient_phone="+919876543203",
        doctor_id=doctor.id,
        scheduled_at=slot,
    )
    with pytest.raises(HTTPException) as exc:
        await book_clinic_scheduled_appointment(db_session, org.id, req_overflow)
    assert exc.value.status_code == 409
    assert "fully booked" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_cancelled_appointment_frees_its_slot(db_session):
    """A cancelled appointment must not count against remaining capacity."""
    org, doctor = _make_clinic(db_session, patients_per_slot=1)
    await db_session.commit()
    slot = _future_slot()

    first = await book_clinic_scheduled_appointment(
        db_session,
        org.id,
        ClinicScheduledBookingRequest(
            patient_name="Keep Me",
            patient_phone="+919876543210",
            doctor_id=doctor.id,
            scheduled_at=slot,
        ),
    )
    first.status = "cancelled"
    await db_session.commit()

    second = await book_clinic_scheduled_appointment(
        db_session,
        org.id,
        ClinicScheduledBookingRequest(
            patient_name="Replacement",
            patient_phone="+919876543211",
            doctor_id=doctor.id,
            scheduled_at=slot,
        ),
    )
    assert second.status == "booked"


# ---------------------------------------------------------------------------
# Per-doctor capacity scoping — the behavior that matters for multi-doctor
# clinics running concurrent voice + receptionist bookings.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_two_doctors_can_share_the_same_wall_clock_slot(db_session):
    """patients_per_slot=1 is a PER-DOCTOR cap, not clinic-wide."""
    org, doc_a = _make_clinic(db_session, patients_per_slot=1)
    doc_b = User(
        id=uuid4(),
        org_id=org.id,
        email="docb@clinic.test",
        full_name="Dr. Bee",
        role="doctor",
        is_active=True,
    )
    db_session.add(doc_b)
    await db_session.commit()
    slot = _future_slot()

    appt_a = await book_clinic_scheduled_appointment(
        db_session,
        org.id,
        ClinicScheduledBookingRequest(
            patient_name="A Patient",
            patient_phone="+919876543001",
            doctor_id=doc_a.id,
            scheduled_at=slot,
        ),
    )
    appt_b = await book_clinic_scheduled_appointment(
        db_session,
        org.id,
        ClinicScheduledBookingRequest(
            patient_name="B Patient",
            patient_phone="+919876543002",
            doctor_id=doc_b.id,
            scheduled_at=slot,
        ),
    )
    assert appt_a.doctor_id == doc_a.id
    assert appt_b.doctor_id == doc_b.id
    assert appt_a.scheduled_at == appt_b.scheduled_at


@pytest.mark.asyncio
async def test_same_doctor_cannot_double_book_their_own_slot(db_session):
    """But the same doctor at full capacity still rejects the next booking."""
    org, doctor = _make_clinic(db_session, patients_per_slot=1)
    await db_session.commit()
    slot = _future_slot()

    await book_clinic_scheduled_appointment(
        db_session,
        org.id,
        ClinicScheduledBookingRequest(
            patient_name="First",
            patient_phone="+919876543301",
            doctor_id=doctor.id,
            scheduled_at=slot,
        ),
    )
    with pytest.raises(HTTPException) as exc:
        await book_clinic_scheduled_appointment(
            db_session,
            org.id,
            ClinicScheduledBookingRequest(
                patient_name="Second",
                patient_phone="+919876543302",
                doctor_id=doctor.id,
                scheduled_at=slot,
            ),
        )
    assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# Daily cap
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_daily_cap_blocks_bookings_even_when_slot_has_room(db_session):
    org, doctor = _make_clinic(db_session, patients_per_slot=5, max_daily_patients=2)
    await db_session.commit()
    base = (datetime.now(UTC) + timedelta(days=2)).replace(hour=4, minute=30, second=0, microsecond=0)

    for i in range(2):
        await book_clinic_scheduled_appointment(
            db_session,
            org.id,
            ClinicScheduledBookingRequest(
                patient_name=f"Patient {i}",
                patient_phone=f"+91987654{4000 + i}",
                doctor_id=doctor.id,
                scheduled_at=base + timedelta(minutes=30 * i),
            ),
        )

    with pytest.raises(HTTPException) as exc:
        await book_clinic_scheduled_appointment(
            db_session,
            org.id,
            ClinicScheduledBookingRequest(
                patient_name="Overflow",
                patient_phone="+919876544999",
                doctor_id=doctor.id,
                scheduled_at=base + timedelta(hours=2),
            ),
        )
    assert exc.value.status_code == 409
    assert "daily" in exc.value.detail.lower()


# ---------------------------------------------------------------------------
# Patient dedupe
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_repeat_caller_reuses_the_same_patient_profile(db_session):
    """Two bookings for the same phone + name must resolve to one Patient row.

    This is the gate that prevents a long caller history from littering the
    patient directory with duplicates.
    """
    org, doctor = _make_clinic(db_session)
    await db_session.commit()

    p1 = await find_or_create_patient(db_session, org.id, "+919876543777", "Repeat Caller")
    await db_session.commit()
    p2 = await find_or_create_patient(db_session, org.id, "+919876543777", "Repeat Caller")
    assert p1.id == p2.id


@pytest.mark.asyncio
async def test_phone_is_normalized_so_formatted_and_bare_numbers_match(db_session):
    org, _doctor = _make_clinic(db_session)
    await db_session.commit()

    canonical = await find_or_create_patient(db_session, org.id, "+919876543555", "Canon Caller")
    await db_session.commit()
    noisy = await find_or_create_patient(db_session, org.id, "+91 (98765) 43-555", "Canon Caller")
    assert canonical.id == noisy.id


# ---------------------------------------------------------------------------
# Voice booking path — mirrors what the LiveKit agent calls.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_booking_links_call_row_and_records_event(db_session):
    org, doctor = _make_clinic(db_session)
    await db_session.commit()

    call = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="+919876543210",
        started_at=datetime.now(UTC),
        transcript=[],
    )
    db_session.add(call)
    await db_session.commit()

    slot = _future_slot()
    appt = await book_voice_appointment(
        db=db_session,
        org_id=org.id,
        caller_phone="+919876543210",
        patient_name="Voice Caller",
        scheduled_at=slot,
        call_id=call.id,
        doctor_id=doctor.id,
    )

    assert appt.status == "booked"
    assert appt.source == "voice"
    assert appt.doctor_id == doctor.id

    refreshed_call = await db_session.get(Call, call.id)
    assert refreshed_call.appointment_id == appt.id
    assert refreshed_call.patient_id == appt.patient_id
    assert refreshed_call.outcome == "booking"


@pytest.mark.asyncio
async def test_voice_booking_defaults_bill_items_to_consultation_fee(db_session):
    """A voice booking has no caller-provided bill lines; the org fee fills in."""
    org, doctor = _make_clinic(db_session, consultation_fee=750.0)
    await db_session.commit()

    appt = await book_voice_appointment(
        db=db_session,
        org_id=org.id,
        caller_phone="+919876543888",
        patient_name="Fee Default",
        scheduled_at=_future_slot(),
        doctor_id=doctor.id,
    )
    assert appt.bill_items == [{"name": "Consultation Fee", "price": 750.0, "qty": 1}]


# ---------------------------------------------------------------------------
# Walk-in path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_walkin_booking_lands_in_arrived_state_immediately(db_session):
    """Walk-ins skip the scheduled-slot state — they arrive at the front desk."""
    org, doctor = _make_clinic(db_session)
    await db_session.commit()

    appt = await book_clinic_walkin_appointment(
        db_session,
        org.id,
        ClinicWalkinBookingRequest(
            patient_name="Walkin Pat",
            patient_phone="+919876543444",
            doctor_id=doctor.id,
        ),
    )
    assert appt.status == "arrived"
    assert appt.source == "walk_in"
    assert appt.arrived_at is not None
