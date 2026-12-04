from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


async def test_time_without_offset_is_read_in_the_clinic_timezone(make_clinic, client_for):
    clinic = await make_clinic("Manhattan Clinic", timezone="America/New_York", country_code="US", currency_code="USD")
    desk = client_for(clinic.receptionist)
    day = (datetime.now(NEW_YORK) + timedelta(days=2)).date()

    booked = await desk.post(
        "/api/v1/appointments/book",
        json={
            "patient_name": "Emily Clark",
            "patient_phone": "+12125550101",
            "scheduled_at": f"{day}T10:00:00",
            "doctor_id": str(clinic.doctor.id),
        },
    )
    assert booked.status_code == 201, booked.text
    stored = datetime.fromisoformat(booked.json()["scheduled_at"]).astimezone(NEW_YORK)
    assert (stored.date(), stored.hour, stored.minute) == (day, 10, 0)

    moved = await desk.post(
        f"/api/v1/appointments/{booked.json()['id']}/reschedule", json={"scheduled_at": f"{day}T15:30:00"}
    )
    assert moved.status_code == 200, moved.text
    stored = datetime.fromisoformat(moved.json()["scheduled_at"]).astimezone(NEW_YORK)
    assert (stored.hour, stored.minute) == (15, 30)


async def test_time_with_offset_is_kept_exactly(make_clinic, client_for):
    clinic = await make_clinic("Manhattan Clinic", timezone="America/New_York", country_code="US", currency_code="USD")
    day = (datetime.now(NEW_YORK) + timedelta(days=2)).date()
    exact = datetime(day.year, day.month, day.day, 14, 0, tzinfo=ZoneInfo("UTC"))

    booked = await client_for(clinic.receptionist).post(
        "/api/v1/appointments/book",
        json={
            "patient_name": "Noah Brown",
            "patient_phone": "+12125550102",
            "scheduled_at": exact.isoformat(),
            "doctor_id": str(clinic.doctor.id),
        },
    )
    assert booked.status_code == 201, booked.text
    assert datetime.fromisoformat(booked.json()["scheduled_at"]) == exact
