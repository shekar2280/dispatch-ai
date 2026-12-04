from datetime import date, timedelta
from uuid import uuid4

import pytest

DOCTOR_ONLY = [
    ("get", "/api/v1/appointments/analytics", None),
    ("get", "/api/v1/appointments/revenue", None),
    ("get", "/api/v1/appointments/analytics/data", None),
    ("get", "/api/v1/appointments/revenue/data", None),
    ("get", f"/api/v1/appointments/billing/daily-reconciliation?target_date={date.today()}", None),
    ("post", "/api/v1/team/invites", {"email": "new.staff@example.com", "role": "receptionist"}),
    ("patch", "/api/v1/org/me", {"name": "Renamed by receptionist"}),
    ("put", "/api/v1/org/me/hours", {"hours": []}),
    (
        "post",
        "/api/v1/org/me/exceptions",
        {
            "starts_on": str(date.today() + timedelta(days=3)),
            "ends_on": str(date.today() + timedelta(days=3)),
            "is_closed": True,
        },
    ),
]

PLATFORM_ADMIN_ONLY = [
    ("get", "/api/v1/admin/command-center"),
    ("get", "/api/v1/admin/clinics"),
    ("get", "/api/v1/admin/calls"),
    ("get", "/api/v1/admin/health"),
    ("get", "/api/v1/admin/costs"),
    ("get", "/api/v1/admin/inbox"),
    ("get", "/api/v1/admin/audit"),
]

CLINIC_READS = [
    "/api/v1/auth/me",
    "/api/v1/org/me",
    "/api/v1/appointments",
    "/api/v1/appointments/queue",
    "/api/v1/appointments/doctors",
    "/api/v1/appointments/dashboard/live",
    "/api/v1/patients/",
    "/api/v1/team",
    "/api/v1/calls/allowance",
]


@pytest.mark.parametrize(("method", "path", "body"), DOCTOR_ONLY)
async def test_receptionist_is_refused_doctor_only_actions(make_clinic, client_for, method, path, body):
    clinic = await make_clinic()
    response = await client_for(clinic.receptionist).request(method, path, json=body)
    assert response.status_code == 403, f"{method.upper()} {path} -> {response.status_code} {response.text}"


@pytest.mark.parametrize(("method", "path"), PLATFORM_ADMIN_ONLY)
async def test_clinic_doctor_is_refused_platform_admin_routes(make_clinic, client_for, method, path):
    clinic = await make_clinic()
    response = await client_for(clinic.doctor).request(method, path)
    assert response.status_code in (401, 403), f"{path} -> {response.status_code}"


@pytest.mark.parametrize("path", CLINIC_READS)
async def test_anonymous_requests_are_rejected(client_for, path):
    response = await client_for(None).get(path)
    assert response.status_code == 401, f"{path} -> {response.status_code}"


@pytest.mark.parametrize("path", CLINIC_READS)
async def test_staff_can_read_their_clinic(make_clinic, client_for, path):
    clinic = await make_clinic()
    for user in (clinic.doctor, clinic.receptionist):
        response = await client_for(user).get(path)
        assert response.status_code == 200, f"{user.role} {path} -> {response.status_code} {response.text}"


async def test_deactivated_staff_lose_access(make_clinic, client_for, db):
    clinic = await make_clinic()
    clinic.receptionist.is_active = False
    db.add(clinic.receptionist)
    await db.commit()
    response = await client_for(clinic.receptionist).get("/api/v1/appointments/queue")
    assert response.status_code == 403


async def test_unknown_account_is_refused(client_for):
    from app.models.user import User

    ghost = User(id=uuid4(), email="ghost@example.com", full_name="Ghost", role="doctor")
    response = await client_for(ghost).get("/api/v1/appointments/queue")
    assert response.status_code == 403


async def test_receptionist_cannot_edit_clinical_record(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    visit = (
        await desk.post(
            "/api/v1/appointments/walkin", json={"patient_name": "Hari Prasad", "patient_phone": "+919866666666"}
        )
    ).json()
    for method, path in (
        ("patch", f"/api/v1/appointments/{visit['id']}/clinical"),
        ("patch", f"/api/v1/appointments/{visit['id']}/notes"),
    ):
        response = await desk.request(method, path, json={"notes": "Receptionist edit"})
        assert response.status_code == 403, f"{path} -> {response.status_code}"
    doctor = client_for(clinic.doctor)
    response = await doctor.patch(f"/api/v1/appointments/{visit['id']}/clinical", json={"notes": "Fever for 2 days"})
    assert response.status_code == 200
