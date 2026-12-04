from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import get_current_user, get_verified_auth_identity
from app.main import app
from app.models.appointment import Appointment
from app.models.call import Call
from app.models.feedback import Feedback
from app.models.organization import Organization
from app.models.patient import Patient
from app.models.subscription import Subscription
from app.models.user import User


def _seed_rbac_data(db_session):
    org_a_id = uuid4()
    org_b_id = uuid4()
    doctor_id = uuid4()
    receptionist_id = uuid4()
    other_doctor_id = uuid4()
    admin_id = uuid4()
    patient_id = uuid4()
    now = datetime.now(UTC)

    org_a = Organization(
        id=org_a_id,
        name="Clinic Alpha",
        phone="+919900000001",
        country_code="IN",
        currency_code="INR",
        timezone="Asia/Kolkata",
        voice_settings={"voice_id": "priya", "greeting": "Hello Alpha"},
        billing_catalog=[{"name": "ECG", "price": 500}],
    )
    org_b = Organization(
        id=org_b_id,
        name="Clinic Beta",
        phone="+919900000002",
        country_code="IN",
        currency_code="INR",
        timezone="Asia/Kolkata",
        voice_settings={"voice_id": "asteria"},
        billing_catalog=[{"name": "X-Ray", "price": 800}],
    )
    sub_a = Subscription(
        org_id=org_a_id,
        plan="trial",
        status="trialing",
        voice_minutes=45,
        voice_seconds_used=120,
        period_ends_at=now + timedelta(days=14),
    )
    doctor = User(
        id=doctor_id,
        org_id=org_a_id,
        email="doc@alpha.test",
        full_name="Dr. Alpha",
        role="doctor",
        is_active=True,
        is_platform_admin=False,
    )
    receptionist = User(
        id=receptionist_id,
        org_id=org_a_id,
        email="desk@alpha.test",
        full_name="Desk Alpha",
        role="receptionist",
        is_active=True,
        is_platform_admin=False,
    )
    other_doctor = User(
        id=other_doctor_id,
        org_id=org_b_id,
        email="doc@beta.test",
        full_name="Dr. Beta",
        role="doctor",
        is_active=True,
        is_platform_admin=False,
    )
    superadmin = User(
        id=admin_id,
        org_id=None,
        email="root@dispatch.test",
        full_name="Platform Admin",
        role=None,
        is_active=True,
        is_platform_admin=True,
    )
    patient = Patient(
        id=patient_id,
        org_id=org_a_id,
        phone="+919800000001",
        full_name="Asha Patient",
    )
    appt = Appointment(
        id=uuid4(),
        org_id=org_a_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=now + timedelta(hours=1),
        status="booked",
        source="clinic",
        chief_complaint="Fever",
        notes="Confidential clinical note",
        vitals={"bp": "120/80"},
        prescription={"meds": ["Paracetamol 500mg"]},
    )
    call = Call(
        id=uuid4(),
        org_id=org_a_id,
        patient_id=patient_id,
        caller_phone="+919800000001",
        outcome="resolved",
        started_at=now - timedelta(minutes=10),
        ended_at=now - timedelta(minutes=8),
        duration_seconds=120,
        transcript=[{"speaker": "patient", "text": "Private symptom transcript"}],
        summary="Patient asked for fever follow-up.",
        recording_path="s3://private-bucket/org-a/call-1.wav",
    )
    doc_feedback = Feedback(
        id=uuid4(),
        org_id=org_a_id,
        user_id=doctor_id,
        category="bug",
        subject="Doctor report",
        message="Doctor private feedback body",
        status="new",
        priority="high",
        awaiting="admin",
        clinic_unread=True,
        last_activity_at=now,
    )
    desk_feedback = Feedback(
        id=uuid4(),
        org_id=org_a_id,
        user_id=receptionist_id,
        category="help",
        subject="Desk report",
        message="Receptionist private feedback body",
        status="new",
        priority="normal",
        awaiting="admin",
        clinic_unread=True,
        last_activity_at=now,
    )

    db_session.session.add_all(
        [
            org_a,
            org_b,
            sub_a,
            doctor,
            receptionist,
            other_doctor,
            superadmin,
            patient,
            appt,
            call,
            doc_feedback,
            desk_feedback,
        ]
    )
    db_session.session.flush()

    return {
        "org_a_id": org_a_id,
        "org_b_id": org_b_id,
        "doctor": doctor,
        "receptionist": receptionist,
        "other_doctor": other_doctor,
        "superadmin": superadmin,
        "appt": appt,
        "call": call,
        "doc_feedback": doc_feedback,
        "desk_feedback": desk_feedback,
    }


@pytest.fixture
def rbac_client(db_session):
    state = _seed_rbac_data(db_session)
    active_user = {"user": state["receptionist"]}

    async def _override_db():
        yield db_session

    async def _override_user():
        return active_user["user"]

    async def _override_identity():
        u = active_user["user"]
        return {"id": u.id, "email": u.email, "full_name": u.full_name}

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    app.dependency_overrides[get_verified_auth_identity] = _override_identity
    try:
        with TestClient(app) as client:
            yield client, state, active_user
    finally:
        app.dependency_overrides.clear()


def test_receptionist_gets_only_operational_fields_and_own_records(rbac_client):
    client, state, active_user = rbac_client
    active_user["user"] = state["receptionist"]

    me = client.get("/api/v1/me")
    assert me.status_code == 200
    assert "voice_settings" not in me.json()["org"]
    assert "billing_catalog" not in me.json()["org"]

    org_me = client.get("/api/v1/org/me")
    assert org_me.status_code == 200
    assert "voice_settings" not in org_me.json()
    assert "billing_catalog" not in org_me.json()

    caps = client.get("/api/v1/org/speech-capabilities")
    assert caps.status_code == 200
    for voice in caps.json()["voices"]:
        assert "provider" not in voice
        assert "model" not in voice

    appts = client.get("/api/v1/appointments")
    assert appts.status_code == 200
    assert len(appts.json()) == 1
    row = appts.json()[0]
    assert row["chief_complaint"] == "Fever"
    assert row["notes"] is None
    assert row["vitals"] is None
    assert row["prescription"] is None

    doctors = client.get("/api/v1/appointments/doctors")
    assert doctors.status_code == 200
    assert doctors.json() == [{"id": str(state["doctor"].id), "name": "Dr. Alpha"}]

    bulk = client.post(
        "/api/v1/appointments/bulk/reschedule",
        json={"appointment_ids": [str(state["appt"].id)], "shift_minutes": 15},
    )
    assert bulk.status_code == 403

    team = client.get("/api/v1/team/")
    assert team.status_code == 200
    assert [u["id"] for u in team.json()["users"]] == [str(state["receptionist"].id)]
    assert team.json()["invites"] == []

    calls = client.get("/api/v1/calls")
    assert calls.status_code == 200
    call_row = calls.json()["calls"][0]
    assert call_row["transcript"] is None
    assert call_row["recording_path"] == "available"
    assert "s3://" not in str(call_row)

    sim = client.post("/api/v1/calls/simulator/start", json={})
    assert sim.status_code == 403

    tok = client.post("/api/v1/calls/token", json={})
    assert tok.status_code == 403

    metrics = client.get("/api/v1/calls/metrics")
    assert metrics.status_code == 403

    assert client.get("/api/v1/feedback/unread-count").status_code == 404
    assert client.get("/api/v1/feedback/mine").status_code == 404
    assert client.get(f"/api/v1/feedback/{state['doc_feedback'].id}").status_code == 404


def test_doctor_gets_clinical_and_org_admin_data_but_not_superadmin_or_other_users_feedback(rbac_client):
    client, state, active_user = rbac_client
    active_user["user"] = state["doctor"]

    me = client.get("/api/v1/me")
    assert me.status_code == 200
    assert "voice_settings" in me.json()["org"]
    assert "billing_catalog" in me.json()["org"]

    org_me = client.get("/api/v1/org/me")
    assert org_me.status_code == 200
    assert "voice_settings" in org_me.json()
    assert "billing_catalog" in org_me.json()

    appts = client.get("/api/v1/appointments")
    assert appts.status_code == 200
    row = appts.json()[0]
    assert row["notes"] == "Confidential clinical note"
    assert row["vitals"] == {"bp": "120/80"}
    assert row["prescription"] == {"meds": ["Paracetamol 500mg"]}

    team = client.get("/api/v1/team/")
    assert team.status_code == 200
    assert len(team.json()["users"]) == 2

    calls = client.get("/api/v1/calls")
    assert calls.status_code == 200
    call_row = calls.json()["calls"][0]
    assert call_row["transcript"] == [{"speaker": "patient", "text": "Private symptom transcript"}]
    assert call_row["recording_path"] == "available"

    assert client.get("/api/v1/feedback/mine").status_code == 404
    assert client.get(f"/api/v1/feedback/{state['desk_feedback'].id}").status_code == 404

    metrics = client.get("/api/v1/calls/metrics")
    assert metrics.status_code == 403

    admin_cc = client.get("/api/v1/admin/command-center")
    assert admin_cc.status_code == 403


def test_cross_tenant_and_superadmin_boundaries(rbac_client):
    client, state, active_user = rbac_client

    active_user["user"] = state["other_doctor"]
    cross_org = client.get(f"/api/v1/org/{state['org_a_id']}")
    assert cross_org.status_code == 403

    cross_fb = client.get(f"/api/v1/feedback/{state['doc_feedback'].id}")
    assert cross_fb.status_code == 404

    active_user["user"] = state["superadmin"]
    metrics = client.get("/api/v1/calls/metrics")
    assert metrics.status_code == 200
