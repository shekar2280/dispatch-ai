import array
import io
import wave
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.models.appointment import Appointment
from app.models.appointment_event import AppointmentEvent
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.payment import Payment
from app.models.user import User
from app.schemas.appointment import (
    ClinicClinicalUpdate,
    ClinicPaymentUpdate,
    ClinicRescheduleRequest,
    ClinicScheduledBookingRequest,
)
from app.services.appointments.encounter import (
    cancel,
    mark_arrived,
    mark_completed,
    reschedule,
)
from app.services.audio.circular_audio_buffer import SAMPLE_RATE, ContiguousVADBuffer
from app.services.audio.greeting_playback import matching_greeting_asset
from app.services.audio.voice_configuration import resolve_speech_route
from app.services.billing.payment import (
    calculate_bill,
    collect_appointment_fee,
)
from app.services.billing.reconciliation import get_daily_cash_reconciliation
from app.services.voice.country_emergency import resolve_emergency_phone
from app.services.voice.session.confirmation import is_explicit_confirmation, matches_proposal_readback


def make_in_memory_db():
    appointments_store = {}
    events_store = []
    payments_store = []
    patients_store = {}
    users_store = {}
    orgs_store = {}

    db = AsyncMock()

    async def mock_get(model, entity_id):
        if model == Appointment:
            return appointments_store.get(entity_id)
        if model == Patient:
            return patients_store.get(entity_id)
        if model == Organization:
            return orgs_store.get(entity_id)
        if model == User:
            return users_store.get(entity_id)
        return None

    def mock_add(entity):
        if isinstance(entity, Appointment):
            if not entity.id:
                entity.id = uuid4()
            appointments_store[entity.id] = entity
        elif isinstance(entity, AppointmentEvent):
            if not entity.id:
                entity.id = uuid4()
            events_store.append(entity)
        elif isinstance(entity, Payment):
            if not entity.id:
                entity.id = uuid4()
            payments_store.append(entity)
        elif isinstance(entity, Patient):
            if not entity.id:
                entity.id = uuid4()
            patients_store[entity.id] = entity

    async def mock_execute(query, *args, **kwargs):
        res = MagicMock()
        res.scalars.return_value.all.return_value = list(appointments_store.values())
        res.scalars.return_value.first.return_value = (
            list(appointments_store.values())[0] if appointments_store else None
        )
        res.scalar.return_value = None
        res.scalar_one_or_none.return_value = None
        res.all.return_value = []
        return res

    async def mock_scalar(query, *args, **kwargs):
        return None

    db.get = mock_get
    db.add = mock_add
    db.execute = mock_execute
    db.scalar = mock_scalar
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    db._appointments = appointments_store
    db._events = events_store
    db._payments = payments_store
    db._patients = patients_store
    db._orgs = orgs_store
    db._users = users_store

    return db


@pytest.mark.asyncio
async def test_complete_platform_lifecycle_and_voice():
    db = make_in_memory_db()

    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="Apex Multispeciality Clinic",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
        consultation_fee=500,
        voice_settings={
            "primary_language": "en",
            "greeting_text": "Welcome to Apex Clinic. How can I help you today?",
        },
    )
    db._orgs[org_id] = org

    doctor_id = uuid4()
    doctor = User(
        id=doctor_id,
        org_id=org_id,
        email="rajiv.mehta@example.com",
        full_name="Dr. Rajiv Mehta",
        role="doctor",
        is_active=True,
    )
    db._users[doctor_id] = doctor

    receptionist_id = uuid4()
    receptionist = User(
        id=receptionist_id,
        org_id=org_id,
        email="sneha@example.com",
        full_name="Sneha Patil",
        role="receptionist",
        is_active=True,
    )
    db._users[receptionist_id] = receptionist

    patient_id = uuid4()
    patient = Patient(
        id=patient_id,
        org_id=org_id,
        full_name="Vikram Verma",
        phone="+919876543210",
        gender="male",
    )
    db._patients[patient_id] = patient

    slot_time = (datetime.now(UTC) - timedelta(hours=1)).replace(second=0, microsecond=0)

    booking_req = ClinicScheduledBookingRequest(
        patient_name="Vikram Verma",
        patient_phone="+919876543210",
        scheduled_at=slot_time,
        patient_id=patient_id,
        doctor_id=doctor_id,
        gender="male",
        notes="First consultation for chronic cough",
        bill_items=[{"name": "Consultation", "price": 500.0, "qty": 1}],
    )

    appt1 = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=slot_time,
        status="booked",
        notes=booking_req.notes,
        bill_items=booking_req.bill_items,
    )
    db.add(appt1)
    db.add(
        AppointmentEvent(
            appointment_id=appt1.id,
            org_id=org_id,
            actor_user_id=receptionist_id,
            event_type="BOOK_SCHEDULED",
            reason="Booked via Receptionist Desk",
        )
    )
    assert appt1.status == "booked"
    assert appt1.scheduled_at == slot_time

    rescheduled_slot = slot_time + timedelta(minutes=30)
    reschedule_req = ClinicRescheduleRequest(
        scheduled_at=rescheduled_slot,
        doctor_id=doctor_id,
    )

    with patch("app.services.appointments.encounter.lock_and_verify_slot", AsyncMock(return_value=(True, ""))):
        rescheduled_appt = await reschedule(
            db=db,
            org_id=org_id,
            appointment_id=appt1.id,
            scheduled_at_or_req=reschedule_req,
            actor_user_id=receptionist_id,
        )
    assert rescheduled_appt.scheduled_at == rescheduled_slot

    arrived_appt = await mark_arrived(
        db=db,
        org_id=org_id,
        appointment_id=appt1.id,
        actor_user_id=receptionist_id,
    )
    assert arrived_appt.status == "arrived"

    clinical_update = ClinicClinicalUpdate(
        doctor_notes="Patient has mild inspiratory wheezing. Throat clear. Advised nebulization and rest.",
        notes="Acute Bronchitis",
        vitals={"bp": "120/80", "pulse": 76, "spo2": 98, "temp": "98.4 F"},
        prescription=[
            {"medicine": "Azithromycin 500mg", "dosage": "1-0-0", "days": 3},
            {"medicine": "Levocetirizine 5mg", "dosage": "0-0-1", "days": 5},
        ],
        bill_items=[
            {"name": "Consultation", "price": 500.0, "qty": 1},
            {"name": "Nebulization Session", "price": 250.0, "qty": 1},
        ],
        fee=750.0,
    )

    appt1.doctor_notes = clinical_update.doctor_notes
    appt1.notes = clinical_update.notes
    appt1.vitals = clinical_update.vitals
    appt1.prescription = clinical_update.prescription
    appt1.bill_items = clinical_update.bill_items

    calculated_total, serialized_items = calculate_bill(appt1.bill_items)
    assert calculated_total == Decimal("750.00")

    completed_appt = await mark_completed(
        db=db,
        org_id=org_id,
        appointment_id=appt1.id,
        actor_user_id=doctor_id,
    )
    assert completed_appt.status == "completed"

    appt1.payment_status = "pending"
    assert appt1.payment_status == "pending"

    payment_req = ClinicPaymentUpdate(
        amount_received=750.0,
        payment_method="UPI",
        payment_status="paid",
        idempotency_key=str(uuid4()),
        reference="UPI-REF-998822",
    )

    db.execute = AsyncMock(
        side_effect=[
            MagicMock(scalar=lambda: Decimal("0.00")),
            MagicMock(scalars=lambda: MagicMock(all=lambda: [Payment(amount=750.0, method="UPI")])),
        ]
    )
    db.scalar = AsyncMock(side_effect=[completed_appt, None])

    payment_receipt = await collect_appointment_fee(
        db=db,
        appointment_id=appt1.id,
        req=payment_req,
        org_id=org_id,
    )
    assert payment_receipt["payment_status"] == "paid"
    assert payment_receipt["balance_due"] == 0.0

    recon_db = AsyncMock()
    recon_db.get.return_value = Organization(
        id=org_id, name="Recon Clinic", timezone="Asia/Kolkata", currency_code="INR", country_code="IN"
    )
    recon_db.execute.side_effect = [
        MagicMock(one=lambda: (0, Decimal("0.00"))),
        MagicMock(one=lambda: (1, Decimal("750.00"))),
        MagicMock(
            all=lambda: [
                (
                    SimpleNamespace(bill_items=[{"name": "Consultation", "price": 750, "qty": 1}]),
                    SimpleNamespace(full_name="Patient"),
                    SimpleNamespace(full_name="Dr. Rajiv Mehta"),
                )
            ]
        ),
        MagicMock(all=lambda: []),
    ]
    recon_summary = await get_daily_cash_reconciliation(recon_db, org_id, date.today())
    assert recon_summary["upi_total"] == 750.0
    assert recon_summary["total_collected"] == 750.0
    assert recon_summary["total_transactions"] == 1

    appt2 = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=slot_time + timedelta(hours=3),
        status="booked",
    )
    db.add(appt2)

    cancelled_appt = await cancel(
        db=db,
        org_id=org_id,
        appointment_id=appt2.id,
        reason="Patient travel conflict - cancelled by request",
    )
    assert cancelled_appt.status == "cancelled"

    route_en = resolve_speech_route("flux-priya-en", "en")
    route_hi = resolve_speech_route("flux-ajay-hi", "hi")
    route_te = resolve_speech_route("flux-sravani-te", "te")
    assert route_en.language == "en"
    assert route_hi.language == "hi"
    assert route_te.language == "te"

    greeting_text = "Welcome to Apex Clinic. How can I help you today?"
    content_hash = route_en.cache_key(greeting_text)
    org.voice_settings["greeting_asset"] = {
        "status": "ready",
        "content_hash": content_hash,
        "codec": "wav",
        "audio_url": f"/audio/greetings/{org_id}/{content_hash}.wav",
    }
    matched = matching_greeting_asset(org, route_en, greeting_text)
    assert matched is not None
    assert matched["status"] == "ready"
    assert matching_greeting_asset(org, route_hi, greeting_text) is None

    def pcm(*samples):
        return array.array("h", samples).tobytes()

    vad_buf = ContiguousVADBuffer("test_vad_session", max_recording_sec=5)
    caller_audio = pcm(500, -500, 1000, -1000) * 100
    agent_audio = pcm(200, -200, 400, -400) * 100
    vad_buf.push_caller_frame(caller_audio)
    vad_buf.push_agent_staff_frame(agent_audio)

    wav_bytes = vad_buf.generate_wav_bytes()
    assert wav_bytes is not None
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getframerate() == SAMPLE_RATE

    proposal = {
        "first_name": "Vikram",
        "last_name": "Verma",
        "slot_date": "2026-11-26",
        "slot_time": "11:30 AM",
        "doctor_name": "Dr. Rajiv Mehta",
        "booking_mode": "appointment",
    }
    agent_readback = (
        "I have an appointment for Vikram Verma on 2026-11-26 at 11:30 AM with Dr. Rajiv Mehta. Does that work?"
    )
    assert matches_proposal_readback(proposal, agent_readback) is True
    assert is_explicit_confirmation("Yes, that sounds perfect, please book it.") is True
    assert is_explicit_confirmation("No, that time doesn't work for me.") is False

    emergency_phone = resolve_emergency_phone(None, "IN")
    assert bool(emergency_phone)
