from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.clinic.dashboard import _redact_clinical
from app.models.call import Call
from app.models.patient import Patient
from app.services.appointments.booking import _resolve_patient
from app.services.patients.notes import save_patient_ehr_note_service
from app.services.patients.patient import get_patient_by_phone
from app.services.telephony.call_session import get_daily_call_logs
from app.services.voice.handlers import clinic_tool_handler as handler


def _create_mock_patient(org_id, first_name, last_name, phone="+919876543210", dob=None):
    return Patient(
        id=uuid4(),
        org_id=org_id,
        phone=phone,
        full_name=f"{first_name} {last_name}".strip(),
        dob=dob,
        notes="Routine Checkup",
        created_at=datetime.now(UTC),
    )


@pytest.mark.anyio
async def test_shared_phone_family_members_create_distinct_patient_records():
    org_id = uuid4()
    mother = _create_mock_patient(org_id, "Sunita", "Sharma")

    db = AsyncMock()
    first_query = MagicMock()
    first_query.scalars.return_value.all.return_value = [mother]
    db.execute.return_value = first_query
    db.add = MagicMock()
    db.flush = AsyncMock()

    req_son = SimpleNamespace(
        patient_id=None,
        patient_name="Rohan Sharma",
        dob=None,
    )

    resolved_son = await _resolve_patient(db, org_id, req_son, "+919876543210")

    assert db.add.called
    added_patient = db.add.call_args[0][0]
    assert added_patient.full_name == "Rohan Sharma"
    assert added_patient.phone == "+919876543210"
    assert added_patient.id != mother.id
    assert mother.full_name == "Sunita Sharma"
    assert resolved_son is added_patient


@pytest.mark.anyio
async def test_repeat_visit_links_to_existing_patient_without_duplication():
    org_id = uuid4()
    patient_a = _create_mock_patient(org_id, "Sunita", "Sharma")

    db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [patient_a]
    db.execute.return_value = mock_result
    db.add = MagicMock()

    req_repeat = SimpleNamespace(
        patient_id=None,
        patient_name="Sunita Sharma",
        dob=None,
    )

    resolved = await _resolve_patient(db, org_id, req_repeat, "+919876543210")

    assert resolved.id == patient_a.id
    assert resolved.full_name == "Sunita Sharma"
    assert not db.add.called


@pytest.mark.anyio
async def test_cross_tenant_isolation_prevents_patient_leak():
    clinic_a_id = uuid4()
    clinic_b_id = uuid4()

    patient_clinic_a = _create_mock_patient(clinic_a_id, "Sunita", "Sharma")

    db_clinic_b = AsyncMock()
    mock_res_empty = MagicMock()
    mock_res_empty.scalars.return_value.all.return_value = []
    db_clinic_b.execute.return_value = mock_res_empty
    db_clinic_b.scalar.return_value = None

    req_lookup_b = SimpleNamespace(
        patient_id=patient_clinic_a.id,
        patient_name="Sunita Sharma",
        dob=None,
    )

    with pytest.raises(HTTPException) as exc:
        await _resolve_patient(db_clinic_b, clinic_b_id, req_lookup_b, "+919876543210")

    assert exc.value.status_code == 404
    assert "not found in this clinic" in exc.value.detail


@pytest.mark.anyio
async def test_name_whitespace_and_casing_normalization():
    org_id = uuid4()
    patient = _create_mock_patient(org_id, "Sunita", "Sharma")

    db = AsyncMock()
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = [patient]
    db.execute.return_value = mock_res
    db.add = MagicMock()

    req_normalized = SimpleNamespace(
        patient_id=None,
        patient_name="   suNiTA     shARma   ",
        dob=None,
    )

    resolved = await _resolve_patient(db, org_id, req_normalized, "+919876543210")
    assert resolved.id == patient.id
    assert not db.add.called


@pytest.mark.anyio
async def test_duplicate_matching_profiles_triggers_conflict_exception():
    org_id = uuid4()
    profile_1 = _create_mock_patient(org_id, "Sunita", "Sharma")
    profile_2 = _create_mock_patient(org_id, "Sunita", "Sharma")

    db = AsyncMock()
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = [profile_1, profile_2]
    db.execute.return_value = mock_res

    req = SimpleNamespace(
        patient_id=None,
        patient_name="Sunita Sharma",
        dob=None,
    )

    with pytest.raises(HTTPException) as exc:
        await _resolve_patient(db, org_id, req, "+919876543210")

    assert exc.value.status_code == 409
    assert "Multiple patient profiles match" in exc.value.detail


@pytest.mark.anyio
async def test_single_name_patient_handled_safely():
    org_id = uuid4()
    db = AsyncMock()
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = []
    db.execute.return_value = mock_res
    db.add = MagicMock()
    db.flush = AsyncMock()

    req = SimpleNamespace(
        patient_id=None,
        patient_name="Kabir",
        dob=None,
    )

    resolved = await _resolve_patient(db, org_id, req, "+919876543210")
    assert db.add.called
    added = db.add.call_args[0][0]
    assert added.full_name == "Kabir"
    assert resolved is added


@pytest.mark.anyio
async def test_same_name_and_phone_differentiated_by_dob():
    org_id = uuid4()
    senior = _create_mock_patient(org_id, "Raj", "Malhotra", dob=date(1965, 5, 12))
    junior = _create_mock_patient(org_id, "Raj", "Malhotra", dob=date(1995, 8, 24))

    db = AsyncMock()
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = [senior, junior]
    db.execute.return_value = mock_res

    req_junior = SimpleNamespace(
        patient_id=None,
        patient_name="Raj Malhotra",
        dob=date(1995, 8, 24),
    )

    resolved = await _resolve_patient(db, org_id, req_junior, "+919876543210")
    assert resolved.id == junior.id
    assert resolved.dob == date(1995, 8, 24)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_patient_note_save_service():
    org_id, patient_id = uuid4(), uuid4()
    patient = SimpleNamespace(id=patient_id, org_id=org_id, notes="Earlier note")
    db = SimpleNamespace(get=AsyncMock(return_value=patient), commit=AsyncMock(), refresh=AsyncMock())
    result = await save_patient_ehr_note_service(db, org_id, patient_id, "  Follow up next week.  ")
    assert patient.notes == "Follow up next week."
    assert result["status"] == "saved"


@pytest.mark.anyio
async def test_retried_note_updates_cleanly():
    org_id, patient_id = uuid4(), uuid4()
    patient = SimpleNamespace(id=patient_id, org_id=org_id, notes=None)
    db = SimpleNamespace(get=AsyncMock(return_value=patient), commit=AsyncMock(), refresh=AsyncMock())
    await save_patient_ehr_note_service(db, org_id, patient_id, "Care plan")
    assert patient.notes == "Care plan"


@pytest.mark.anyio
@pytest.mark.parametrize("note", ["   ", "x" * 5001])
async def test_invalid_notes_are_rejected_without_commit(note):
    org_id, patient_id = uuid4(), uuid4()
    patient = SimpleNamespace(id=patient_id, org_id=org_id, notes=None)
    db = SimpleNamespace(get=AsyncMock(return_value=patient), commit=AsyncMock())
    with pytest.raises(HTTPException) as error:
        await save_patient_ehr_note_service(db, org_id, patient_id, note)
    assert error.value.status_code == 422
    db.commit.assert_not_awaited()


def test_note_metadata_and_visit_clinical_fields_are_redacted_for_non_clinicians():
    data = {
        "note_entries": [{"text": "Private note", "author_name": "Doctor"}],
        "visit_history": [
            {"date": "2026-10-17", "status": "completed", "doctor_notes": "Private", "diagnosis": "Private"}
        ],
    }
    redacted = _redact_clinical(data)
    assert "note_entries" not in redacted
    assert redacted["visit_history"] == [{"date": "2026-10-17", "status": "completed"}]


PHONE = "+919876543210"


def rows(items):
    result = MagicMock()
    result.scalars.return_value.all.return_value = items
    return result


@pytest.mark.anyio
async def test_phone_only_lookup_refuses_shared_contact():
    db = SimpleNamespace(execute=AsyncMock(return_value=rows([object(), object()])))
    with pytest.raises(HTTPException) as error:
        await get_patient_by_phone(db, PHONE, uuid4())
    assert error.value.status_code == 409


@pytest.mark.anyio
@pytest.mark.parametrize(
    "names,expected",
    [
        (["Marcus", "Maya"], "Marcus"),
        (["Maya", "Marcus"], "Marcus"),
        (["Marcus", "Marcus"], None),
    ],
)
async def test_voice_matches_person_not_first_result_at_phone(names, expected):
    patients = [SimpleNamespace(id=uuid4(), full_name=f"{name} Rashford", phone=PHONE) for name in names]
    db = SimpleNamespace(execute=AsyncMock(return_value=rows(patients)))
    patient, ambiguous = await handler._find_named_patient(db, uuid4(), PHONE, "Marcus", "Rashford")
    assert (patient.full_name.split()[0] if patient else None) == expected
    assert ambiguous is (expected is None)


@pytest.mark.anyio
@pytest.mark.parametrize("same_patient", [True, False])
async def test_voice_changes_require_specific_verified_patient(same_patient):
    patient_id = uuid4()
    call = SimpleNamespace(
        id=uuid4(), patient_id=patient_id if same_patient else uuid4(), caller_phone=PHONE, ended_at=None
    )
    db = SimpleNamespace(scalar=AsyncMock(return_value=call))
    assert await handler._call_has_verified_patient(db, uuid4(), call.id, patient_id, PHONE) is same_patient


@pytest.mark.anyio
@pytest.mark.parametrize("operation", ["_reschedule", "_cancel"])
async def test_shared_phone_does_not_authorize_other_patient_appointment(operation):
    appt = SimpleNamespace(patient_id=uuid4(), id=uuid4())
    result = MagicMock()
    result.scalar_one_or_none.return_value = appt
    call = SimpleNamespace(id=uuid4(), patient_id=uuid4(), caller_phone=PHONE, ended_at=None)
    db = SimpleNamespace(execute=AsyncMock(return_value=result), scalar=AsyncMock(return_value=call))
    args = {
        "appointment_id": str(appt.id),
        "new_date": (date.today() + timedelta(days=5)).isoformat(),
        "new_time": "10:00",
    }
    with (
        patch.object(handler, "reschedule_clinic_appointment", new_callable=AsyncMock) as reschedule,
        patch.object(handler, "cancel_clinic_appointment", new_callable=AsyncMock) as cancel,
    ):
        if operation == "_reschedule":
            response = await handler._reschedule(
                args, db, uuid4(), SimpleNamespace(timezone="Asia/Kolkata"), PHONE, call.id
            )
        else:
            response = await handler._cancel(args, db, uuid4(), None, PHONE, call.id)
        assert response["status"] == "verification_required"
        reschedule.assert_not_awaited()
        cancel.assert_not_awaited()


@pytest.mark.anyio
async def test_verified_patient_is_bound_to_call_without_renaming_caller():
    patient = SimpleNamespace(id=uuid4(), full_name="Marcus Rashford", dob=None, phone=PHONE)
    call = SimpleNamespace(id=uuid4(), patient_id=None, caller_phone=PHONE, caller_name="Family Contact")
    db = SimpleNamespace(
        execute=AsyncMock(return_value=rows([])), scalar=AsyncMock(return_value=call), commit=AsyncMock()
    )
    with patch.object(handler, "_find_named_patient", new_callable=AsyncMock, return_value=(patient, False)):
        response = await handler._verify_patient(
            {"first_name": "Marcus", "last_name": "Rashford"},
            db,
            uuid4(),
            SimpleNamespace(timezone="Asia/Kolkata"),
            PHONE,
            call.id,
        )
    assert response["verified"] is True
    assert call.patient_id == patient.id
    assert call.caller_name == "Family Contact"
    db.commit.assert_awaited_once()


@pytest.mark.anyio
async def test_call_logs_preserve_each_caller_and_join_patient_by_id():
    org_id, marcus_id, maya_id = uuid4(), uuid4(), uuid4()
    calls = []
    for name, patient_id in [("Marcus Rashford", None), ("Maya Rashford", maya_id), ("Family Contact", marcus_id)]:
        c = Call(
            id=uuid4(),
            org_id=org_id,
            caller_phone=PHONE,
            patient_id=patient_id,
            started_at=datetime.now(UTC),
            duration_seconds=0,
        )
        c.caller_name = name
        calls.append(c)
    patients = [
        Patient(id=maya_id, org_id=org_id, full_name="Maya Rashford", phone=PHONE),
        Patient(id=marcus_id, org_id=org_id, full_name="Marcus Rashford", phone=PHONE),
    ]
    db = SimpleNamespace(execute=AsyncMock(return_value=rows(patients)))
    maker = MagicMock()
    maker.return_value.__aenter__ = AsyncMock(return_value=db)
    maker.return_value.__aexit__ = AsyncMock(return_value=False)
    with patch(
        "app.services.telephony.call_session.load_call_page",
        new_callable=AsyncMock,
        return_value=(calls, set(), {}, {"all": 3}),
    ):
        result = await get_daily_call_logs(str(org_id), session_factory=maker)
    assert [item["caller_name"] for item in result["logs"]] == ["Marcus Rashford", "Maya Rashford", "Family Contact"]
    assert [item["patient_name"] for item in result["logs"]] == [None, "Maya Rashford", "Marcus Rashford"]
    assert result["logs"][0]["patient_id"] is None


@pytest.mark.anyio
async def test_verify_patient_without_dob_succeeds_even_when_patient_has_dob_in_db():
    patient = SimpleNamespace(id=uuid4(), full_name="Marcus Rashford", dob=date(1997, 10, 31), phone=PHONE)
    call = SimpleNamespace(id=uuid4(), patient_id=None, caller_phone=PHONE, caller_name="Marcus")
    db = SimpleNamespace(
        execute=AsyncMock(return_value=rows([])), scalar=AsyncMock(return_value=call), commit=AsyncMock()
    )
    with patch.object(handler, "_find_named_patient", new_callable=AsyncMock, return_value=(patient, False)):
        response = await handler._verify_patient(
            {"first_name": "Marcus", "last_name": "Rashford"},
            db,
            uuid4(),
            SimpleNamespace(timezone="Asia/Kolkata"),
            PHONE,
            call.id,
        )
    assert response["verified"] is True
    assert "dob_required" not in response
    assert response["patient_name"] == "Marcus Rashford"
    assert call.patient_id == patient.id


@pytest.mark.anyio
async def test_cancel_appointment_via_voice_succeeds_for_verified_patient():
    patient_id = uuid4()
    appt_id = uuid4()
    org_id = uuid4()
    call_id = uuid4()
    patient = SimpleNamespace(id=patient_id, phone=PHONE, full_name="Marcus Rashford")
    appt = SimpleNamespace(id=appt_id, org_id=org_id, patient_id=patient_id, status="scheduled")
    call = SimpleNamespace(id=call_id, org_id=org_id, patient_id=patient_id, caller_phone=PHONE, ended_at=None)
    appt_res = MagicMock()
    appt_res.scalar_one_or_none.return_value = appt
    patient_res = MagicMock()
    patient_res.scalar_one_or_none.return_value = patient
    db = SimpleNamespace(
        execute=AsyncMock(side_effect=[appt_res, patient_res]),
        scalar=AsyncMock(return_value=call),
        get=AsyncMock(return_value=call),
        commit=AsyncMock(),
    )
    with patch.object(handler, "cancel_clinic_appointment", new_callable=AsyncMock) as cancel:
        response = await handler._cancel(
            {"appointment_id": str(appt_id)},
            db,
            org_id,
            None,
            PHONE,
            call_id,
        )
    assert response["status"] == "cancelled"
    cancel.assert_awaited_once_with(db, org_id, appt_id, "Patient request via voice", actor_call_id=call_id)
