from datetime import UTC, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.organization import Organization

GRACE_MINUTES = 15
WALK_IN_SOURCES = frozenset({"walk_in"})
_FAR_FUTURE = datetime.max.replace(tzinfo=UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _arrival(appt: Appointment) -> datetime:
    return _aware(getattr(appt, "arrived_at", None) or getattr(appt, "created_at", None)) or _FAR_FUTURE


def queue_sort_key(appt: Appointment, day_start_utc: datetime) -> tuple:
    arrived = _arrival(appt)
    scheduled = _aware(getattr(appt, "scheduled_at", None))
    day_start_utc = _aware(day_start_utc)
    if scheduled is not None and scheduled < day_start_utc:
        return (0, arrived, arrived)
    is_walk_in = getattr(appt, "source", None) in WALK_IN_SOURCES or scheduled is None
    if is_walk_in or arrived > scheduled + timedelta(minutes=GRACE_MINUTES):
        return (1, arrived, arrived)
    return (1, scheduled, arrived)


async def get_clinic_queue(
    db: AsyncSession,
    org_id: UUID,
    doctor_id: UUID | None = None,
) -> list[Appointment]:
    org = await db.get(Organization, org_id)
    tz_str = require_clinic_timezone(org)
    tz = ZoneInfo(tz_str)
    today = datetime.now(tz).date()

    day_start_utc = datetime.combine(today, time.min, tzinfo=tz).astimezone(UTC)
    day_end_utc = datetime.combine(today, time.max, tzinfo=tz).astimezone(UTC)

    query = select(Appointment).where(
        Appointment.org_id == org_id,
        Appointment.status == "arrived",
        Appointment.scheduled_at >= day_start_utc - timedelta(days=1),
        Appointment.scheduled_at <= day_end_utc,
    )
    if doctor_id:
        query = query.where(Appointment.doctor_id == doctor_id)

    query = query.order_by(Appointment.arrived_at.asc().nulls_last())
    res = await db.execute(query)
    items = list(res.scalars().all())
    return sorted(items, key=lambda a: queue_sort_key(a, day_start_utc))


get_ordered_active_queue = get_clinic_queue
