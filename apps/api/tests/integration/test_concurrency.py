import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models.appointment import Appointment
from app.models.payment import Payment


def _next_slot(hours_ahead: int = 30) -> str:
    local = datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(hours=hours_ahead)
    return local.replace(minute=0, second=0, microsecond=0).isoformat()


async def test_two_receptionists_cannot_double_book_one_slot(make_clinic, make_user, client_for, db):
    clinic = await make_clinic()
    second_desk = await make_user(clinic.org.id, "receptionist", "front-desk")
    slot = _next_slot()

    async def book(user, name, phone):
        return await client_for(user).post(
            "/api/v1/appointments/book",
            json={
                "patient_name": name,
                "patient_phone": phone,
                "scheduled_at": slot,
                "doctor_id": str(clinic.doctor.id),
            },
        )

    first, second = await asyncio.gather(
        book(clinic.receptionist, "Ravi Kumar", "+919811111111"),
        book(second_desk, "Sita Menon", "+919822222222"),
    )
    assert sorted([first.status_code, second.status_code]) == [201, 409], (first.text, second.text)
    booked = await db.scalar(
        select(func.count())
        .select_from(Appointment)
        .where(Appointment.org_id == clinic.org.id, Appointment.status == "booked")
    )
    assert booked == 1


async def test_concurrent_fee_collection_never_exceeds_the_bill(make_clinic, client_for, db):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    visit = (
        await desk.post(
            "/api/v1/appointments/walkin", json={"patient_name": "Anil Joshi", "patient_phone": "+919833333333"}
        )
    ).json()
    assert (await desk.post(f"/api/v1/appointments/{visit['id']}/complete")).status_code == 200

    async def pay(amount, reference):
        return await client_for(clinic.receptionist).patch(
            f"/api/v1/appointments/{visit['id']}/collect-fee",
            json={"amount": amount, "method": "Cash", "reference": reference},
        )

    results = await asyncio.gather(*(pay(300, f"till-{n}") for n in range(4)))
    succeeded = [r for r in results if r.status_code == 200]
    assert succeeded, [r.text for r in results]
    for rejected in (r for r in results if r.status_code != 200):
        assert rejected.status_code in (400, 409, 422), rejected.text

    paid = await db.scalar(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.appointment_id == visit["id"])
    )
    assert paid <= 500
    assert len(succeeded) == 1


async def test_retried_payment_with_same_idempotency_key_is_recorded_once(make_clinic, client_for, db):
    clinic = await make_clinic()
    desk = client_for(clinic.receptionist)
    visit = (
        await desk.post(
            "/api/v1/appointments/walkin", json={"patient_name": "Leela Shah", "patient_phone": "+919844444444"}
        )
    ).json()
    await desk.post(f"/api/v1/appointments/{visit['id']}/complete")

    body = {"amount_received": 200, "method": "UPI", "reference": "UPI-RETRY-1", "idempotency_key": "retry-key-1"}
    first = await desk.patch(f"/api/v1/appointments/{visit['id']}/collect-fee", json=body)
    retry = await desk.patch(f"/api/v1/appointments/{visit['id']}/collect-fee", json=body)
    assert first.status_code == 200, first.text
    assert retry.status_code == 200, retry.text
    assert retry.json()["amount_paid"] == 200.0

    count = await db.scalar(select(func.count()).select_from(Payment).where(Payment.appointment_id == visit["id"]))
    assert count == 1


def test_slot_helper_is_in_the_future():
    assert datetime.fromisoformat(_next_slot()) > datetime.now(UTC)
