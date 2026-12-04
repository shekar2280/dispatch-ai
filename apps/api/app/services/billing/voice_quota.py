import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.subscription import Subscription

logger = logging.getLogger(__name__)

CALLABLE_SUBSCRIPTION_STATUSES = frozenset({"trialing", "active"})


async def open_call_holds(db: AsyncSession, org_id: UUID) -> tuple[int, int]:
    row = (
        await db.execute(
            select(func.count(Call.id), func.coalesce(func.sum(Call.reserved_seconds), 0)).where(
                Call.org_id == org_id, Call.ended_at.is_(None)
            )
        )
    ).first()
    return (int(row[0] or 0), int(row[1] or 0)) if row else (0, 0)


def grantable_seconds(available_seconds: int) -> int:
    if available_seconds < settings.VOICE_MIN_CALL_SECONDS:
        return 0
    return min(available_seconds, settings.VOICE_MAX_CALL_SECONDS)


async def allowance_snapshot(db: AsyncSession, org_id: UUID) -> dict:
    sub = await db.get(Subscription, org_id)
    if not sub:
        return {
            "status": "none",
            "limit_seconds": 0,
            "used_seconds": 0,
            "reserved_seconds": 0,
            "remaining_seconds": 0,
            "max_call_seconds": 0,
        }
    used_seconds = int(sub.voice_seconds_used or 0)
    _, reserved_seconds = await open_call_holds(db, org_id)
    limit_seconds = int(sub.voice_minutes or 0) * 60
    remaining_seconds = max(0, limit_seconds - used_seconds - reserved_seconds)
    callable_now = sub.status in CALLABLE_SUBSCRIPTION_STATUSES
    return {
        "status": sub.status,
        "limit_seconds": limit_seconds,
        "used_seconds": used_seconds,
        "reserved_seconds": reserved_seconds,
        "remaining_seconds": remaining_seconds,
        "max_call_seconds": grantable_seconds(remaining_seconds) if callable_now else 0,
    }


async def settle_call_usage(
    db: AsyncSession,
    call_id: UUID,
    duration_seconds: int,
) -> int:
    now = datetime.now(UTC)
    raw_duration = max(0, int(duration_seconds))
    runaway_ceiling = settings.VOICE_MAX_CALL_SECONDS * 2
    recorded_duration = min(raw_duration, runaway_ceiling)
    if raw_duration > runaway_ceiling:
        logger.warning(
            "settle_call_usage runaway duration clamped call=%s raw=%s ceiling=%s",
            call_id,
            raw_duration,
            runaway_ceiling,
        )

    billable_cap = func.coalesce(Call.reserved_seconds, settings.VOICE_MAX_CALL_SECONDS)
    stmt = (
        update(Call)
        .where(Call.id == call_id, Call.ended_at.is_(None))
        .values(
            ended_at=now,
            duration_seconds=recorded_duration,
            billed_seconds=case((billable_cap < recorded_duration, billable_cap), else_=recorded_duration),
        )
        .returning(Call.org_id, Call.billed_seconds)
    )
    settled_row = (await db.execute(stmt)).first()
    if not settled_row:
        await db.commit()
        return 0

    settled_org_id, billed = settled_row
    billed_seconds = max(0, int(billed or 0))

    await db.execute(
        update(Subscription)
        .where(Subscription.org_id == settled_org_id)
        .values(voice_seconds_used=Subscription.voice_seconds_used + billed_seconds)
    )
    await db.commit()
    return billed_seconds
