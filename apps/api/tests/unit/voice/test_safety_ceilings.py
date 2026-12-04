from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.services.voice.handlers.clinic_tool_handler import (
    MAX_BOOKING_HORIZON_DAYS,
    dispatch_clinic_tool,
)
from app.services.voice.workflow.state import VoiceWorkflowState


@pytest.mark.asyncio
async def test_verify_patient_does_not_leak_other_patient_on_phone_mismatch(db_session):
    org_id = uuid4()
    patient_id = uuid4()
    call_id = uuid4()

    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=patient_id, org_id=org_id, full_name="Sanjay Sahu", phone="9876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="9876543210", patient_id=None, transcript=[])
    db_session.add_all([org, patient, call])
    await db_session.commit()

    res = await dispatch_clinic_tool(
        tool_name="verify_patient_identity",
        arguments={"first_name": "John", "last_name": "Doe"},
        db=db_session,
        org_id=org_id,
        clean_phone="9876543210",
        call_session_id=call_id,
    )

    assert res["verified"] is False
    assert res.get("patient_id") is None
    await db_session.refresh(call)
    assert call.patient_id is None


@pytest.mark.asyncio
async def test_verify_patient_with_empty_phone_never_queries_arbitrary_patient(db_session):
    org_id = uuid4()
    patient_id = uuid4()
    call_id = uuid4()

    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=patient_id, org_id=org_id, full_name="Sanjay Sahu", phone="9876543210")
    call = Call(id=call_id, org_id=org_id, caller_phone="Unknown", patient_id=None, transcript=[])
    db_session.add_all([org, patient, call])
    await db_session.commit()

    res = await dispatch_clinic_tool(
        tool_name="verify_patient_identity",
        arguments={"first_name": "Sanjay", "last_name": "Sahu"},
        db=db_session,
        org_id=org_id,
        clean_phone="",
        call_session_id=call_id,
    )

    assert res["verified"] is False
    assert res.get("patient_id") is None


@pytest.mark.asyncio
async def test_search_slots_and_confirm_booking_reject_dates_beyond_horizon(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    await db_session.commit()

    far_date = (datetime.now(UTC).date() + timedelta(days=MAX_BOOKING_HORIZON_DAYS + 10)).isoformat()

    search_res = await dispatch_clinic_tool(
        tool_name="search_doctor_slots",
        arguments={"target_date": far_date},
        db=db_session,
        org_id=org_id,
        clean_phone="9876543210",
    )
    assert search_res["available"] is False
    assert search_res["reason"] == "BEYOND_HORIZON"

    confirm_res = await dispatch_clinic_tool(
        tool_name="confirm_appointment_booking",
        arguments={
            "first_name": "Sanjay",
            "last_name": "Sahu",
            "slot_date": far_date,
            "slot_time": "10:00",
        },
        db=db_session,
        org_id=org_id,
        clean_phone="9876543210",
    )
    assert confirm_res["status"] == "validation_error"


def test_workflow_state_tracks_slot_search_attempts_and_language_ceiling():
    from app.services.voice.session import session as voice_session

    wf = VoiceWorkflowState()
    assert wf.slot_search_attempts == 0
    assert voice_session.MAX_UNRECOGNIZED_LANGUAGE_TURNS == 3
    assert voice_session.MAX_SLOT_SEARCH_ATTEMPTS == 4
