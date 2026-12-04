import asyncio
import hashlib
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.subscription import Subscription
from app.services.billing.voice_quota import (
    CALLABLE_SUBSCRIPTION_STATUSES,
    grantable_seconds,
    open_call_holds,
)

logger = logging.getLogger(__name__)


def client_window(client_host, now):
    return hashlib.sha256(client_host.encode()).hexdigest(), now.astimezone(UTC).replace(second=0, microsecond=0)


class AdmissionRejectionReason:
    ORG_CAPACITY_EXCEEDED = "org_capacity_exceeded"
    GLOBAL_CAPACITY_EXCEEDED = "global_capacity_exceeded"
    DATABASE_POOL_SATURATED = "database_pool_saturated"
    QUOTA_DEPLETED = "quota_depleted"
    SUBSCRIPTION_INACTIVE = "subscription_inactive"
    VOICE_DISABLED = "voice_disabled"
    PLATFORM_DAILY_LIMIT = "platform_daily_limit"


ADMISSION_REJECTIONS: dict[str, int] = {
    AdmissionRejectionReason.ORG_CAPACITY_EXCEEDED: 0,
    AdmissionRejectionReason.GLOBAL_CAPACITY_EXCEEDED: 0,
    AdmissionRejectionReason.DATABASE_POOL_SATURATED: 0,
    AdmissionRejectionReason.QUOTA_DEPLETED: 0,
    AdmissionRejectionReason.SUBSCRIPTION_INACTIVE: 0,
    AdmissionRejectionReason.VOICE_DISABLED: 0,
    AdmissionRejectionReason.PLATFORM_DAILY_LIMIT: 0,
}


REJECTION_KEY_PREFIX = "voice:admission:rejections:"
REJECTION_TTL_SECONDS = 40 * 86400


async def persist_rejection_to_redis(reason: str, day: datetime | None = None) -> None:
    if reason not in ADMISSION_REJECTIONS:
        return
    try:
        from app.services.infra.redis_cache import distributed_redis

        client = await distributed_redis.get_client()
        if client is None:
            return
        d = (day or datetime.now(UTC)).date().isoformat()
        key = f"{REJECTION_KEY_PREFIX}{d}"
        await client.hincrby(key, reason, 1)
        await client.expire(key, REJECTION_TTL_SECONDS)
    except Exception:
        pass


def record_rejection(reason: str):
    if reason in ADMISSION_REJECTIONS:
        ADMISSION_REJECTIONS[reason] += 1
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(persist_rejection_to_redis(reason))
        except RuntimeError:
            pass


def get_admission_rejections() -> dict[str, int]:
    return dict(ADMISSION_REJECTIONS)


async def get_admission_rejections_for_range(start_dt: datetime, end_dt: datetime) -> dict[str, int]:
    totals = dict.fromkeys(ADMISSION_REJECTIONS, 0)
    try:
        from app.services.infra.redis_cache import distributed_redis

        client = await distributed_redis.get_client()
        if client is not None:
            cur = start_dt.date()
            end_d = end_dt.date()
            while cur <= end_d:
                raw = await client.hgetall(f"{REJECTION_KEY_PREFIX}{cur.isoformat()}")
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if k in totals:
                            totals[k] += int(v or 0)
                cur += timedelta(days=1)
            return totals
    except Exception:
        pass
    return dict(ADMISSION_REJECTIONS)


def _reject(status_code: int, reason: str, detail: str, retry_after: int | None = None) -> HTTPException:
    record_rejection(reason)
    headers = {"X-Admission-Reason": reason}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPException(status_code=status_code, detail=detail, headers=headers)


async def platform_seconds_used_today(db: AsyncSession) -> int:
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    used_today = await db.scalar(
        select(
            func.coalesce(func.sum(func.coalesce(Call.billed_seconds, Call.reserved_seconds, Call.duration_seconds)), 0)
        ).where(Call.started_at >= day_start)
    )
    return int(used_today) if isinstance(used_today, (int, float)) else 0


async def _enforce_platform_switches(db: AsyncSession) -> None:
    if not settings.VOICE_ENABLED:
        raise _reject(503, AdmissionRejectionReason.VOICE_DISABLED, "Voice calls are temporarily disabled.", 300)
    used_today = await platform_seconds_used_today(db)
    if used_today >= settings.VOICE_GLOBAL_DAILY_SECONDS:
        logger.warning(
            "Voice admission rejected: platform daily limit reached (%s/%s s)",
            used_today,
            settings.VOICE_GLOBAL_DAILY_SECONDS,
        )
        raise _reject(
            503,
            AdmissionRejectionReason.PLATFORM_DAILY_LIMIT,
            "Voice service daily capacity reached. Please try again tomorrow.",
            3600,
        )


async def admit_voice_call(
    db: AsyncSession,
    org_id: UUID,
    call_id: UUID,
    caller_phone: str,
    *,
    twilio_call_sid: str | None = None,
) -> int:
    existing = await db.get(Call, call_id)
    if existing is not None:
        if existing.org_id != org_id or existing.ended_at is not None or not existing.reserved_seconds:
            raise _reject(409, AdmissionRejectionReason.QUOTA_DEPLETED, "This call is no longer active.")
        return int(existing.reserved_seconds)

    await _enforce_platform_switches(db)

    sub = await db.scalar(select(Subscription).where(Subscription.org_id == org_id).with_for_update())
    if sub is None:
        raise _reject(402, AdmissionRejectionReason.SUBSCRIPTION_INACTIVE, "No active subscription for this clinic.")
    if sub.status not in CALLABLE_SUBSCRIPTION_STATUSES:
        raise _reject(
            402,
            AdmissionRejectionReason.SUBSCRIPTION_INACTIVE,
            "This clinic's subscription is not active.",
        )

    now = datetime.now(UTC)
    org_active, held_seconds = await open_call_holds(db, org_id)
    available = int(sub.voice_minutes or 0) * 60 - int(sub.voice_seconds_used or 0) - held_seconds
    budget = grantable_seconds(available)
    if budget <= 0:
        await db.rollback()
        raise _reject(
            402,
            AdmissionRejectionReason.QUOTA_DEPLETED,
            "This clinic has used all its voice minutes. Contact us to get more.",
        )

    global_active_res = await db.scalar(select(func.count(Call.id)).where(Call.ended_at.is_(None)))
    global_active = int(global_active_res) if isinstance(global_active_res, (int, float)) else 0
    if global_active >= settings.VOICE_MAX_CONCURRENT_CALLS_GLOBAL:
        await db.rollback()
        raise _reject(
            503,
            AdmissionRejectionReason.GLOBAL_CAPACITY_EXCEEDED,
            "Voice service platform capacity reached. Please try again shortly.",
            15,
        )
    if org_active >= settings.VOICE_MAX_CONCURRENT_CALLS_PER_ORG:
        await db.rollback()
        raise _reject(
            429,
            AdmissionRejectionReason.ORG_CAPACITY_EXCEEDED,
            "Organization voice concurrent limit reached. Please try again shortly.",
            10,
        )

    db.add(
        Call(
            id=call_id,
            org_id=org_id,
            caller_phone=caller_phone or "Unknown",
            started_at=now,
            reserved_seconds=budget,
            transcript=[],
            twilio_call_sid=twilio_call_sid,
        )
    )
    await db.commit()
    return budget
