from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.appointment import Appointment
from app.models.clinic_exception import ClinicException
from app.models.organization import Organization
from app.services.appointments.encounter import get_called_in, mark_completed, set_called_in
from app.services.appointments.schedule import walk_in_block_reason
from app.services.billing.payment import calculate_bill
from app.services.clinic.team import InviteCreateRequest, MemberUpdateRequest

IST = ZoneInfo("Asia/Kolkata")
ALL_WEEK = {str(d): [["09:00", "13:00"], ["17:00", "20:00"]] for d in range(7)}


def _clinic(db_session, weekly_hours=ALL_WEEK):
    org = Organization(
        id=uuid4(),
        name="Desk Clinic",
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
async def test_walk_in_allowed_during_hours_lunch_gap_and_hour_before_open(db_session):
    org = _clinic(db_session)
    await db_session.flush()
    day = date.today()
    for hh, mm in ((8, 15), (10, 0), (14, 30), (19, 59)):
        assert await walk_in_block_reason(db_session, org, _at(day, hh, mm)) is None


@pytest.mark.asyncio
async def test_walk_in_blocked_too_early_after_close_and_on_closure(db_session):
    org = _clinic(db_session)
    await db_session.flush()
    day = date.today()
    assert "before the clinic opens" in await walk_in_block_reason(db_session, org, _at(day, 7, 0))
    assert "closed for today" in await walk_in_block_reason(db_session, org, _at(day, 20, 30))
    db_session.add(ClinicException(org_id=org.id, starts_on=day, ends_on=day, is_closed=True))
    await db_session.flush()
    assert "closed today" in await walk_in_block_reason(db_session, org, _at(day, 10, 0))


@pytest.mark.asyncio
async def test_walk_in_unrestricted_when_hours_not_configured(db_session):
    org = _clinic(db_session, weekly_hours=None)
    await db_session.flush()
    assert await walk_in_block_reason(db_session, org, _at(date.today(), 23, 0)) is None


def test_bill_accepts_amount_only_items_and_rejects_bad_lines():
    total, items = calculate_bill(
        [{"name": "Consultation", "amount": 500}, {"name": "Syrup", "quantity": 2, "unit_price": 45.5}]
    )
    assert total == 591
    assert items[1]["amount"] == 91
    for bad in (
        [{"name": "", "amount": 10}],
        [{"name": "Refund trick", "quantity": 1, "unit_price": -100}],
        [{"name": "Zero qty", "quantity": 0, "unit_price": 10}],
        [{"name": "Bad", "quantity": "abc", "unit_price": 10}],
        [{"name": "Mismatch", "quantity": 2, "unit_price": 10, "amount": 25}],
    ):
        with pytest.raises(HTTPException):
            calculate_bill(bad)


def test_staff_names_are_validated():
    assert InviteCreateRequest(email="a@b.co", full_name="  Asha   Rao ").full_name == "Asha Rao"
    assert InviteCreateRequest(email="a@b.co", full_name="  ").full_name is None
    assert MemberUpdateRequest(full_name="Meena K").full_name == "Meena K"
    with pytest.raises(ValueError):
        MemberUpdateRequest(full_name="<script>")


def _arrived(org, hh):
    now = datetime.now(UTC)
    return Appointment(
        id=uuid4(),
        org_id=org.id,
        patient_id=uuid4(),
        source="staff",
        status="arrived",
        scheduled_at=now - timedelta(minutes=hh),
        arrived_at=now - timedelta(minutes=hh),
        bill_items=[],
    )


@pytest.mark.asyncio
async def test_only_one_patient_is_in_the_room_and_completion_clears_it(db_session):
    org = _clinic(db_session)
    first, second = _arrived(org, 30), _arrived(org, 20)
    db_session.add_all([first, second])
    await db_session.flush()

    await set_called_in(db_session, org.id, first.id, actor_user_id=uuid4())
    assert (await get_called_in(db_session, org.id)).id == first.id

    await set_called_in(db_session, org.id, second.id, actor_user_id=uuid4())
    current = await get_called_in(db_session, org.id)
    assert current.id == second.id
    await db_session.refresh(first)
    assert first.called_in_at is None

    await mark_completed(db_session, org.id, second.id, actor_user_id=uuid4())
    assert await get_called_in(db_session, org.id) is None


@pytest.mark.asyncio
async def test_cannot_call_in_a_patient_who_has_not_arrived(db_session):
    org = _clinic(db_session)
    appt = _arrived(org, 10)
    appt.status = "booked"
    db_session.add(appt)
    await db_session.flush()
    with pytest.raises(HTTPException):
        await set_called_in(db_session, org.id, appt.id, actor_user_id=uuid4())
