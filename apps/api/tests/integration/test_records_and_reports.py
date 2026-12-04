from datetime import datetime
from zoneinfo import ZoneInfo


async def _paid_visit(clinic, client_for, amount=500, name="Report Patient", phone="+919861111111"):
    desk = client_for(clinic.receptionist)
    visit = (await desk.post("/api/v1/appointments/walkin", json={"patient_name": name, "patient_phone": phone})).json()
    await client_for(clinic.doctor).post(f"/api/v1/appointments/{visit['id']}/complete")
    paid = await desk.patch(
        f"/api/v1/appointments/{visit['id']}/collect-fee",
        json={
            "amount_received": amount,
            "payment_method": "Cash",
            "bill_items": [{"name": "Consultation", "price": amount, "qty": 1}],
        },
    )
    assert paid.status_code == 200, paid.text
    return visit


async def test_patient_records_are_created_in_the_callers_clinic(make_clinic, client_for):
    clinic = await make_clinic()
    other = await make_clinic("Other")
    desk = client_for(clinic.receptionist)

    created = await desk.post(
        "/api/v1/patients/",
        json={"full_name": "Arjun Reddy", "phone": "+919862222222", "gender": "male", "org_id": str(other.org.id)},
    )
    assert created.status_code == 201, created.text
    patient = created.json()
    assert patient["org_id"] == str(clinic.org.id)

    duplicate = await desk.post("/api/v1/patients/", json={"full_name": "arjun reddy", "phone": "+919862222222"})
    assert duplicate.status_code == 409

    sibling = await desk.post("/api/v1/patients/", json={"full_name": "Anjali Reddy", "phone": "+919862222222"})
    assert sibling.status_code == 201

    desk_note_attempt = await desk.put(f"/api/v1/patients/{patient['id']}", json={"notes": "Allergic to penicillin"})
    assert desk_note_attempt.status_code == 403

    updated = await client_for(clinic.doctor).put(
        f"/api/v1/patients/{patient['id']}", json={"notes": "Allergic to penicillin"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["notes"] == "Allergic to penicillin"

    fetched = await desk.get(f"/api/v1/patients/{patient['id']}")
    assert fetched.json()["full_name"] == "Arjun Reddy"

    assert (await client_for(other.receptionist).get(f"/api/v1/patients/{patient['id']}")).status_code == 404
    assert (
        await client_for(other.doctor).put(f"/api/v1/patients/{patient['id']}", json={"notes": "x"})
    ).status_code == 404


async def test_doctor_reports_reflect_collected_money(make_clinic, client_for):
    clinic = await make_clinic()
    await _paid_visit(clinic, client_for, amount=500, phone="+919863333331")
    await _paid_visit(clinic, client_for, amount=250, name="Second Patient", phone="+919863333332")
    doctor = client_for(clinic.doctor)

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    reconciliation = await doctor.get(
        "/api/v1/appointments/billing/daily-reconciliation", params={"target_date": today}
    )
    assert reconciliation.status_code == 200, reconciliation.text
    assert "750" in reconciliation.text

    for path in (
        "/api/v1/appointments/revenue",
        "/api/v1/appointments/revenue/data",
        "/api/v1/appointments/analytics",
        "/api/v1/appointments/analytics/data",
        "/api/v1/appointments/dashboard/live",
    ):
        response = await doctor.get(path)
        assert response.status_code == 200, f"{path}: {response.text}"

    revenue = (await doctor.get("/api/v1/appointments/revenue/data")).text
    assert "750" in revenue


async def test_live_dashboard_hides_clinical_notes_from_reception(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    visit = (
        await desk.post(
            "/api/v1/appointments/walkin", json={"patient_name": "Private Patient", "patient_phone": "+919864444444"}
        )
    ).json()
    await client_for(clinic.doctor).patch(
        f"/api/v1/appointments/{visit['id']}/clinical", json={"notes": "CONFIDENTIAL-DIAGNOSIS"}
    )

    doctor_view = await client_for(clinic.doctor).get("/api/v1/appointments/dashboard/live")
    reception_view = await desk.get("/api/v1/appointments/dashboard/live")
    assert doctor_view.status_code == reception_view.status_code == 200
    assert "CONFIDENTIAL-DIAGNOSIS" not in reception_view.text


async def test_platform_admin_sees_all_clinics(make_clinic, make_user, client_for):
    clinic = await make_clinic("Admin Visible Clinic")
    admin = await make_user(None, None, "platform-admin", platform_admin=True)
    staff = client_for(admin)

    for path in (
        "/api/v1/admin/command-center",
        "/api/v1/admin/health",
        "/api/v1/admin/calls",
        "/api/v1/admin/voice-quality",
        "/api/v1/admin/costs",
        "/api/v1/admin/clinics/funnel",
        "/api/v1/admin/inbox",
        "/api/v1/admin/audit",
        "/api/v1/admin/data",
    ):
        response = await staff.get(path, params={"range": "30d"})
        assert response.status_code == 200, f"{path}: {response.text}"
    listing = await staff.get("/api/v1/admin/clinics", params={"q": "Admin Visible"})
    assert listing.status_code == 200, listing.text
    assert str(clinic.org.id) in listing.text
    detail = await staff.get(f"/api/v1/admin/clinics/{clinic.org.id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["team"], detail.text
    found = await staff.get("/api/v1/admin/search", params={"q": "Admin Visible"})
    assert any(hit["kind"] == "clinic" for hit in found.json()["hits"])
    granted = await staff.post(
        f"/api/v1/admin/clinics/{clinic.org.id}/actions",
        json={"action": "grant_minutes", "minutes": 10, "reason": "Integration check"},
    )
    assert granted.status_code == 200, granted.text
    assert granted.json()["actions"][0]["action"] == "grant_minutes"


async def test_bill_built_in_the_dashboard_is_charged_once(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    doctor = client_for(clinic.doctor)
    visit = (
        await desk.post(
            "/api/v1/appointments/walkin", json={"patient_name": "Quantity Patient", "patient_phone": "+919865555555"}
        )
    ).json()
    await doctor.post(f"/api/v1/appointments/{visit['id']}/complete")
    dashboard_bill = [
        {"name": "Consultation", "unit_price": 500, "quantity": 1, "amount": 500, "category": "consultation"},
        {"name": "Paracetamol", "unit_price": 30, "quantity": 4, "amount": 120, "category": "medicine"},
    ]

    too_much = await desk.patch(
        f"/api/v1/appointments/{visit['id']}/collect-fee",
        json={"amount_received": 621, "payment_method": "Cash", "bill_items": dashboard_bill},
    )
    assert too_much.status_code == 422

    paid = await desk.patch(
        f"/api/v1/appointments/{visit['id']}/collect-fee",
        json={"amount_received": 620, "payment_method": "Cash", "bill_items": dashboard_bill, "idempotency_key": "q-1"},
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["total_fee"] == 620.0
    assert paid.json()["balance_due"] == 0.0

    detail = (await desk.get(f"/api/v1/appointments/{visit['id']}")).json()
    assert detail["total_fee"] == 620.0
    assert detail["balance_due"] == 0.0

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    report = (
        await doctor.get("/api/v1/appointments/billing/daily-reconciliation", params={"target_date": today})
    ).json()
    assert report["doctor_breakdown"], report
    assert sum(row["billed_revenue"] for row in report["doctor_breakdown"]) == 620.0
