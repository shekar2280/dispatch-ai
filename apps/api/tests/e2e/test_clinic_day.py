from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

CLINIC_TZ = ZoneInfo("Asia/Kolkata")


def _later_today() -> datetime:
    now = datetime.now(CLINIC_TZ)
    slot = (now + timedelta(minutes=45)).replace(second=0, microsecond=0)
    slot = slot.replace(minute=(slot.minute // 15) * 15)
    if slot.date() == now.date():
        return slot
    late_today = now.replace(hour=23, minute=45, second=0, microsecond=0)
    if late_today > now:
        return late_today
    return now.replace(hour=23, minute=30, second=0, microsecond=0) + timedelta(days=1)


def _tomorrow_at(hour: int) -> datetime:
    local = datetime.now(CLINIC_TZ) + timedelta(days=1)
    return local.replace(hour=hour, minute=0, second=0, microsecond=0)


async def test_booked_patient_full_visit_from_booking_to_receipt(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    doctor = client_for(clinic.doctor)
    hours_res = await doctor.put(
        "/api/v1/org/me/hours",
        json={"hours": [{"weekday": day, "opens_at": "00:00:00", "closes_at": "23:59:00"} for day in range(7)]},
    )
    assert hours_res.status_code == 200, hours_res.text

    today_local = datetime.now(CLINIC_TZ).date()
    slots = await desk.get(
        "/api/v1/appointments/slots", params={"date": today_local.isoformat(), "doctor_id": str(clinic.doctor.id)}
    )
    assert slots.status_code == 200, slots.text
    available = [s for s in slots.json().get("slots", []) if s.get("available")]
    if available:
        slot = datetime.fromisoformat(available[-1]["scheduled_at"]).astimezone(CLINIC_TZ)
        same_day = True
    else:
        slot = _tomorrow_at(10)
        same_day = False

    booking = await desk.post(
        "/api/v1/appointments/book",
        json={
            "patient_name": "Priya Sharma",
            "patient_phone": "+919877777777",
            "scheduled_at": slot.isoformat(),
            "doctor_id": str(clinic.doctor.id),
            "chief_complaint": "Fever and cough",
        },
    )
    assert booking.status_code == 201, booking.text
    visit = booking.json()
    assert visit["status"] == "scheduled"
    assert visit["patient_name"] == "Priya Sharma"
    assert visit["chief_complaint"] == "Fever and cough"
    visit_url = f"/api/v1/appointments/{visit['id']}"

    duplicate = await desk.post(
        "/api/v1/appointments/book",
        json={
            "patient_name": "Other Person",
            "patient_phone": "+919888888888",
            "scheduled_at": slot.isoformat(),
            "doctor_id": str(clinic.doctor.id),
        },
    )
    assert duplicate.status_code == 409, duplicate.text

    early_payment = await desk.patch(f"{visit_url}/collect-fee", json={"amount_received": 100})
    assert early_payment.status_code == 400

    arrived = await desk.post(f"{visit_url}/arrive")
    if not same_day:
        assert arrived.status_code == 400
        return
    assert arrived.status_code == 200, arrived.text
    assert arrived.json()["status"] == "arrived"
    queue = (await desk.get("/api/v1/appointments/queue")).json()
    assert visit["id"] in [row["id"] for row in queue]

    clinical = await doctor.patch(
        f"{visit_url}/clinical",
        json={
            "notes": "Viral fever. Rest and fluids.",
            "vitals": {"bp": "118/76", "pulse": 88, "temp_c": 38.4},
            "prescription": [{"medicine": "Paracetamol 500mg", "dosage": "1 tab", "frequency": "TDS", "days": 3}],
        },
    )
    assert clinical.status_code == 200, clinical.text
    assert (await doctor.get(f"{visit_url}/clinical")).json()["vitals"]["pulse"] == 88

    completed = await doctor.post(f"{visit_url}/complete")
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert visit["id"] not in [row["id"] for row in (await desk.get("/api/v1/appointments/queue")).json()]

    bill = [{"name": "Consultation", "price": 500, "qty": 1}, {"name": "CBC test", "price": 300, "qty": 1}]
    partial = await desk.patch(
        f"{visit_url}/collect-fee",
        json={"amount_received": 500, "method": "Cash", "bill_items": bill, "idempotency_key": "pay-1"},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["total_fee"] == 800.0
    assert partial.json()["balance_due"] == 300.0
    assert partial.json()["payment_status"] == "pending"

    overpay = await desk.patch(
        f"{visit_url}/collect-fee", json={"amount_received": 301, "method": "UPI", "idempotency_key": "pay-2"}
    )
    assert overpay.status_code == 422

    settled = await desk.patch(
        f"{visit_url}/collect-fee",
        json={"amount_received": 300, "method": "UPI", "reference": "UPI-778812", "idempotency_key": "pay-3"},
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["balance_due"] == 0.0
    assert settled.json()["payment_status"] == "paid"

    receipts = (await desk.get(f"{visit_url}/payments")).json()
    assert [(r["amount"], r["method"]) for r in receipts] == [(500.0, "Cash"), (300.0, "UPI")]
    assert receipts[1]["reference"] == "UPI-778812"
    assert all(r["received_by"] == str(clinic.receptionist.id) for r in receipts)

    events = (await desk.get(f"{visit_url}/events")).json()
    event_types = [e["event_type"] for e in (events if isinstance(events, list) else events["events"])]
    assert {"booked", "arrived", "completed"} <= set(event_types)

    today = datetime.now(CLINIC_TZ).date().isoformat()
    reconciliation = await doctor.get(
        "/api/v1/appointments/billing/daily-reconciliation", params={"target_date": today}
    )
    assert reconciliation.status_code == 200, reconciliation.text
    assert "800" in reconciliation.text


async def test_walk_in_is_queued_immediately_and_can_be_seen(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)

    walk_in = await desk.post(
        "/api/v1/appointments/walkin",
        json={"patient_name": "Mohan Lal", "patient_phone": "+919899999999", "doctor_id": str(clinic.doctor.id)},
    )
    assert walk_in.status_code == 201, walk_in.text
    assert walk_in.json()["arrived_at"] is not None
    queue_ids = [row["id"] for row in (await desk.get("/api/v1/appointments/queue")).json()]
    assert walk_in.json()["id"] in queue_ids

    done = await client_for(clinic.doctor).post(f"/api/v1/appointments/{walk_in.json()['id']}/complete")
    assert done.status_code == 200


async def test_cancel_frees_the_slot_for_someone_else(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    slot = _tomorrow_at(11).isoformat()
    payload = {"scheduled_at": slot, "doctor_id": str(clinic.doctor.id)}

    first = await desk.post(
        "/api/v1/appointments/book", json={**payload, "patient_name": "Ramesh Gupta", "patient_phone": "+919810101010"}
    )
    assert first.status_code == 201, first.text
    cancelled = await desk.post(
        f"/api/v1/appointments/{first.json()['id']}/cancel", json={"reason": "Patient travelling"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancellation_reason"] == "Patient travelling"

    again = await desk.post(
        "/api/v1/appointments/book", json={**payload, "patient_name": "Neha Verma", "patient_phone": "+919820202020"}
    )
    assert again.status_code == 201, again.text

    no_payment = await desk.patch(
        f"/api/v1/appointments/{first.json()['id']}/collect-fee", json={"amount_received": 100}
    )
    assert no_payment.status_code == 400


async def test_reschedule_moves_the_booking(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    original = await desk.post(
        "/api/v1/appointments/book",
        json={
            "patient_name": "Farah Khan",
            "patient_phone": "+919830303030",
            "scheduled_at": _tomorrow_at(9).isoformat(),
            "doctor_id": str(clinic.doctor.id),
        },
    )
    assert original.status_code == 201, original.text
    new_time = _tomorrow_at(15)

    moved = await desk.post(
        f"/api/v1/appointments/{original.json()['id']}/reschedule", json={"scheduled_at": new_time.isoformat()}
    )
    assert moved.status_code == 200, moved.text
    assert datetime.fromisoformat(moved.json()["scheduled_at"]) == new_time

    reused = await desk.post(
        "/api/v1/appointments/book",
        json={
            "patient_name": "Joseph Mathew",
            "patient_phone": "+919840404040",
            "scheduled_at": _tomorrow_at(9).isoformat(),
            "doctor_id": str(clinic.doctor.id),
        },
    )
    assert reused.status_code == 201, reused.text
    events = (await desk.get(f"/api/v1/appointments/{original.json()['id']}/events")).json()
    event_types = [e["event_type"] for e in (events if isinstance(events, list) else events["events"])]
    assert "rescheduled" in event_types


async def test_returning_patient_is_recognised_and_history_kept(make_clinic, client_for):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    phone = "+919850505050"
    first = (
        await desk.post("/api/v1/appointments/walkin", json={"patient_name": "Lakshmi Iyer", "patient_phone": phone})
    ).json()
    await client_for(clinic.doctor).post(f"/api/v1/appointments/{first['id']}/complete")
    second = (
        await desk.post("/api/v1/appointments/walkin", json={"patient_name": "Lakshmi Iyer", "patient_phone": phone})
    ).json()
    assert second["patient_id"] == first["patient_id"]

    history = await desk.get(f"/api/v1/patients/{first['patient_id']}/visits")
    assert history.status_code == 200, history.text
    assert len(history.json() if isinstance(history.json(), list) else history.json()["visits"]) == 2
