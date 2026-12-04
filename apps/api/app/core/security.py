import asyncio
import hashlib
import hmac
import json
import time
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from supabase import AuthApiError, create_client

from app.core.config import settings
from app.core.database import get_db
from app.models.user import User
from app.services.infra.redis_cache import distributed_redis

_auth_identity_cache: dict[str, tuple[dict, float]] = {}
_auth_inflight_locks: dict[str, asyncio.Lock] = {}


def get_supabase_admin_client():
    url = settings.SUPABASE_URL or settings.NEXT_PUBLIC_SUPABASE_URL
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    if not url or not key:
        return None
    return create_client(url, key)


async def get_verified_auth_identity(
    authorization: str | None = Header(None, alias="Authorization"),
) -> dict:
    scheme, separator, token = (authorization or "").partition(" ")
    token = token.strip()
    if separator != " " or scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_hash = hashlib.sha256(token.encode()).hexdigest()
    now = time.monotonic()
    cached = _auth_identity_cache.get(token_hash)
    if cached and cached[1] > now:
        return cached[0]

    has_event_loop = False
    try:
        has_event_loop = asyncio.get_running_loop() is not None
    except RuntimeError:
        has_event_loop = False

    if has_event_loop:
        try:
            redis_client = await distributed_redis.get_client()
            if redis_client:
                cached_json = await redis_client.get(f"auth_cache:{token_hash}")
                if cached_json:
                    parsed = json.loads(cached_json)
                    identity = {
                        "id": UUID(parsed["id"]),
                        "email": parsed["email"],
                        "full_name": parsed.get("full_name"),
                    }
                    _auth_identity_cache[token_hash] = (identity, now + 120.0)
                    return identity
        except Exception:
            pass

    async def _fetch_and_validate() -> dict:
        client = get_supabase_admin_client()
        if not client:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable.",
            )

        try:
            auth_res = await run_in_threadpool(client.auth.get_user, token)
        except AuthApiError as error:
            if error.status not in (400, 401, 403):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Authentication service unavailable.",
                ) from error
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication session.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from error
        except Exception as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable.",
            ) from error

        auth_user = getattr(auth_res, "user", None)
        if (
            not auth_user
            or not getattr(auth_user, "id", None)
            or not getattr(auth_user, "email", None)
            or not getattr(auth_user, "email_confirmed_at", None)
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="An authenticated account with an email address is required.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        try:
            auth_user_id = UUID(str(auth_user.id))
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authenticated account.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from None

        resolved_identity = {
            "id": auth_user_id,
            "email": auth_user.email.strip().lower(),
            "full_name": (getattr(auth_user, "user_metadata", None) or {}).get("full_name"),
        }
        _auth_identity_cache[token_hash] = (resolved_identity, time.monotonic() + 120.0)

        if has_event_loop:
            try:
                redis_client = await distributed_redis.get_client()
                if redis_client:
                    serializable = {
                        "id": str(resolved_identity["id"]),
                        "email": resolved_identity["email"],
                        "full_name": resolved_identity["full_name"],
                    }
                    await redis_client.set(f"auth_cache:{token_hash}", json.dumps(serializable), ex=300)
            except Exception:
                pass

        return resolved_identity

    if not has_event_loop:
        return await _fetch_and_validate()

    lock = _auth_inflight_locks.setdefault(token_hash, asyncio.Lock())
    async with lock:
        recheck = _auth_identity_cache.get(token_hash)
        if recheck and recheck[1] > time.monotonic():
            return recheck[0]
        try:
            return await _fetch_and_validate()
        finally:
            _auth_inflight_locks.pop(token_hash, None)


async def revoke_auth_identity(token: str) -> None:
    if not token:
        return
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    _auth_identity_cache.pop(token_hash, None)
    try:
        redis_client = await distributed_redis.get_client()
        if redis_client:
            await redis_client.delete(f"auth_cache:{token_hash}")
    except Exception:
        pass


async def _purge_identity_cache_for_user(user_id: UUID) -> None:
    user_id_str = str(user_id)
    stale_hashes = []
    for token_hash, (identity, _) in list(_auth_identity_cache.items()):
        try:
            if str(identity.get("id")) == user_id_str:
                stale_hashes.append(token_hash)
        except Exception:
            continue
    for token_hash in stale_hashes:
        _auth_identity_cache.pop(token_hash, None)
        try:
            redis_client = await distributed_redis.get_client()
            if redis_client:
                await redis_client.delete(f"auth_cache:{token_hash}")
        except Exception:
            pass


async def revoke_user_sessions(user_id: UUID) -> None:
    if not user_id:
        return

    client = get_supabase_admin_client()
    if client:
        try:
            await run_in_threadpool(
                client.auth.admin.update_user_by_id,
                str(user_id),
                {"ban_duration": "876000h"},
            )
        except Exception:
            pass

    await _purge_identity_cache_for_user(user_id)


async def restore_user_sessions(user_id: UUID) -> None:
    if not user_id:
        return
    client = get_supabase_admin_client()
    if client:
        try:
            await run_in_threadpool(
                client.auth.admin.update_user_by_id,
                str(user_id),
                {"ban_duration": "none"},
            )
        except Exception:
            pass


async def delete_auth_user(user_id: UUID) -> None:
    if not user_id:
        return
    client = get_supabase_admin_client()
    if client:
        try:
            await run_in_threadpool(client.auth.admin.delete_user, str(user_id))
        except Exception:
            pass
    await _purge_identity_cache_for_user(user_id)


async def get_current_user(
    identity: dict = Depends(get_verified_auth_identity),
    db: AsyncSession = Depends(get_db),
) -> User:
    user_record: User | None = await db.get(User, identity["id"])

    if not user_record:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registered user record not found in practice directory.",
        )

    if not user_record.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account has been deactivated.",
        )

    if user_record.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This clinic account has been deleted.",
        )

    return user_record


async def get_current_tenant_org(
    current_user: User = Depends(get_current_user),
) -> UUID:
    if not current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not associated with a clinic organization.",
        )
    return current_user.org_id


async def require_admin_key(
    x_admin_key: str | None = Header(None, alias="X-Admin-Key"),
) -> bool:
    expected_key = settings.ADMIN_SECRET_KEY
    if not expected_key or not x_admin_key or not hmac.compare_digest(x_admin_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative access key missing or invalid.",
        )
    return True


async def require_clinic_administrator(
    current_user: User = Depends(get_current_user),
) -> UUID:
    if current_user.role != "doctor" and not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the clinic doctor can manage this resource.",
        )
    if not current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not associated with a clinic organization.",
        )
    return current_user.org_id
