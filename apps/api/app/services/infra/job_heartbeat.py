import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from app.core.config import settings
from app.services.infra.redis_cache import redis_service

logger = logging.getLogger(__name__)

HEARTBEAT_TTL_SECONDS = 8 * 24 * 3600
_local: dict[str, dict[str, Any]] = {}


def job_intervals() -> dict[str, int]:
    from app.services.account.deletion_sweep import SWEEP_INTERVAL_SECONDS

    return {
        "reconciliation": 15,
        "retention_sweep": max(1, settings.VOICE_RETENTION_SWEEP_INTERVAL_HOURS) * 3600,
        "deletion_sweep": SWEEP_INTERVAL_SECONDS,
        "cost_sync": max(30, int(settings.COST_SYNC_INTERVAL_SECONDS)),
        "statement_sync": 24 * 3600,
    }


def _key(name: str) -> str:
    return f"jobs:heartbeat:{name}"


async def record_job_run(
    name: str, *, ok: bool, duration_ms: int, processed: int | None = None, error: str | None = None
) -> None:
    entry = {
        "at": datetime.now(UTC).isoformat(),
        "ok": "1" if ok else "0",
        "duration_ms": str(duration_ms),
        "processed": "" if processed is None else str(processed),
        "error": (error or "")[:300],
    }
    _local[name] = entry
    try:
        client = await redis_service.get_client()
        if client:
            await client.hset(_key(name), mapping=entry)
            await client.expire(_key(name), HEARTBEAT_TTL_SECONDS)
    except Exception:
        logger.debug("Heartbeat write skipped for %s", name, exc_info=True)


async def run_with_heartbeat(name: str, job: Callable[[], Awaitable[Any]]) -> Any:
    started = time.monotonic()
    try:
        result = await job()
    except Exception as exc:
        await record_job_run(
            name, ok=False, duration_ms=int((time.monotonic() - started) * 1000), error=type(exc).__name__
        )
        raise
    processed = None
    if isinstance(result, int):
        processed = result
    elif isinstance(result, dict):
        processed = sum(v for v in result.values() if isinstance(v, int))
    await record_job_run(name, ok=True, duration_ms=int((time.monotonic() - started) * 1000), processed=processed)
    return result


async def read_job_runs() -> dict[str, dict[str, Any] | None]:
    runs: dict[str, dict[str, Any] | None] = {}
    client = None
    try:
        client = await redis_service.get_client()
    except Exception:
        client = None
    for name in job_intervals():
        raw: dict[str, Any] | None = None
        if client:
            try:
                raw = await client.hgetall(_key(name)) or None
            except Exception:
                raw = None
        raw = raw or _local.get(name)
        if not raw:
            runs[name] = None
            continue
        runs[name] = {
            "at": raw.get("at"),
            "ok": raw.get("ok") == "1",
            "duration_ms": int(raw.get("duration_ms") or 0),
            "processed": int(raw["processed"]) if raw.get("processed") else None,
            "error": raw.get("error") or None,
        }
    return runs
