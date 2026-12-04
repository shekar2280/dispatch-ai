from sqlalchemy import func, select

from app.models.appointment import Appointment
from app.models.payment import Payment


async def _completed_visit(clinic, client_for):
    desk = client_for(clinic.receptionist)
    visit = (
        await desk.post(
            "/api/v1/appointments/walkin", json={"patient_name": "Gita Rao", "patient_phone": "+919855555555"}
        )
    ).json()
    assert (await desk.post(f"/api/v1/appointments/{visit['id']}/complete")).status_code == 200
    return visit


async def test_other_clinic_cannot_collect_fee_or_rewrite_bill(make_clinic, client_for, db):
    clinic_a = await make_clinic("Clinic A")
    clinic_b = await make_clinic("Clinic B")
    visit = await _completed_visit(clinic_a, client_for)

    response = await client_for(clinic_b.receptionist).patch(
        f"/api/v1/appointments/{visit['id']}/collect-fee",
        json={"amount_received": 1, "bill_items": [{"name": "Injected", "price": 1, "qty": 1}]},
    )
    assert response.status_code == 404

    stored = await db.get(Appointment, visit["id"])
    assert all(item.get("name") != "Injected" for item in stored.bill_items or [])
    payments = await db.scalar(select(func.count()).select_from(Payment).where(Payment.appointment_id == visit["id"]))
    assert payments == 0


async def test_other_clinic_cannot_read_or_change_a_visit(make_clinic, client_for):
    clinic_a = await make_clinic("Clinic A")
    clinic_b = await make_clinic("Clinic B")
    visit = await _completed_visit(clinic_a, client_for)
    intruder = client_for(clinic_b.doctor)
    path = f"/api/v1/appointments/{visit['id']}"

    for method, url, body in [
        ("get", path, None),
        ("get", f"{path}/events", None),
        ("get", f"{path}/payments", None),
        ("get", f"{path}/clinical", None),
        ("patch", f"{path}/clinical", {"notes": "tampered"}),
        ("post", f"{path}/arrive", None),
        ("post", f"{path}/complete", None),
        ("post", f"{path}/cancel", {"reason": "tampered"}),
        ("post", f"{path}/no-show", None),
    ]:
        response = await intruder.request(method, url, json=body)
        assert response.status_code in (403, 404), f"{method.upper()} {url} -> {response.status_code} {response.text}"


async def test_patient_lists_only_show_own_clinic(make_clinic, client_for):
    clinic_a = await make_clinic("Clinic A")
    clinic_b = await make_clinic("Clinic B")
    await _completed_visit(clinic_a, client_for)

    for path in (
        "/api/v1/patients/",
        "/api/v1/appointments",
        "/api/v1/appointments/patients",
        "/api/v1/appointments/queue",
    ):
        response = await client_for(clinic_b.doctor).get(path)
        assert response.status_code == 200, f"{path}: {response.text}"
        assert "Gita Rao" not in response.text, path


async def test_patient_lookup_by_phone_is_scoped_to_clinic(make_clinic, client_for):
    clinic_a = await make_clinic("Clinic A")
    clinic_b = await make_clinic("Clinic B")
    await _completed_visit(clinic_a, client_for)

    response = await client_for(clinic_b.receptionist).get(
        "/api/v1/appointments/patient-lookup", params={"phone": "+919855555555"}
    )
    assert response.status_code == 200
    assert "Gita Rao" not in response.text
