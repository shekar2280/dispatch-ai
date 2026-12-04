from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.clinic_exception import ClinicException
from app.models.organization import Organization

_TODAY_TTL = 45
_FUTURE_TTL = 300


async def get_open_windows(
    db: AsyncSession,
    org: Organization,
    local_date: date,
) -> list[tuple[time, time]]:
    exc_res = await db.execute(
        select(ClinicException).where(
            ClinicException.org_id == org.id,
            ClinicException.starts_on <= local_date,
            ClinicException.ends_on >= local_date,
        )
    )
    active_exc = exc_res.scalars().first()
    if active_exc:
        if active_exc.is_closed:
            return []
        if active_exc.opens_at and active_exc.closes_at:
            return [(active_exc.opens_at, active_exc.closes_at)]
        return []

    from app.services.clinic.weekly_hours import windows_for_weekday

    return windows_for_weekday(org.weekly_hours, local_date.weekday())


WALK_IN_EARLY_MINUTES = 60


async def walk_in_block_reason(db: AsyncSession, org: Organization, now_utc: datetime) -> str | None:
    tz = ZoneInfo(require_clinic_timezone(org))
    now_local = now_utc.astimezone(tz)
    windows = await get_open_windows(db, org, now_local.date())
    if not windows:
        if org.weekly_hours:
            return "The clinic is closed today."
        closure = await db.scalar(
            select(ClinicException).where(
                ClinicException.org_id == org.id,
                ClinicException.starts_on <= now_local.date(),
                ClinicException.ends_on >= now_local.date(),
            )
        )
        return "The clinic is closed today." if closure is not None else None
    first_open = datetime.combine(now_local.date(), min(opens for opens, _ in windows), tzinfo=tz)
    last_close = datetime.combine(now_local.date(), max(closes for _, closes in windows), tzinfo=tz)
    if now_local < first_open - timedelta(minutes=WALK_IN_EARLY_MINUTES):
        return f"Walk-ins open {WALK_IN_EARLY_MINUTES} minutes before the clinic opens at {first_open.strftime('%I:%M %p').lstrip('0')}."
    if now_local > last_close:
        return "The clinic has closed for today."
    return None


async def is_open_now(db: AsyncSession, org: Organization) -> bool:
    from app.services.infra.redis_cache import distributed_redis

    cached = await distributed_redis.get_is_open(str(org.id))
    if cached is not None:
        return cached
    tz_str = require_clinic_timezone(org)
    tz = ZoneInfo(tz_str)
    now_local = datetime.now(tz)
    windows = await get_open_windows(db, org, now_local.date())
    current_time = now_local.time()
    value = any(opens <= current_time <= closes for opens, closes in windows)
    await distributed_redis.set_is_open(str(org.id), value, ttl=30)
    return value


def _rehydrate_slots(cached: dict[str, Any]) -> dict[str, Any]:
    now_utc = datetime.now(UTC)
    capacity = cached.get("_capacity", 1)
    day_full = cached.get("is_capacity_reached", False)
    updated_slots = []
    available_count = 0
    for slot in cached.get("slots", []):
        booked = slot.get("booked_count", 0)
        slot_utc = datetime.fromisoformat(slot["scheduled_at"])
        is_future = slot_utc > now_utc
        avail = (booked < capacity) and (not day_full) and is_future
        if avail:
            available_count += 1
        updated_slots.append(
            {
                **slot,
                "available": avail,
                "status_type": "AVAILABLE" if avail else ("PAST" if not is_future else "BOOKED"),
                "window_state": "OPEN" if avail else "CLOSED",
            }
        )
    return {**cached, "slots": updated_slots, "available_slots": available_count}


async def get_slots(
    db: AsyncSession,
    org: Organization,
    local_date: date,
    doctor_id: UUID | None = None,
) -> dict:
    from app.services.infra.redis_cache import distributed_redis

    org_id_str = str(org.id)
    date_str = str(local_date)
    doctor_id_str = str(doctor_id) if doctor_id else None

    cached = await distributed_redis.get_slots_cache(org_id_str, date_str, doctor_id_str)
    if cached is not None:
        return _rehydrate_slots(cached)

    tz_str = require_clinic_timezone(org)
    tz = ZoneInfo(tz_str)
    windows = await get_open_windows(db, org, local_date)
    if not windows:
        result: dict[str, Any] = {
            "org_id": org_id_str,
            "target_date": date_str,
            "is_open": False,
            "reason": "Configured as a non-working day in clinic weekly operating hours.",
            "slots": [],
            "total_slots": 0,
            "available_slots": 0,
        }
        ttl = _TODAY_TTL if local_date == datetime.now(tz).date() else _FUTURE_TTL
        await distributed_redis.set_slots_cache(org_id_str, date_str, result, doctor_id_str, ttl=ttl)
        return result

    day_start_utc = datetime.combine(local_date, time.min, tzinfo=tz).astimezone(UTC)
    day_end_utc = datetime.combine(local_date, time.max, tzinfo=tz).astimezone(UTC)

    base_filters = [
        Appointment.org_id == org.id,
        Appointment.scheduled_at >= day_start_utc,
        Appointment.scheduled_at <= day_end_utc,
        Appointment.status != "cancelled",
    ]
    if doctor_id is not None:
        base_filters.append(Appointment.doctor_id == doctor_id)

    counts_query = (
        select(Appointment.scheduled_at, func.count(Appointment.id))
        .where(*base_filters)
        .group_by(Appointment.scheduled_at)
    )
    counts_res = await db.execute(counts_query)
    slot_counts = {r[0]: r[1] for r in counts_res.all()}

    day_count = sum(slot_counts.values())
    slot_mins = org.slot_minutes or 30
    buf_mins = org.buffer_minutes or 0
    step_mins = slot_mins + buf_mins
    capacity = org.patients_per_slot or 1
    day_full = bool(org.max_daily_patients and day_count >= org.max_daily_patients)

    now_utc = datetime.now(UTC)
    slots = []
    for opens_at, closes_at in windows:
        cursor = datetime.combine(local_date, opens_at, tzinfo=tz)
        finish = datetime.combine(local_date, closes_at, tzinfo=tz)
        session_name = "morning" if opens_at.hour < 14 else "evening"
        while cursor + timedelta(minutes=slot_mins) <= finish:
            slot_utc = cursor.astimezone(UTC)
            booked = slot_counts.get(slot_utc, 0)
            is_future = slot_utc > now_utc
            avail = (booked < capacity) and (not day_full) and is_future
            slots.append(
                {
                    "time": cursor.strftime("%I:%M %p").lstrip("0"),
                    "session": session_name,
                    "scheduled_at": slot_utc.isoformat(),
                    "start_time": cursor.strftime("%H:%M:%S"),
                    "end_time": (cursor + timedelta(minutes=slot_mins)).strftime("%H:%M:%S"),
                    "booked_count": booked,
                    "capacity": capacity,
                    "available": avail,
                    "status_type": "AVAILABLE" if avail else ("PAST" if not is_future else "BOOKED"),
                    "window_state": "OPEN" if avail else "CLOSED",
                }
            )
            cursor += timedelta(minutes=step_mins)

    result = {
        "org_id": org_id_str,
        "target_date": date_str,
        "is_open": True,
        "slot_duration_minutes": slot_mins,
        "slot_buffer_minutes": buf_mins,
        "max_daily_patients": org.max_daily_patients or 100,
        "total_booked": day_count,
        "is_capacity_reached": day_full,
        "slots": slots,
        "total_slots": len(slots),
        "available_slots": sum(1 for s in slots if s["available"]),
        "_capacity": capacity,
    }
    ttl = _TODAY_TTL if local_date == datetime.now(tz).date() else _FUTURE_TTL
    await distributed_redis.set_slots_cache(org_id_str, date_str, result, doctor_id_str, ttl=ttl)
    return result


async def lock_and_verify_slot(
    db: AsyncSession,
    org: Organization,
    slot_start_utc: datetime,
    doctor_id: UUID | None = None,
    exclude_appointment_id: UUID | None = None,
) -> tuple[bool, str]:
    lock_key = f"{org.id}:{slot_start_utc.isoformat()}"
    if doctor_id is not None:
        lock_key = f"{lock_key}:{doctor_id}"
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": lock_key},
    )

    tz_str = require_clinic_timezone(org)
    tz = ZoneInfo(tz_str)
    local_start = slot_start_utc.astimezone(tz)
    local_date = local_start.date()

    windows = await get_open_windows(db, org, local_date)
    if not windows and not org.weekly_hours:
        closure = await db.scalar(
            select(ClinicException).where(
                ClinicException.org_id == org.id,
                ClinicException.starts_on <= local_date,
                ClinicException.ends_on >= local_date,
            )
        )
        if closure is not None:
            return False, "The clinic is closed on that day."
    elif not windows:
        return False, "The clinic is closed on that day."
    slot_end = local_start + timedelta(minutes=org.slot_minutes or 30)
    if windows and not any(
        datetime.combine(local_date, opens_at, tzinfo=tz) <= local_start
        and slot_end <= datetime.combine(local_date, closes_at, tzinfo=tz)
        for opens_at, closes_at in windows
    ):
        return False, "That time is outside the clinic's opening hours."

    day_start_utc = datetime.combine(local_date, time.min, tzinfo=tz).astimezone(UTC)
    day_end_utc = datetime.combine(local_date, time.max, tzinfo=tz).astimezone(UTC)

    if org.max_daily_patients:
        day_filters = [
            Appointment.org_id == org.id,
            Appointment.scheduled_at >= day_start_utc,
            Appointment.scheduled_at <= day_end_utc,
            Appointment.status != "cancelled",
        ]
        if doctor_id is not None:
            day_filters.append(Appointment.doctor_id == doctor_id)
        if exclude_appointment_id is not None:
            day_filters.append(Appointment.id != exclude_appointment_id)
        day_count = int(await db.scalar(select(func.count(Appointment.id)).where(*day_filters)) or 0)
        if day_count >= org.max_daily_patients:
            return False, "The clinic has reached its maximum daily patient capacity."

    slot_filters = [
        Appointment.org_id == org.id,
        Appointment.scheduled_at == slot_start_utc,
        Appointment.status != "cancelled",
    ]
    if doctor_id is not None:
        slot_filters.append(Appointment.doctor_id == doctor_id)
    if exclude_appointment_id is not None:
        slot_filters.append(Appointment.id != exclude_appointment_id)
    booked_count = int(await db.scalar(select(func.count(Appointment.id)).where(*slot_filters)) or 0)
    capacity = org.patients_per_slot or 1
    if booked_count >= capacity:
        return False, "Selected time slot is already fully booked."

    return True, ""


async def count_active_appointments_between(
    db: AsyncSession,
    org: Organization,
    start_date: date,
    end_date: date,
) -> int:
    tz = ZoneInfo(require_clinic_timezone(org))
    window_start = datetime.combine(start_date, time.min, tzinfo=tz)
    window_end = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=tz)
    return int(
        await db.scalar(
            select(func.count(Appointment.id)).where(
                Appointment.org_id == org.id,
                Appointment.status.in_(("booked", "arrived")),
                Appointment.scheduled_at >= window_start,
                Appointment.scheduled_at < window_end,
            )
        )
        or 0
    )
