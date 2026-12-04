from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.models.appointment import Appointment
from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.services.voice.handlers import clinic_tool_handler
from app.services.voice.handlers.clinic_tool_handler import dispatch_clinic_tool


@pytest.mark.asyncio
async def test_execute_clinic_tool_verify_patient_sets_call_patient_id_and_returns_active_appointments(db_session):
    org_id = uuid4()
    patient_id = uuid4()
    call_id = uuid4()
    appt_id = uuid4()

    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=patient_id, org_id=org_id, full_name="Sanjay Sahu", phone="9876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="9876543210", patient_id=None, transcript=[])
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        status="booked",
        scheduled_at=datetime.now(UTC) + timedelta(hours=2),
    )
    db_session.add_all([org, patient, call, appt])
    await db_session.commit()

    res = await dispatch_clinic_tool(
        tool_name="verify_patient_identity",
        arguments={"first_name": "Sanjay", "last_name": "Sahu"},
        db=db_session,
        org_id=org_id,
        clean_phone="9876543210",
        call_session_id=call_id,
    )

    assert res["verified"] is True
    assert res["patient_id"] == str(patient_id)
    assert len(res.get("active_appointments", [])) == 1
    assert res["active_appointments"][0]["appointment_id"] == str(appt_id)

    await db_session.refresh(call)
    assert call.patient_id == patient_id


@pytest.mark.asyncio
async def test_reschedule_without_appointment_id_resolves_single_booked_appointment(db_session):
    org_id = uuid4()
    patient_id = uuid4()
    call_id = uuid4()
    appt_id = uuid4()

    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=patient_id, org_id=org_id, full_name="Sanjay Sahu", phone="9876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="9876543210", patient_id=patient_id, transcript=[])
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        status="booked",
        scheduled_at=datetime.now(UTC) + timedelta(hours=2),
    )
    db_session.add_all([org, patient, call, appt])
    await db_session.commit()

    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    with patch.object(clinic_tool_handler, "reschedule_clinic_appointment", new_callable=AsyncMock) as reschedule_mock:
        res = await dispatch_clinic_tool(
            tool_name="reschedule_appointment",
            arguments={"appointment_id": "", "new_date": tomorrow, "new_time": "10:00"},
            db=db_session,
            org_id=org_id,
            clean_phone="9876543210",
            call_session_id=call_id,
        )

    assert res["status"] == "success"
    reschedule_mock.assert_awaited_once()
    assert reschedule_mock.await_args.args[2] == appt_id


@pytest.mark.asyncio
async def test_cancel_without_appointment_id_resolves_single_booked_appointment(db_session):
    org_id = uuid4()
    patient_id = uuid4()
    call_id = uuid4()
    appt_id = uuid4()

    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=patient_id, org_id=org_id, full_name="Sanjay Sahu", phone="9876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="9876543210", patient_id=patient_id, transcript=[])
    appt = Appointment(
        id=appt_id,
        org_id=org_id,
        patient_id=patient_id,
        status="booked",
        scheduled_at=datetime.now(UTC) + timedelta(hours=2),
    )
    db_session.add_all([org, patient, call, appt])
    await db_session.commit()

    with patch.object(clinic_tool_handler, "cancel_clinic_appointment", new_callable=AsyncMock) as cancel_mock:
        res = await dispatch_clinic_tool(
            tool_name="cancel_appointment",
            arguments={"appointment_id": "", "cancellation_reason": "Cannot make it"},
            db=db_session,
            org_id=org_id,
            clean_phone="9876543210",
            call_session_id=call_id,
        )

    assert res["status"] == "cancelled"
    cancel_mock.assert_awaited_once()
    assert cancel_mock.await_args.args[2] == appt_id


@pytest.mark.asyncio
async def test_reschedule_with_multiple_booked_appointments_and_empty_id_asks_clarification(db_session):
    org_id = uuid4()
    patient_id = uuid4()
    call_id = uuid4()

    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=patient_id, org_id=org_id, full_name="Sanjay Sahu", phone="9876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="9876543210", patient_id=patient_id, transcript=[])
    appt_1 = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=patient_id,
        status="booked",
        scheduled_at=datetime.now(UTC) + timedelta(hours=2),
    )
    appt_2 = Appointment(
        id=uuid4(),
        org_id=org_id,
        patient_id=patient_id,
        status="booked",
        scheduled_at=datetime.now(UTC) + timedelta(days=2),
    )
    db_session.add_all([org, patient, call, appt_1, appt_2])
    await db_session.commit()

    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    res = await dispatch_clinic_tool(
        tool_name="reschedule_appointment",
        arguments={"appointment_id": "", "new_date": tomorrow, "new_time": "10:00"},
        db=db_session,
        org_id=org_id,
        clean_phone="9876543210",
        call_session_id=call_id,
    )

    assert res["status"] == "clarification_required"
    assert len(res["active_appointments"]) == 2


def test_build_state_summary_pins_unconfirmed_booking_and_unavailable_slot():
    from app.services.voice.session.prompts import build_state_summary
    from app.services.voice.workflow.state import VoiceWorkflowState, WorkflowStage

    wf = VoiceWorkflowState(
        stage=WorkflowStage.AVAILABILITY,
        booking_confirmed=False,
        last_slot_search={"available": False, "reason": "NO_SLOTS", "offers": []},
        active_appointments=[
            {"appointment_id": "appt-1", "scheduled_at": "2026-11-28T10:00:00+05:30", "status": "booked"}
        ],
    )

    summary = build_state_summary(wf, confirmation=None, outcome_tracker=None)

    assert "booking_confirmed=false" in summary
    assert "last_slot_available=false" in summary
    assert "active_appointments=1" in summary


def test_booking_confirmation_gate_rejects_telugu_reschedule_utterance():
    from app.services.voice.session.confirmation import is_explicit_confirmation
    from app.services.voice.workflow.router import match_reschedule

    assert match_reschedule("నా అపాయింట్ మెంట్ ని మండే పది గంటలకి షుడేవలు చేయగలవా?") is True
    assert match_reschedule("నా అపాయింట్మెంట్ తేదీ మార్చాలి") is True
    assert is_explicit_confirmation("రీ స్కడియంట్ చేయండి.") is False
    assert is_explicit_confirmation("రీషెడ్యూల్ చేయండి") is False
    assert is_explicit_confirmation("reschedule it") is False
