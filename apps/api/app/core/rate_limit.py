from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from app.core.config import settings

logger = logging.getLogger("dispatch.rate_limit")


class RateLimitScope:
    VOICE_TOKEN = "voice-token"
    ORG_WRITE = "org-write"
    ORG_READ = "org-read"
    IP_READ = "ip-read"
    IP_WRITE = "ip-write"


DEFAULT_WINDOW_SECONDS = 60
VOICE_TOKEN_REQUESTS_PER_MINUTE = 10
ORG_WRITES_PER_MINUTE = 60
ORG_READS_PER_MINUTE = 300
IP_READS_PER_MINUTE = 120
IP_WRITES_PER_MINUTE = 20

_LUA_INCR_WITH_TTL = (
    "local n = redis.call('INCR', KEYS[1]); if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end; return n"
)


async def check_redis_rate_limit(
    bucket_key: str,
    scope: str,
    *,
    limit: int,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
) -> None:
    try:
        from app.services.infra.redis_cache import redis_service

        client = await redis_service.get_client()
        if client is None:
            return
        key = f"rl:{scope}:{bucket_key}"
        count = await client.eval(_LUA_INCR_WITH_TTL, 1, key, str(window_seconds))
        try:
            n = int(count)
        except (TypeError, ValueError):
            return
        if n > limit:
            now = datetime.now(UTC)
            retry_after = max(1, window_seconds - now.second % window_seconds)
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please slow down.",
                headers={"Retry-After": str(retry_after), "X-RateLimit-Scope": scope},
            )
    except HTTPException:
        raise
    except Exception:
        logger.debug("Rate limit check bypassed scope=%s", scope, exc_info=True)


def _org_user_key(org_id: UUID, user_id: UUID | None) -> str:
    base = f"{org_id}:{user_id or 'anon'}"
    return hashlib.sha256(base.encode()).hexdigest()[:24]


def build_org_write_dependency(*, limit: int = ORG_WRITES_PER_MINUTE, window_seconds: int = DEFAULT_WINDOW_SECONDS):
    from app.core.security import get_current_tenant_org, get_current_user
    from app.models.user import User

    async def _dep(
        request: Request,
        org_id: UUID = Depends(get_current_tenant_org),
        current_user: User = Depends(get_current_user),
    ) -> None:
        await check_redis_rate_limit(
            _org_user_key(org_id, getattr(current_user, "id", None)),
            RateLimitScope.ORG_WRITE,
            limit=limit,
            window_seconds=window_seconds,
        )

    return _dep


def build_org_read_dependency(*, limit: int = ORG_READS_PER_MINUTE, window_seconds: int = DEFAULT_WINDOW_SECONDS):
    from app.core.security import get_current_tenant_org, get_current_user
    from app.models.user import User

    async def _dep(
        request: Request,
        org_id: UUID = Depends(get_current_tenant_org),
        current_user: User = Depends(get_current_user),
    ) -> None:
        await check_redis_rate_limit(
            _org_user_key(org_id, getattr(current_user, "id", None)),
            RateLimitScope.ORG_READ,
            limit=limit,
            window_seconds=window_seconds,
        )

    return _dep


def build_org_tenant_dependency(
    *,
    read_limit: int = ORG_READS_PER_MINUTE,
    write_limit: int = ORG_WRITES_PER_MINUTE,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
):
    from app.core.security import get_current_tenant_org, get_current_user
    from app.models.user import User

    async def _dep(
        request: Request,
        org_id: UUID = Depends(get_current_tenant_org),
        current_user: User = Depends(get_current_user),
    ) -> None:
        is_read = request.method in {"GET", "HEAD", "OPTIONS"}
        scope = RateLimitScope.ORG_READ if is_read else RateLimitScope.ORG_WRITE
        limit = read_limit if is_read else write_limit
        await check_redis_rate_limit(
            _org_user_key(org_id, getattr(current_user, "id", None)),
            scope,
            limit=limit,
            window_seconds=window_seconds,
        )

    return _dep


rate_limit_org_writes = build_org_write_dependency()
rate_limit_org_reads = build_org_read_dependency()
rate_limit_tenant_requests = build_org_tenant_dependency()


def trusted_proxy_tokens() -> frozenset[str]:
    raw = getattr(settings, "TRUSTED_PROXIES", "") or ""
    return frozenset(token.strip().lower() for token in raw.split(",") if token.strip())


def extract_client_ip_trusted(request: Request) -> str:
    trusted = trusted_proxy_tokens()
    if trusted:
        if "cf" in trusted:
            cf = request.headers.get("cf-connecting-ip")
            if cf:
                return cf.strip()
        if "xff" in trusted:
            xff = request.headers.get("x-forwarded-for")
            if xff:
                return xff.split(",")[0].strip()
        if "xreal" in trusted:
            real = request.headers.get("x-real-ip")
            if real:
                return real.strip()
    return request.client.host if request.client else "unknown"


def build_ip_dependency(
    *,
    read_limit: int = IP_READS_PER_MINUTE,
    write_limit: int = IP_WRITES_PER_MINUTE,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
):
    async def _dep(request: Request) -> None:
        is_read = request.method in {"GET", "HEAD", "OPTIONS"}
        ip_key = hashlib.sha256(extract_client_ip_trusted(request).encode()).hexdigest()[:24]
        await check_redis_rate_limit(
            ip_key,
            RateLimitScope.IP_READ if is_read else RateLimitScope.IP_WRITE,
            limit=read_limit if is_read else write_limit,
            window_seconds=window_seconds,
        )

    return _dep


rate_limit_by_ip = build_ip_dependency()
