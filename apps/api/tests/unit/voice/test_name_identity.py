import json
from uuid import uuid4

import pytest

from app.models.organization import Organization
from app.models.patient import Patient
from app.services.voice.handlers.clinic_tool_handler import _find_named_patient
from app.services.voice.session.tools import ClinicVoiceAgent, _spoken_full_name


def test_spoken_full_name_reconstructs_letter_by_letter_spelling():
    assert _spoken_full_name("R A J U Patel") == ("Raju", "Patel", "Raju Patel")
    assert _spoken_full_name("R-A-J-U S-A-H-U") == ("Raju", "Sahu", "Raju Sahu")
    assert _spoken_full_name("My name is S. A. H. U.") == ("Sahu", "", "Sahu")


def test_spoken_full_name_strips_honorifics_and_proxy_lead_ins():
    assert _spoken_full_name("Dr. Suresh Patel") == ("Suresh", "Patel", "Suresh Patel")
    assert _spoken_full_name("Mrs. Anita Reddy") == ("Anita", "Reddy", "Anita Reddy")
    assert _spoken_full_name("I'm booking for my mother Priya Sharma") == ("Priya", "Sharma", "Priya Sharma")


@pytest.mark.asyncio
async def test_find_named_patient_matches_phonetic_variants_on_same_phone(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    p1 = Patient(id=uuid4(), org_id=org_id, full_name="Priya Nair", phone="9876543210")
    p2 = Patient(id=uuid4(), org_id=org_id, full_name="Nikhil Rao", phone="9876543211")
    db_session.add_all([org, p1, p2])
    await db_session.commit()

    matched_p1, amb1 = await _find_named_patient(db_session, org_id, "9876543210", "Pria", "Nair")
    assert amb1 is False
    assert matched_p1 is not None and matched_p1.id == p1.id

    matched_p2, amb2 = await _find_named_patient(db_session, org_id, "9876543211", "Nikil", "Rao")
    assert amb2 is False
    assert matched_p2 is not None and matched_p2.id == p2.id

    no_match, amb3 = await _find_named_patient(db_session, org_id, "9876543210", "John", "Doe")
    assert no_match is None and amb3 is False


@pytest.mark.asyncio
async def test_find_named_patient_flags_ambiguous_phonetic_matches(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    p1 = Patient(id=uuid4(), org_id=org_id, full_name="Priya Nair", phone="9876543210")
    p2 = Patient(id=uuid4(), org_id=org_id, full_name="Pria Nair", phone="9876543210")
    db_session.add_all([org, p1, p2])
    await db_session.commit()

    matched, amb = await _find_named_patient(db_session, org_id, "9876543210", "Prya", "Nair")
    assert matched is None
    assert amb is True


@pytest.mark.asyncio
async def test_find_named_patient_handles_1char_stt_distortion_on_verified_phone(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    p1 = Patient(id=uuid4(), org_id=org_id, full_name="Sanjay Sahu", phone="9876543218")
    db_session.add_all([org, p1])
    await db_session.commit()

    matched, amb = await _find_named_patient(db_session, org_id, "9876543218", "Sanjay", "Saku")
    assert amb is False
    assert matched is not None and matched.id == p1.id

    unrelated, amb2 = await _find_named_patient(db_session, org_id, "9876543218", "John", "Doe")
    assert unrelated is None and amb2 is False


@pytest.mark.asyncio
async def test_find_named_patient_handles_short_lastname_stt_distortion_when_firstname_matches(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    p1 = Patient(id=uuid4(), org_id=org_id, full_name="Ram Rao", phone="9876543219")
    db_session.add_all([org, p1])
    await db_session.commit()

    matched, amb = await _find_named_patient(db_session, org_id, "9876543219", "Ram", "Row")
    assert amb is False
    assert matched is not None and matched.id == p1.id

    wrong_last, amb2 = await _find_named_patient(db_session, org_id, "9876543219", "Ram", "Kumar")
    assert wrong_last is None and amb2 is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stored", "spoken"),
    [
        ("Ravi Rao", ("Rani", "Rao")),
        ("Gita Rao", ("Sita", "Rao")),
        ("Rohan Das", ("Mohan", "Das")),
        ("Priya Shah", ("Riya", "Shah")),
        ("Sunil Kumar", ("Anil", "Kumar")),
        ("Rahul Verma", ("Rahul", "Sharma")),
    ],
)
async def test_find_named_patient_never_hands_a_household_member_someone_elses_record(db_session, stored, spoken):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add_all([org, Patient(id=uuid4(), org_id=org_id, full_name=stored, phone="+919876500001")])
    await db_session.commit()

    matched, ambiguous = await _find_named_patient(db_session, org_id, "+919876500001", *spoken, "IN")
    assert matched is None and ambiguous is False


@pytest.mark.asyncio
async def test_find_named_patient_finds_record_whatever_the_phone_format(db_session):
    org_id = uuid4()
    org = Organization(id=org_id, name="Clinic Plus", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    patient = Patient(id=uuid4(), org_id=org_id, full_name="Asha Rao", phone="+919876500002")
    db_session.add_all([org, patient])
    await db_session.commit()

    for phone in ("+919876500002", "9876500002", "98765-00002", "+91 98765 00002"):
        matched, _ = await _find_named_patient(db_session, org_id, phone, "Asha", "Rao", "IN")
        assert matched is not None and matched.id == patient.id, phone


@pytest.mark.asyncio
async def test_prepare_booking_escalates_after_three_name_refusals():
    agent = ClinicVoiceAgent(system_prompt="Test", org_id=uuid4(), caller_phone="9876543210")

    r1 = json.loads(await agent.prepare_appointment_booking("", "", "2026-11-28", "10:00"))
    r2 = json.loads(await agent.prepare_appointment_booking("Raju", "", "2026-11-28", "10:00"))
    r3 = json.loads(await agent.prepare_appointment_booking("", "", "2026-11-28", "10:00"))

    assert r1["status"] == "name_required"
    assert r2["status"] == "name_required"
    assert r3["status"] == "transfer_required"


@pytest.mark.asyncio
async def test_voice_booking_uses_saved_spelling_for_known_patient(db_session):
    from datetime import date, timedelta
    from unittest.mock import AsyncMock, patch

    from app.services.voice.handlers.clinic_tool_handler import _confirm_booking

    org = Organization(id=uuid4(), name="Clinic NB", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    db_session.add(Patient(id=uuid4(), org_id=org.id, phone="+919811100001", full_name="Sanjay Sahu"))
    await db_session.commit()

    booked = AsyncMock(return_value=type("A", (), {"id": uuid4()})())
    with patch("app.services.voice.handlers.clinic_tool_handler.book_voice_appointment", booked):
        res = await _confirm_booking(
            {
                "first_name": "Sanjay",
                "last_name": "Sahoo",
                "slot_date": (date.today() + timedelta(days=2)).isoformat(),
                "slot_time": "6:30 PM",
            },
            db_session,
            org.id,
            org,
            "+919811100001",
            None,
        )
    assert res["status"] == "confirmed"
    assert booked.await_args.kwargs["patient_name"] == "Sanjay Sahu"
    assert res["patient_name"] == "Sanjay Sahu"


@pytest.mark.asyncio
async def test_voice_booking_does_not_merge_into_a_different_family_member(db_session):
    from datetime import date, timedelta
    from unittest.mock import AsyncMock, patch

    from app.services.voice.handlers.clinic_tool_handler import _confirm_booking

    org = Organization(id=uuid4(), name="Clinic NF", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    db_session.add(org)
    db_session.add(Patient(id=uuid4(), org_id=org.id, phone="+919811100002", full_name="Sanjana Sahu"))
    await db_session.commit()

    booked = AsyncMock(return_value=type("A", (), {"id": uuid4()})())
    with patch("app.services.voice.handlers.clinic_tool_handler.book_voice_appointment", booked):
        await _confirm_booking(
            {
                "first_name": "Sanjay",
                "last_name": "Sahu",
                "slot_date": (date.today() + timedelta(days=2)).isoformat(),
                "slot_time": "6:30 PM",
            },
            db_session,
            org.id,
            org,
            "+919811100002",
            None,
        )
    assert booked.await_args.kwargs["patient_name"] == "Sanjay Sahu"
