from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.voice_admission import admit_voice_call
from app.models.call import Call


async def _walk_in(client, name, phone):
    res = await client.post("/api/v1/appointments/walkin", json={"patient_name": name, "patient_phone": phone})
    assert res.status_code == 201, res.text
    return res.json()


async def test_weekly_hours_round_trip_on_organization(make_clinic, client_for):
    clinic = await make_clinic()
    doctor = client_for(clinic.doctor)

    saved = await doctor.put(
        "/api/v1/org/me/hours",
        json={
            "hours": [
                {"weekday": 0, "opens_at": "17:00", "closes_at": "20:30"},
                {"weekday": 0, "opens_at": "09:00", "closes_at": "13:00"},
                {"weekday": 5, "opens_at": "10:00", "closes_at": "14:00"},
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    rows = (await doctor.get("/api/v1/org/me/hours")).json()
    assert [(r["weekday"], r["opens_at"], r["closes_at"]) for r in rows] == [
        (0, "09:00:00", "13:00:00"),
        (0, "17:00:00", "20:30:00"),
        (5, "10:00:00", "14:00:00"),
    ]

    overlap = await doctor.put(
        "/api/v1/org/me/hours",
        json={
            "hours": [
                {"weekday": 1, "opens_at": "09:00", "closes_at": "13:00"},
                {"weekday": 1, "opens_at": "12:00", "closes_at": "15:00"},
            ]
        },
    )
    assert overlap.status_code == 422
    assert len((await doctor.get("/api/v1/org/me/hours")).json()) == 3


async def test_leave_collisions_counts_active_appointments(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    await _walk_in(desk, "Collision Patient", "+919871111111")

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    res = await desk.get(
        "/api/v1/appointments/leave-collisions",
        params={"start_date": today.isoformat(), "end_date": today.isoformat()},
    )
    assert res.status_code == 200, res.text
    assert res.json() == {"count": 1}

    tomorrow = (today + timedelta(days=1)).isoformat()
    empty = await desk.get(
        "/api/v1/appointments/leave-collisions", params={"start_date": tomorrow, "end_date": tomorrow}
    )
    assert empty.json() == {"count": 0}

    backwards = await desk.get(
        "/api/v1/appointments/leave-collisions", params={"start_date": tomorrow, "end_date": today.isoformat()}
    )
    assert backwards.status_code == 422


async def test_skip_moves_patient_to_end_of_queue_and_is_audited(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    first = await _walk_in(desk, "First Patient", "+919872222221")
    second = await _walk_in(desk, "Second Patient", "+919872222222")

    queue_before = [a["id"] for a in (await desk.get("/api/v1/appointments/queue")).json()]
    assert queue_before.index(first["id"]) < queue_before.index(second["id"])

    skipped = await desk.post(f"/api/v1/appointments/{first['id']}/requeue")
    assert skipped.status_code == 200, skipped.text

    queue_after = [a["id"] for a in (await desk.get("/api/v1/appointments/queue")).json()]
    assert queue_after.index(second["id"]) < queue_after.index(first["id"])

    events = (await desk.get(f"/api/v1/appointments/{first['id']}/events")).json()
    event_types = [e["event_type"] for e in (events if isinstance(events, list) else events.get("events", []))]
    assert "requeued" in event_types

    await client_for(clinic.doctor).post(f"/api/v1/appointments/{second['id']}/complete")
    assert (await desk.post(f"/api/v1/appointments/{second['id']}/requeue")).status_code == 400


async def test_clinical_records_save_load_and_stay_doctor_only(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    doctor = client_for(clinic.doctor)
    visit = await _walk_in(desk, "Clinical Patient", "+919873333333")

    rx = {
        "diagnosis": "Acute bronchitis",
        "follow_up_date": "2026-12-10",
        "items": [{"medicine_name": "Amoxicillin", "dosage": "500mg", "frequency": "1-0-1", "duration": "5 days"}],
    }
    saved = await doctor.patch(
        f"/api/v1/appointments/{visit['id']}/clinical",
        json={"prescription": rx, "vitals": {"bp_systolic": 120, "bp_diastolic": 80}},
    )
    assert saved.status_code == 200, saved.text

    loaded = (await doctor.get(f"/api/v1/appointments/{visit['id']}/clinical")).json()
    assert loaded["prescription"]["diagnosis"] == "Acute bronchitis"
    assert loaded["prescription"]["items"][0]["medicine_name"] == "Amoxicillin"
    assert loaded["vitals"]["bp_systolic"] == 120

    assert (await desk.get(f"/api/v1/appointments/{visit['id']}/clinical")).status_code == 403
    assert (await desk.patch(f"/api/v1/appointments/{visit['id']}/clinical", json={"notes": "x"})).status_code == 403

    patient_id = visit["patient_id"]
    doctor_visits = (await doctor.get(f"/api/v1/patients/{patient_id}/visits")).json()
    assert doctor_visits[0]["prescription"]["diagnosis"] == "Acute bronchitis"
    desk_visits = (await desk.get(f"/api/v1/patients/{patient_id}/visits")).json()
    assert desk_visits[0]["prescription"] is None
    assert desk_visits[0]["vitals"] is None

    pdf = await doctor.get(f"/api/v1/appointments/{visit['id']}/prescription/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert (await desk.get(f"/api/v1/appointments/{visit['id']}/prescription/pdf")).status_code == 403


async def test_dashboard_lists_todays_emergency_calls_and_specialty(make_clinic, client_for, db):
    clinic = await make_clinic(specialty="Pediatrics")
    db.add(
        Call(
            org_id=clinic.org.id,
            caller_phone="+919874444444",
            started_at=datetime.now(UTC),
            outcome="emergency",
            summary="Child has high fever and is unresponsive",
        )
    )
    db.add(
        Call(
            org_id=clinic.org.id,
            caller_phone="+919874444445",
            started_at=datetime.now(UTC),
            outcome="booking",
        )
    )
    await db.commit()

    live = (await client_for(clinic.doctor).get("/api/v1/appointments/dashboard/live")).json()
    assert live["specialty"] == "Pediatrics"
    assert [c["caller_phone"] for c in live["emergency_callbacks"]] == ["+919874444444"]
    assert "unresponsive" in live["emergency_callbacks"][0]["emergency_reason"]


async def test_doctor_can_rename_themselves_with_validation(make_clinic, client_for):
    clinic = await make_clinic()
    doctor = client_for(clinic.doctor)

    renamed = await doctor.patch("/api/v1/auth/me", json={"full_name": "  Dr. Priya   Patel "})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["full_name"] == "Dr. Priya Patel"
    me = (await doctor.get("/api/v1/auth/me")).json()
    assert me["user"]["full_name"] == "Dr. Priya Patel"

    assert (await doctor.patch("/api/v1/auth/me", json={"full_name": "<script>"})).status_code == 422


async def test_voice_kill_switch_and_platform_daily_cap(make_clinic, db, monkeypatch):
    clinic = await make_clinic()
    org_id = clinic.org.id
    from uuid import uuid4

    monkeypatch.setattr(settings, "VOICE_ENABLED", False)
    with pytest.raises(HTTPException) as disabled:
        await admit_voice_call(db, org_id, uuid4(), "+919875555555")
    assert disabled.value.status_code == 503
    assert disabled.value.headers["X-Admission-Reason"] == "voice_disabled"
    await db.rollback()

    monkeypatch.setattr(settings, "VOICE_ENABLED", True)
    db.add(
        Call(
            org_id=org_id,
            caller_phone="+919875555556",
            started_at=datetime.now(UTC),
            ended_at=datetime.now(UTC),
            duration_seconds=settings.VOICE_GLOBAL_DAILY_SECONDS,
        )
    )
    await db.commit()
    with pytest.raises(HTTPException) as capped:
        await admit_voice_call(db, org_id, uuid4(), "+919875555557")
    assert capped.value.headers["X-Admission-Reason"] == "platform_daily_limit"
    await db.rollback()
