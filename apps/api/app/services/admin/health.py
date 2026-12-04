import json
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.voice_admission import get_admission_rejections_for_range, platform_seconds_used_today
from app.models.call import Call
from app.schemas.admin import Capacity, CircuitState, Dependency, JobRun, SystemHealth
from app.services.infra.job_heartbeat import job_intervals, read_job_runs
from app.services.infra.redis_cache import redis_service
from app.services.voice.observability.metrics import get_database_pool_stats
from app.services.voice.providers.circuit_breaker import circuit_breaker

JOB_GRACE_FACTOR = 2
DEPS_CACHE_KEY = "health:deps:cache"
DEPS_CACHE_TTL_SECONDS = 60


def circuit_keys() -> list[str]:
    from app.services.voice.providers.router import provider_router

    return [route.circuit_key for route in provider_router.chain()] + ["deepgram"]


async def read_circuits() -> list[CircuitState]:
    out = []
    for key in circuit_keys():
        snap = await circuit_breaker.snapshot(key)
        out.append(CircuitState(key=key, **snap))
    return out


async def read_capacity(db: AsyncSession) -> Capacity:
    live = await db.scalar(select(func.count(Call.id)).where(Call.ended_at.is_(None)))
    return Capacity(
        live_calls=int(live or 0),
        max_concurrent_global=settings.VOICE_MAX_CONCURRENT_CALLS_GLOBAL,
        seconds_today=await platform_seconds_used_today(db),
        daily_seconds_cap=settings.VOICE_GLOBAL_DAILY_SECONDS,
        voice_enabled=bool(settings.VOICE_ENABLED),
    )


async def read_jobs(now: datetime) -> list[JobRun]:
    runs = await read_job_runs()
    started = _process_started_at
    jobs = []
    for name, interval in job_intervals().items():
        run = runs.get(name)
        last = datetime.fromisoformat(run["at"]) if run and run.get("at") else None
        reference = last or started
        overdue = now - reference > timedelta(seconds=interval * JOB_GRACE_FACTOR + 300)
        jobs.append(
            JobRun(
                name=name,
                interval_seconds=interval,
                last_run_at=last,
                ok=run["ok"] if run else None,
                duration_ms=run["duration_ms"] if run else None,
                processed=run["processed"] if run else None,
                error=run["error"] if run else None,
                overdue=overdue,
            )
        )
    return jobs


async def _check_database(db: AsyncSession) -> Dependency:
    started = time.monotonic()
    try:
        await db.execute(text("select 1"))
        return Dependency(
            key="database", ok=True, detail="Responding", latency_ms=int((time.monotonic() - started) * 1000)
        )
    except Exception as exc:
        return Dependency(
            key="database",
            ok=False,
            detail=type(exc).__name__,
            latency_ms=int((time.monotonic() - started) * 1000),
            error_type=type(exc).__name__,
        )


async def _check_redis() -> Dependency:
    if not settings.REDIS_URL:
        return Dependency(key="redis", ok=False, detail="Not configured; running on in-process fallbacks")
    started = time.monotonic()
    try:
        client = await redis_service.get_client()
        if client is None:
            return Dependency(key="redis", ok=False, detail="Unreachable; running on in-process fallbacks")
        await client.ping()
        return Dependency(
            key="redis", ok=True, detail="Responding", latency_ms=int((time.monotonic() - started) * 1000)
        )
    except Exception as exc:
        return Dependency(
            key="redis",
            ok=False,
            detail=type(exc).__name__,
            latency_ms=int((time.monotonic() - started) * 1000),
            error_type=type(exc).__name__,
        )


async def _ping_http(
    key: str, url: str, *, headers: dict | None = None, params: dict | None = None, auth=None
) -> Dependency:
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            res = await client.get(url, headers=headers, params=params, auth=auth)
        latency = int((time.monotonic() - started) * 1000)
        if res.status_code < 400:
            return Dependency(key=key, ok=True, detail=f"HTTP {res.status_code}", latency_ms=latency)
        return Dependency(
            key=key,
            ok=False,
            detail=f"HTTP {res.status_code}",
            latency_ms=latency,
            error_type=f"HTTP_{res.status_code}",
        )
    except Exception as exc:
        return Dependency(
            key=key,
            ok=False,
            detail=type(exc).__name__,
            latency_ms=int((time.monotonic() - started) * 1000),
            error_type=type(exc).__name__,
        )


async def _ping_livekit() -> Dependency:
    if not (settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET):
        return Dependency(key="livekit", ok=False, detail="LiveKit not configured")
    started = time.monotonic()
    try:
        from livekit import api

        lk = api.LiveKitAPI(
            url=settings.LIVEKIT_URL, api_key=settings.LIVEKIT_API_KEY, api_secret=settings.LIVEKIT_API_SECRET
        )
        try:
            await lk.room.list_rooms(api.ListRoomsRequest())
        finally:
            await lk.aclose()
        return Dependency(
            key="livekit", ok=True, detail="Responding", latency_ms=int((time.monotonic() - started) * 1000)
        )
    except Exception as exc:
        return Dependency(
            key="livekit",
            ok=False,
            detail=type(exc).__name__,
            latency_ms=int((time.monotonic() - started) * 1000),
            error_type=type(exc).__name__,
        )


async def _ping_external_dependencies() -> list[Dependency]:
    try:
        client = await redis_service.get_client()
        if client is not None:
            cached = await client.get(DEPS_CACHE_KEY)
            if cached:
                return [Dependency(**item) for item in json.loads(cached)]
    except Exception:
        client = None

    deps: list[Dependency] = []
    deps.append(await _ping_livekit())

    if settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN:
        deps.append(
            await _ping_http(
                "twilio",
                f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}.json",
                auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
            )
        )
    else:
        deps.append(Dependency(key="twilio", ok=False, detail="Twilio not configured"))

    if settings.DEEPGRAM_API_KEY:
        deps.append(
            await _ping_http(
                "deepgram",
                "https://api.deepgram.com/v1/projects",
                headers={"Authorization": f"Token {settings.DEEPGRAM_API_KEY}"},
            )
        )
    else:
        deps.append(Dependency(key="deepgram", ok=False, detail="Deepgram not configured"))

    if settings.GEMINI_API_KEY:
        deps.append(
            await _ping_http(
                "gemini",
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"key": settings.GEMINI_API_KEY, "pageSize": 1},
            )
        )
    else:
        deps.append(Dependency(key="gemini", ok=False, detail="Gemini not configured"))

    if settings.GROQ_API_KEY:
        deps.append(
            await _ping_http(
                "groq",
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
            )
        )
    else:
        deps.append(Dependency(key="groq", ok=False, detail="Groq not configured"))

    try:
        if client is not None:
            await client.set(DEPS_CACHE_KEY, json.dumps([d.model_dump() for d in deps]), ex=DEPS_CACHE_TTL_SECONDS)
    except Exception:
        pass
    return deps


def summarize(
    dependencies: list[Dependency], circuits: list[CircuitState], jobs: list[JobRun], capacity: Capacity
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    down = False
    by_key = {d.key: d for d in dependencies}
    if not by_key["database"].ok:
        down = True
        reasons.append("Database is not responding")
    if not capacity.voice_enabled:
        down = True
        reasons.append("Voice calls are switched off")
    llm = [c for c in circuits if c.key != "deepgram"]
    all_llm_open = bool(llm) and all(c.state == "open" for c in llm)
    if all_llm_open:
        down = True
        reasons.append("Every LLM provider circuit is open")
    for c in circuits:
        if c.state == "open" and (c.key == "deepgram" or not all_llm_open):
            reasons.append(f"Circuit open: {c.key}")
    if not by_key["redis"].ok and settings.REDIS_URL:
        reasons.append("Redis unreachable")
    for job in jobs:
        if job.overdue:
            reasons.append(f"Job overdue: {job.name}")
        elif job.ok is False:
            reasons.append(f"Job failed last run: {job.name}")
    if capacity.daily_seconds_cap and capacity.seconds_today >= capacity.daily_seconds_cap:
        down = True
        reasons.append("Platform daily voice capacity reached")
    elif capacity.daily_seconds_cap and capacity.seconds_today >= capacity.daily_seconds_cap * 0.8:
        reasons.append("Platform daily voice capacity above 80%")
    if down:
        return "down", reasons
    return ("degraded" if reasons else "ok"), reasons


async def get_system_health(db: AsyncSession) -> SystemHealth:
    now = datetime.now(UTC)
    dependencies = [
        await _check_database(db),
        await _check_redis(),
        *(await _ping_external_dependencies()),
    ]
    circuits = await read_circuits()
    capacity = await read_capacity(db)
    jobs = await read_jobs(now)
    status, reasons = summarize(dependencies, circuits, jobs, capacity)
    rejections = await get_admission_rejections_for_range(now - timedelta(hours=24), now)
    return SystemHealth(
        status=status,
        reasons=reasons,
        checked_at=now,
        dependencies=dependencies,
        circuits=circuits,
        capacity=capacity,
        max_concurrent_per_org=settings.VOICE_MAX_CONCURRENT_CALLS_PER_ORG,
        admission_rejections=rejections,
        database_pool=get_database_pool_stats(),
        jobs=jobs,
    )


_process_started_at = datetime.now(UTC)
