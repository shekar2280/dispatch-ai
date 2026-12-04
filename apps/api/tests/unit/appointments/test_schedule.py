from datetime import date, datetime, time
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.models.clinic_exception import ClinicException
from app.models.organization import Organization
from app.services.appointments.schedule import get_open_windows, is_open_now


@pytest.mark.asyncio
async def test_schedule_availability_and_exceptions(db_session):
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="Availability Clinic",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
        weekly_hours={"0": [["16:00", "20:00"], ["09:00", "13:00"]]},
    )
    db_session.add(org)
    await db_session.commit()

    monday = date(2026, 11, 23)
    windows = await get_open_windows(db_session, org, monday)
    assert len(windows) == 2
    assert windows[0] == (time(9, 0), time(13, 0))
    assert windows[1] == (time(16, 0), time(20, 0))

    closure = ClinicException(
        org_id=org_id,
        starts_on=monday,
        ends_on=monday,
        is_closed=True,
        note="Emergency maintenance",
    )
    db_session.add(closure)
    await db_session.commit()

    closed_windows = await get_open_windows(db_session, org, monday)
    assert len(closed_windows) == 0

    sunday = date(2026, 11, 22)
    sunday_windows_before = await get_open_windows(db_session, org, sunday)
    assert len(sunday_windows_before) == 0

    extra_shift = ClinicException(
        org_id=org_id,
        starts_on=sunday,
        ends_on=sunday,
        is_closed=False,
        opens_at=time(10, 0),
        closes_at=time(14, 0),
        note="Special Sunday shift",
    )
    db_session.add(extra_shift)
    await db_session.commit()

    sunday_windows_after = await get_open_windows(db_session, org, sunday)
    assert len(sunday_windows_after) == 1
    assert sunday_windows_after[0] == (time(10, 0), time(14, 0))


@pytest.mark.asyncio
async def test_is_open_now_timezones(db_session):
    weekday_k = datetime.now(ZoneInfo("Asia/Kolkata")).weekday()
    org_kolkata = Organization(
        id=uuid4(),
        name="Kolkata Clinic",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
        weekly_hours={str(weekday_k): [["00:00", "23:59"]]},
    )
    org_ny = Organization(
        id=uuid4(), name="NY Clinic", timezone="America/New_York", currency_code="INR", country_code="IN"
    )
    db_session.add_all([org_kolkata, org_ny])
    await db_session.commit()

    assert await is_open_now(db_session, org_kolkata) is True
    assert await is_open_now(db_session, org_ny) is False
