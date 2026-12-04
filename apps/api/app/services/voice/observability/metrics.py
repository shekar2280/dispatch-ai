import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import engine
from app.core.voice_admission import get_admission_rejections
from app.models.call import Call
from app.services.voice.providers.circuit_breaker import circuit_breaker

logger = logging.getLogger(__name__)


def get_database_pool_stats() -> dict[str, Any]:
    pool = getattr(engine, "pool", None)
    if not pool:
        return {"configured": False}
    return {
        "configured": True,
        "size": getattr(pool, "size", lambda: 0)(),
        "checked_in": getattr(pool, "checkedin", lambda: 0)(),
        "checked_out": getattr(pool, "checkedout", lambda: 0)(),
        "overflow": getattr(pool, "overflow", lambda: 0)(),
    }


def get_circuit_breaker_stats() -> dict[str, Any]:
    from app.services.voice.providers.router import provider_router

    providers = [route.circuit_key for route in provider_router.chain()] + ["deepgram"]
    stats = {}
    for p in providers:
        health = circuit_breaker.get_health(p)
        stats[p] = {
            "state": health.state.value if hasattr(health.state, "value") else str(health.state),
            "failure_count": health.failure_count,
            "retry_after": health.retry_after,
        }
    return stats


async def collect_voice_system_metrics(db: AsyncSession) -> dict[str, Any]:
    pool_stats = get_database_pool_stats()
    circuit_stats = get_circuit_breaker_stats()
    admission_rejections = get_admission_rejections()

    active_calls_count = (await db.scalar(select(func.count(Call.id)).where(Call.ended_at.is_(None)))) or 0
    total_calls_count = (await db.scalar(select(func.count(Call.id)))) or 0

    return {
        "database_pool": pool_stats,
        "circuits": circuit_stats,
        "admission": {
            "active_calls": active_calls_count,
            "total_calls": total_calls_count,
            "max_concurrent_global": settings.VOICE_MAX_CONCURRENT_CALLS_GLOBAL,
            "max_concurrent_per_org": settings.VOICE_MAX_CONCURRENT_CALLS_PER_ORG,
            "rejections": admission_rejections,
        },
    }
