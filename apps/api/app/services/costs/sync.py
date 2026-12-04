import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.services.costs.deepgram_sync import sync_deepgram_costs
from app.services.costs.metered import allocate_included_monthly_units
from app.services.costs.statements import sync_provider_statements
from app.services.costs.twilio_sync import sync_twilio_costs
from app.services.infra.job_heartbeat import run_with_heartbeat

logger = logging.getLogger(__name__)


async def run_cost_sync(db: AsyncSession, *, call_id: UUID | None = None) -> dict[str, int]:
    twilio_count = await sync_twilio_costs(db, call_id=call_id)
    deepgram_count = await sync_deepgram_costs(db)
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    allocated = await allocate_included_monthly_units(db, month_start)
    if allocated:
        await db.commit()
    return {"twilio": twilio_count, "deepgram": deepgram_count, "allocated": allocated}


async def _run_cost_sync_once() -> dict[str, int]:
    async with AsyncSessionLocal() as db:
        return await run_cost_sync(db)


async def _run_statement_sync_once() -> int:
    async with AsyncSessionLocal() as db:
        return await sync_provider_statements(db)


async def cost_sync_loop() -> None:
    if not settings.COST_SYNC_ENABLED:
        return
    interval = max(30, int(settings.COST_SYNC_INTERVAL_SECONDS))
    while True:
        try:
            await run_with_heartbeat("cost_sync", _run_cost_sync_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cost_sync_loop iteration failed")
        await asyncio.sleep(interval)


async def statement_sync_loop() -> None:
    if not settings.COST_SYNC_ENABLED:
        return
    while True:
        try:
            await run_with_heartbeat("statement_sync", _run_statement_sync_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("statement_sync_loop iteration failed")
        await asyncio.sleep(24 * 3600)
