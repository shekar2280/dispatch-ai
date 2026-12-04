from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.models.clinic_exception import ClinicException
from app.models.organization import Organization
from app.services.appointments.queue import GRACE_MINUTES, queue_sort_key
from app.services.appointments.schedule import lock_and_verify_slot

IST = ZoneInfo("Asia/Kolkata")
ALL_WEEK = {str(d): [["09:00", "13:00"], ["17:00", "20:00"]] for d in range(7)}


def _clinic(db_session, weekly_hours=ALL_WEEK):
    org = Organization(
        id=uuid4(),
        name="Hours Clinic",
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
        slot_minutes=30,
        patients_per_slot=1,
        buffer_minutes=0,
        weekly_hours=weekly_hours,
    )
    db_session.add(org)
    return org


def _at(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=IST).astimezone(UTC)


@pytest.mark.asyncio
async def test_slot_inside_opening_hours_is_accepted(db_session):
    org = _clinic(db_session)
    await db_session.flush()
    day = date.today() + timedelta(days=2)
    ok, reason = await lock_and_verify_slot(db_session, org, _at(day, 10))
    assert ok, reason


@pytest.mark.asyncio
async def test_slot_outside_opening_hours_is_rejected(db_session):
    org = _clinic(db_session)
    await db_session.flush()
    day = date.today() + timedelta(days=2)
    for hh, mm in ((14, 0), (12, 45), (21, 0)):
        ok, reason = await lock_and_verify_slot(db_session, org, _at(day, hh, mm))
        assert not ok
        assert "opening hours" in reason


@pytest.mark.asyncio
async def test_slot_on_closure_day_is_rejected(db_session):
    org = _clinic(db_session)
    day = date.today() + timedelta(days=3)
    db_session.add(ClinicException(org_id=org.id, starts_on=day, ends_on=day + timedelta(days=2), is_closed=True))
    await db_session.flush()
    ok, reason = await lock_and_verify_slot(db_session, org, _at(day + timedelta(days=1), 10))
    assert not ok
    assert "closed" in reason


def _appt(*, source="staff", scheduled=None, arrived=None):
    return SimpleNamespace(source=source, scheduled_at=scheduled, arrived_at=arrived, created_at=arrived)


def test_queue_is_fair_between_walk_ins_booked_and_carry_over():
    day = date.today()
    day_start = datetime.combine(day, time.min, tzinfo=IST).astimezone(UTC)
    walk_in_early = _appt(source="walk_in", scheduled=_at(day, 9), arrived=_at(day, 9, 5))
    booked_on_time = _appt(scheduled=_at(day, 10), arrived=_at(day, 9, 58))
    walk_in_later = _appt(source="walk_in", scheduled=_at(day, 10, 1), arrived=_at(day, 10, 1))
    booked_very_early = _appt(scheduled=_at(day, 18), arrived=_at(day, 9, 0))
    booked_late = _appt(scheduled=_at(day, 9, 30), arrived=_at(day, 9, 30) + timedelta(minutes=GRACE_MINUTES + 20))
    carry_over = _appt(scheduled=_at(day - timedelta(days=1), 19), arrived=_at(day - timedelta(days=1), 19))
    ordered = sorted(
        [booked_very_early, walk_in_later, booked_late, booked_on_time, carry_over, walk_in_early],
        key=lambda a: queue_sort_key(a, day_start),
    )
    assert ordered == [carry_over, walk_in_early, booked_on_time, walk_in_later, booked_late, booked_very_early]
