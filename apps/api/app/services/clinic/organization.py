import asyncio
import logging
import os
import tempfile
from datetime import UTC
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.profile_validation import validate_clinic_phone
from app.models.clinic_exception import ClinicException
from app.models.organization import Organization
from app.schemas.clinic_hours import ClinicExceptionCreate, ClinicExceptionUpdate, ClinicHourItem
from app.services.infra.redis_cache import redis_service

logger = logging.getLogger(__name__)
_GREETING_ENSURE_LOCKS: dict[UUID, asyncio.Lock] = {}


async def get_organization_by_id(db: AsyncSession, org_id: UUID) -> Organization:
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic organization not found.",
        )
    return org


async def update_organization_settings(
    db: AsyncSession,
    org_id: UUID,
    updates: Any,
) -> Organization:
    org = await get_organization_by_id(db, org_id)

    allowed_fields = {
        "name",
        "phone",
        "address",
        "city",
        "country_code",
        "emergency_phone",
        "timezone",
        "currency_code",
        "slot_minutes",
        "patients_per_slot",
        "buffer_minutes",
        "max_daily_patients",
        "consultation_fee",
        "billing_catalog",
        "voice_settings",
        "specialty",
        "services_offered",
        "intake_schema",
    }

    if hasattr(updates, "model_dump"):
        data = updates.model_dump(exclude_unset=True)
    elif isinstance(updates, dict):
        data = updates
    else:
        data = getattr(updates, "__dict__", {})

    if data.get("phone") is not None:
        country = data.get("country_code") or getattr(org, "country_code", None)
        try:
            data = {**data, "phone": validate_clinic_phone(data["phone"], country)}
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    nullable_fields = {"address", "city", "emergency_phone", "max_daily_patients", "specialty"}
    for key, val in data.items():
        if key in allowed_fields and (val is not None or key in nullable_fields):
            if key == "voice_settings" and isinstance(val, dict):
                saved_asset = (org.voice_settings or {}).get("greeting_asset")
                if saved_asset and "greeting_asset" not in val:
                    val = {**val, "greeting_asset": saved_asset}
            setattr(org, key, val)

    await db.commit()
    await db.refresh(org)
    if data.get("voice_settings") is not None or data.get("name") is not None:
        schedule_greeting_refresh(org.id)
    return org


async def get_weekly_hours(db: AsyncSession, org_id: UUID) -> dict:
    org = await get_organization_by_id(db, org_id)
    return dict(org.weekly_hours or {})


async def replace_weekly_hours(db: AsyncSession, org_id: UUID, hours_items: list[ClinicHourItem]) -> dict:
    from app.services.clinic.weekly_hours import items_to_weekly_hours

    try:
        weekly = items_to_weekly_hours(hours_items)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    org = await get_organization_by_id(db, org_id)
    org.weekly_hours = weekly
    _flag_json_modified(org, "weekly_hours")
    await db.commit()
    await db.refresh(org)
    await _drop_schedule_cache(org_id)
    return dict(org.weekly_hours or {})


async def list_clinic_exceptions(db: AsyncSession, org_id: UUID) -> list[ClinicException]:
    res = await db.execute(
        select(ClinicException).where(ClinicException.org_id == org_id).order_by(ClinicException.starts_on.asc())
    )
    return list(res.scalars().all())


async def _drop_schedule_cache(org_id: UUID) -> None:
    from app.services.infra.redis_cache import distributed_redis

    try:
        await distributed_redis.invalidate_slot_cache(str(org_id))
        client = await distributed_redis.get_client()
        if client is not None:
            await client.delete(f"clinic:open:{org_id}")
    except Exception:
        return


async def create_clinic_exception(
    db: AsyncSession,
    org_id: UUID,
    req: ClinicExceptionCreate,
) -> ClinicException:
    row = ClinicException(
        org_id=org_id,
        starts_on=req.starts_on,
        ends_on=req.ends_on,
        is_closed=req.is_closed,
        opens_at=req.opens_at,
        closes_at=req.closes_at,
        note=req.note,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    await _drop_schedule_cache(org_id)
    return row


async def update_clinic_exception(
    db: AsyncSession,
    org_id: UUID,
    exception_id: UUID,
    req: ClinicExceptionUpdate,
) -> ClinicException:
    row = await db.get(ClinicException, exception_id)
    if not row or row.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic exception record not found.",
        )

    if req.starts_on is not None:
        row.starts_on = req.starts_on
    if req.ends_on is not None:
        row.ends_on = req.ends_on
    if req.is_closed is not None:
        row.is_closed = req.is_closed
    if req.opens_at is not None:
        row.opens_at = req.opens_at
    if req.closes_at is not None:
        row.closes_at = req.closes_at
    if req.note is not None:
        row.note = req.note

    if row.ends_on < row.starts_on:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ends_on must be greater than or equal to starts_on",
        )
    if row.is_closed:
        row.opens_at = None
        row.closes_at = None

    await db.commit()
    await db.refresh(row)
    await _drop_schedule_cache(org_id)
    return row


async def delete_clinic_exception(
    db: AsyncSession,
    org_id: UUID,
    exception_id: UUID,
) -> bool:
    row = await db.get(ClinicException, exception_id)
    if not row or row.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic exception record not found.",
        )

    await db.delete(row)
    await db.commit()
    await _drop_schedule_cache(org_id)
    return True


def _flag_json_modified(instance: object, key: str) -> None:
    if hasattr(instance, "_sa_instance_state"):
        from sqlalchemy.orm.attributes import flag_modified

        flag_modified(instance, key)


def _remove_file_if_exists(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _cleanup_local_greeting_files(org_id: UUID, keep_filename: str | None = None) -> None:
    cache_dir = os.path.join(tempfile.gettempdir(), "greetings")
    if not os.path.isdir(cache_dir):
        return
    prefix = f"{org_id}_"
    try:
        for entry in os.listdir(cache_dir):
            if entry.startswith(prefix) and entry != keep_filename:
                _remove_file_if_exists(os.path.join(cache_dir, entry))
    except OSError:
        pass


def _cleanup_local_greeting_files_multi(org_id: UUID, *, keep_filenames: set[str]) -> None:
    cache_dir = os.path.join(tempfile.gettempdir(), "greetings")
    if not os.path.isdir(cache_dir):
        return
    prefix = f"{org_id}_"
    try:
        for entry in os.listdir(cache_dir):
            if entry.startswith(prefix) and entry not in keep_filenames:
                _remove_file_if_exists(os.path.join(cache_dir, entry))
    except OSError:
        pass


def _storage_configured() -> bool:
    return bool((settings.SUPABASE_URL or settings.NEXT_PUBLIC_SUPABASE_URL) and settings.SUPABASE_SERVICE_ROLE_KEY)


def _is_valid_clinic_greeting_asset(org_id: UUID, asset: dict | None, content_hash: str) -> bool:
    if not isinstance(asset, dict):
        return False
    if asset.get("status") != "ready" or asset.get("content_hash") != content_hash:
        return False
    audio_url = str(asset.get("audio_url") or "")
    if _storage_configured():
        return audio_url.startswith(f"emergency-audio/greetings/{org_id}/")
    return bool(audio_url)


def _resolve_org_greeting_spec(org: Any) -> tuple[str, str, str, str] | None:
    from app.services.audio.tts import resolve_voice
    from app.services.audio.voice_configuration import (
        configuration_for_org,
        greeting_for_org,
        render_greeting,
        resolve_profile_speech_route,
    )

    voice_settings = dict(getattr(org, "voice_settings", None) or {})
    config = configuration_for_org(org)
    voice_to_use = resolve_voice(
        voice_settings.get("ai_voice_name") or getattr(org, "ai_voice_name", None) or "aura-asteria-en"
    )
    if voice_settings.get("voice_configuration"):
        raw_text = greeting_for_org(org, config)
        language = config.language
    else:
        raw_text = (
            voice_settings.get("ai_greeting_prompt")
            or getattr(org, "ai_greeting_prompt", None)
            or getattr(org, "custom_greeting", None)
            or ""
        ).strip() or greeting_for_org(org, config)
        language = (
            "hi"
            if (voice_settings.get("ai_language_mode") == "hi" or voice_to_use.endswith("-hi"))
            else config.language
        )
    resolved_text = render_greeting(raw_text, getattr(org, "name", "") or "")
    if not resolved_text:
        return None
    route = resolve_profile_speech_route(voice_to_use, language).speech_route
    return voice_to_use, route.language, resolved_text, route.cache_key(resolved_text)


_GREETING_ASSET_CAP = 12


def _resolve_org_greeting_specs(org: Any) -> list[tuple[str, str, str, str]]:
    from app.services.audio.tts import resolve_voice
    from app.services.audio.voice_configuration import (
        configuration_for_org,
        render_greeting,
        resolve_profile_speech_route,
    )

    voice_settings = dict(getattr(org, "voice_settings", None) or {})
    if not voice_settings.get("voice_configuration"):
        single = _resolve_org_greeting_spec(org)
        return [single] if single else []
    config = configuration_for_org(org)
    voice_to_use = resolve_voice(
        voice_settings.get("ai_voice_name") or getattr(org, "ai_voice_name", None) or "aura-asteria-en"
    )
    clinic_name = getattr(org, "name", "") or ""
    specs: list[tuple[str, str, str, str]] = []
    seen: set[str] = set()
    for lang, raw_text in (config.greetings or {}).items():
        text = render_greeting(raw_text or "", clinic_name)
        if not text:
            continue
        try:
            route = resolve_profile_speech_route(voice_to_use, lang).speech_route
        except Exception:
            continue
        key = route.cache_key(text)
        if key in seen:
            continue
        seen.add(key)
        specs.append((voice_to_use, route.language, text, key))
    return specs


def _prune_greeting_assets(assets: dict[str, dict], keep_hashes: set[str]) -> list[str]:
    stale_paths: list[str] = []
    if len(assets) <= _GREETING_ASSET_CAP:
        return stale_paths
    entries = sorted(
        assets.items(),
        key=lambda item: (item[0] in keep_hashes, item[1].get("created_at") or ""),
        reverse=True,
    )
    for content_hash, entry in entries[_GREETING_ASSET_CAP:]:
        if content_hash in keep_hashes:
            continue
        audio_url = entry.get("audio_url")
        if audio_url:
            stale_paths.append(audio_url)
        assets.pop(content_hash, None)
    return stale_paths


async def _render_and_upload_greeting(
    org_id: UUID,
    voice_id: str,
    text: str,
    language: str | None = None,
    content_hash: str | None = None,
):
    from app.services.audio.tts import generate_voice_speech
    from app.services.audio.voice_configuration import resolve_profile_speech_route
    from app.services.infra.storage import upload_greeting_bytes_to_supabase

    route = resolve_profile_speech_route(voice_id, language or "en").speech_route
    resolved_hash = content_hash or route.cache_key(text)
    audio_bytes = await generate_voice_speech(text, voice_id=route.voice_id, language=route.language)
    if not audio_bytes or len(audio_bytes) < 100:
        return None
    codec = "wav" if audio_bytes.startswith(b"RIFF") else "mp3"
    saved_path = await upload_greeting_bytes_to_supabase(
        str(org_id),
        audio_bytes,
        content_type="audio/wav" if codec == "wav" else "audio/mpeg",
        content_hash=resolved_hash,
    )
    cache_dir = os.path.join(tempfile.gettempdir(), "greetings")
    os.makedirs(cache_dir, exist_ok=True)
    local_filename = f"{org_id}_{resolved_hash}.{codec}"
    local_cache_path = os.path.join(cache_dir, local_filename)
    with open(local_cache_path, "wb") as f:
        f.write(audio_bytes)
    return saved_path, local_cache_path, local_filename, codec, route.language, resolved_hash


async def _delete_org_greetings_safely(
    org_id: UUID, *, keep_storage_path: str | None = None, keep_filename: str | None = None
) -> None:
    from app.services.infra.storage import delete_org_greetings_from_supabase

    await delete_org_greetings_from_supabase(str(org_id), keep_storage_path=keep_storage_path)
    _cleanup_local_greeting_files(org_id, keep_filename=keep_filename)


async def _synthesize_and_publish_greeting(
    org_id: UUID, version: int, content_hash: str, voice_id: str, text: str, language: str | None = None
):
    from app.core.database import AsyncSessionLocal
    from app.services.infra.storage import delete_greeting_paths_from_supabase

    try:
        rendered = await _render_and_upload_greeting(
            org_id, voice_id, text, language=language, content_hash=content_hash
        )
        if not rendered:
            return
        saved_path, local_cache_path, local_filename, codec, resolved_language, resolved_hash = rendered

        committed = False
        async with AsyncSessionLocal() as session:
            current_org = await session.get(Organization, org_id)
            if not current_org:
                if saved_path:
                    await delete_greeting_paths_from_supabase([saved_path])
                _remove_file_if_exists(local_cache_path)
                return
            current_settings = dict(current_org.voice_settings or {})
            if int(current_settings.get("settings_version", 1)) == version:
                asset = dict(current_settings.get("greeting_asset") or {})
                asset["version"] = version
                asset["content_hash"] = resolved_hash
                asset["voice_id"] = voice_id
                asset["language"] = resolved_language
                asset["text"] = text
                asset["status"] = "ready"
                asset["audio_url"] = saved_path or local_cache_path
                asset["codec"] = codec
                current_settings["greeting_asset"] = asset
                current_org.voice_settings = current_settings
                _flag_json_modified(current_org, "voice_settings")
                await session.commit()
                committed = True
            else:
                active_asset = dict(current_settings.get("greeting_asset") or {})
                if saved_path and active_asset.get("audio_url") != saved_path:
                    await delete_greeting_paths_from_supabase([saved_path])
                if active_asset.get("content_hash") != resolved_hash:
                    _remove_file_if_exists(local_cache_path)

        if committed:
            await _delete_org_greetings_safely(org_id, keep_storage_path=saved_path, keep_filename=local_filename)
            await redis_service.invalidate_clinic_config(str(org_id))
    except Exception as e:
        logger.error("Greeting publication failed: %s", type(e).__name__)


_GREETING_REFRESH_TASKS: dict[UUID, asyncio.Task] = {}


async def _refresh_greeting(org_id: UUID) -> None:
    from app.core.database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as db:
            result = await ensure_organization_greeting(db, org_id)
        logger.info("Greeting refresh org=%s status=%s", org_id, result.get("status"))
    except Exception as exc:
        logger.warning("Greeting refresh failed org=%s: %s", org_id, type(exc).__name__)


def schedule_greeting_refresh(org_id: UUID) -> None:
    running = _GREETING_REFRESH_TASKS.get(org_id)
    if running is not None and not running.done():
        return
    task = asyncio.create_task(_refresh_greeting(org_id))
    _GREETING_REFRESH_TASKS[org_id] = task
    task.add_done_callback(
        lambda done, key=org_id: _GREETING_REFRESH_TASKS.pop(key, None)
        if _GREETING_REFRESH_TASKS.get(key) is done
        else None
    )


async def ensure_organization_greeting(db: AsyncSession, org_id: UUID, *, force: bool = False) -> dict:
    from datetime import datetime

    from app.services.infra.storage import delete_greeting_paths_from_supabase

    lock = _GREETING_ENSURE_LOCKS.setdefault(org_id, asyncio.Lock())
    async with lock:
        res = await db.execute(select(Organization).where(Organization.id == org_id))
        org = res.scalar_one_or_none()
        if not org:
            org = await db.get(Organization, org_id)
        if not org:
            return {"status": "skipped", "reason": "not_found"}
        if hasattr(db, "refresh"):
            try:
                await db.refresh(org)
            except Exception:
                pass

        specs = _resolve_org_greeting_specs(org)
        if not specs:
            return {"status": "skipped", "reason": "no_greeting_configured"}

        active_spec = _resolve_org_greeting_spec(org)
        active_hash = active_spec[3] if active_spec else specs[0][3]

        voice_settings = dict(org.voice_settings or {})
        assets_map: dict[str, dict] = dict(voice_settings.get("greeting_assets") or {})
        legacy_asset = voice_settings.get("greeting_asset")
        if (
            isinstance(legacy_asset, dict)
            and legacy_asset.get("content_hash")
            and legacy_asset.get("content_hash") not in assets_map
        ):
            assets_map[legacy_asset["content_hash"]] = legacy_asset

        synthesized_paths: dict[str, tuple[str, str]] = {}
        results: dict[str, str] = {}
        for voice_to_use, language, resolved_text, content_hash in specs:
            existing = assets_map.get(content_hash)
            if not force and _is_valid_clinic_greeting_asset(org.id, existing, content_hash):
                results[content_hash] = "cached"
                continue
            try:
                rendered = await _render_and_upload_greeting(
                    org.id,
                    voice_to_use,
                    resolved_text,
                    language=language,
                    content_hash=content_hash,
                )
            except Exception as exc:
                logger.warning("Greeting prewarm failed org=%s lang=%s: %s", org.id, language, type(exc).__name__)
                results[content_hash] = "deferred"
                continue
            if not rendered:
                results[content_hash] = "deferred"
                continue
            saved_path, local_cache_path, local_filename, codec, resolved_language, resolved_hash = rendered
            assets_map[resolved_hash] = {
                "version": int(voice_settings.get("settings_version") or 1),
                "content_hash": resolved_hash,
                "voice_id": voice_to_use,
                "language": resolved_language,
                "text": resolved_text,
                "status": "ready",
                "codec": codec,
                "audio_url": saved_path or local_cache_path,
                "created_at": datetime.now(UTC).isoformat(),
            }
            synthesized_paths[resolved_hash] = (saved_path, local_filename)
            results[resolved_hash] = "synthesized"

        keep_hashes = {spec[3] for spec in specs}
        stale_storage_paths = _prune_greeting_assets(assets_map, keep_hashes)

        if hasattr(db, "refresh"):
            try:
                await db.refresh(org)
            except Exception:
                pass
        latest_settings = dict(org.voice_settings or {})
        latest_settings["greeting_assets"] = assets_map
        if active_hash and active_hash in assets_map:
            latest_settings["greeting_asset"] = assets_map[active_hash]
        org.voice_settings = latest_settings
        _flag_json_modified(org, "voice_settings")
        await db.commit()
        if hasattr(db, "refresh"):
            try:
                await db.refresh(org)
            except Exception:
                pass

        keep_filenames = set()
        keep_storage_paths = set()
        for content_hash in keep_hashes:
            entry = assets_map.get(content_hash) or {}
            url = entry.get("audio_url")
            if url:
                keep_storage_paths.add(url)
            if content_hash in synthesized_paths:
                _, local_filename = synthesized_paths[content_hash]
                if local_filename:
                    keep_filenames.add(local_filename)

        if stale_storage_paths:
            await delete_greeting_paths_from_supabase(list(stale_storage_paths))
        from app.services.infra.storage import delete_org_greetings_from_supabase

        await delete_org_greetings_from_supabase(str(org.id), keep_storage_paths=keep_storage_paths or None)
        _cleanup_local_greeting_files_multi(org.id, keep_filenames=keep_filenames)
        await redis_service.invalidate_clinic_config(str(org.id))

        active_asset = assets_map.get(active_hash)
        return {
            "status": "ready" if active_asset and active_asset.get("status") == "ready" else "deferred",
            "cached": results.get(active_hash) == "cached",
            "greeting_asset": active_asset,
            "greeting_assets": {k: v for k, v in assets_map.items() if k in keep_hashes},
            "results": results,
        }


async def delete_organization_service(db: AsyncSession, org_id: UUID) -> dict:
    res = await db.execute(select(Organization).where(Organization.id == org_id))
    org = res.scalar_one_or_none()
    if not org:
        org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    await db.delete(org)
    await db.commit()
    await _delete_org_greetings_safely(org_id)
    await redis_service.invalidate_clinic_config(str(org_id))
    return {"status": "success", "message": "Practice account permanently purged"}
