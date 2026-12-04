import asyncio
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging_config import configure_logging

configure_logging()
logger = logging.getLogger("app.http")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.services.account.deletion_sweep import purge_scheduled_deletions_loop
    from app.services.costs.sync import cost_sync_loop, statement_sync_loop
    from app.services.voice.lifecycle import reconciliation_loop
    from app.services.voice.retention import retention_sweep_loop

    reconciliation = asyncio.create_task(reconciliation_loop())
    retention = asyncio.create_task(retention_sweep_loop())
    deletion_sweep = asyncio.create_task(purge_scheduled_deletions_loop())
    cost_sync = asyncio.create_task(cost_sync_loop())
    statement_sync = asyncio.create_task(statement_sync_loop())
    try:
        yield
    finally:
        reconciliation.cancel()
        retention.cancel()
        deletion_sweep.cancel()
        cost_sync.cancel()
        statement_sync.cancel()
        with suppress(asyncio.CancelledError):
            await reconciliation
        with suppress(asyncio.CancelledError):
            await retention
        with suppress(asyncio.CancelledError):
            await deletion_sweep
        with suppress(asyncio.CancelledError):
            await cost_sync
        with suppress(asyncio.CancelledError):
            await statement_sync


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("x-request-id", "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", request_id):
        request_id = uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "unhandled_request_exception",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
            },
        )
        response = JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": request_id},
        )
    response.headers["X-Request-ID"] = request_id
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    extra = {
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "duration_ms": elapsed,
    }
    if response.status_code >= 500:
        logger.error("request_failed", extra=extra)
    elif response.status_code >= 400:
        logger.warning("request_rejected", extra=extra)
    else:
        logger.info("request_completed", extra=extra)
    return response


origins = list(settings.ALLOWED_ORIGINS)
if getattr(settings, "CORS_ORIGINS", None):
    extra = settings.CORS_ORIGINS if isinstance(settings.CORS_ORIGINS, list) else [settings.CORS_ORIGINS]
    for o in extra:
        if o and o not in origins:
            origins.append(o)


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    if "uq_appointments_patient_active_slot" in str(exc.orig):
        return JSONResponse(
            status_code=409, content={"detail": "This patient already has an appointment at that time."}
        )
    return JSONResponse(
        status_code=409, content={"detail": "This change conflicts with existing data. Please refresh and try again."}
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
    }


@app.get("/health/ready")
async def health_ready():
    checks = {"database": False, "redis": False}
    try:
        from sqlalchemy import text

        from app.core.database import AsyncSessionLocal

        async def _check_db():
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT 1"))

        await asyncio.wait_for(_check_db(), timeout=2.0)
        checks["database"] = True
    except Exception:
        pass

    try:
        from app.services.infra.redis_cache import redis_service

        async def _check_redis():
            client = await redis_service.get_client()
            if client:
                await client.ping()
                return True
            return False

        checks["redis"] = await asyncio.wait_for(_check_redis(), timeout=2.0)
    except Exception:
        pass

    all_ok = all(checks.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={
            "status": "healthy" if all_ok else "degraded",
            "service": settings.PROJECT_NAME,
            "checks": checks,
        },
    )


if settings.ENVIRONMENT == "development":

    @app.get("/debug-routes")
    async def debug_routes():
        return [{"path": r.path, "name": getattr(r, "name", None), "type": type(r).__name__} for r in app.routes]
