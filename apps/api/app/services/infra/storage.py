import asyncio
import logging

from app.core.config import settings

logger = logging.getLogger(__name__)

BUCKET_NAME = "emergency-audio"
CALL_RECORDING_BUCKET = "call-recordings"


_bucket_verified: bool = False


def _ensure_private_bucket(client):
    global _bucket_verified
    if not _bucket_verified:
        bucket = client.storage.get_bucket(CALL_RECORDING_BUCKET)
        is_public = bucket.get("public") if isinstance(bucket, dict) else getattr(bucket, "public", None)
        if is_public is not False:
            raise RuntimeError("Call recordings bucket must be private")
        _bucket_verified = True


def _optional_storage_client():
    from supabase import create_client

    url = settings.SUPABASE_URL or settings.NEXT_PUBLIC_SUPABASE_URL
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    if not url or not key:
        return None
    return create_client(url, key)


def _call_storage_client():
    client = _optional_storage_client()
    if client is None:
        raise RuntimeError("Call recording requires Supabase URL and service role credentials")
    return client


async def upload_call_recording(org_id, call_id, wav_bytes: bytes, *, checkpoint=False) -> str:
    import io
    import wave
    from uuid import UUID

    org = UUID(str(org_id))
    call = UUID(str(call_id))
    with wave.open(io.BytesIO(wav_bytes), "rb") as audio:
        if audio.getnframes() == 0:
            raise ValueError("Cannot upload empty call recording")
    path = f"{org}/{call}{'.partial' if checkpoint else ''}.wav"

    def upload():
        client = _call_storage_client()
        _ensure_private_bucket(client)
        client.storage.from_(CALL_RECORDING_BUCKET).upload(
            path, wav_bytes, file_options={"content-type": "audio/wav", "upsert": "true"}
        )
        return f"{CALL_RECORDING_BUCKET}/{path}"

    return await asyncio.to_thread(upload)


async def upload_call_recording_chunk(org_id, call_id, chunk_index: int, wav_bytes: bytes) -> str:
    import io
    import wave
    from uuid import UUID

    org = UUID(str(org_id))
    call = UUID(str(call_id))
    with wave.open(io.BytesIO(wav_bytes), "rb") as audio:
        if audio.getnframes() == 0:
            raise ValueError("Cannot upload empty call recording chunk")
    path = f"{org}/{call}/chunks/{chunk_index:04d}.wav"

    def upload():
        client = _call_storage_client()
        _ensure_private_bucket(client)
        client.storage.from_(CALL_RECORDING_BUCKET).upload(
            path, wav_bytes, file_options={"content-type": "audio/wav", "upsert": "true"}
        )
        return f"{CALL_RECORDING_BUCKET}/{path}"

    return await asyncio.to_thread(upload)


async def download_call_recording_chunk(storage_path: str) -> bytes:
    clean_path = storage_path.removeprefix(f"{CALL_RECORDING_BUCKET}/").lstrip("/")

    def download():
        client = _call_storage_client()
        return client.storage.from_(CALL_RECORDING_BUCKET).download(clean_path)

    return await asyncio.to_thread(download)


async def sign_call_recording(storage_path: str, org_id, call_id, expires_in_seconds: int = 300) -> str:
    from uuid import UUID

    prefix = f"{CALL_RECORDING_BUCKET}/{UUID(str(org_id))}/{UUID(str(call_id))}"
    valid_exact = {f"{prefix}.wav", f"{prefix}.partial.wav"}
    valid_prefix = f"{prefix}/"
    if storage_path not in valid_exact and not storage_path.startswith(valid_prefix):
        raise ValueError("Recording storage path does not match call tenant")
    if not 1 <= expires_in_seconds <= 3600:
        raise ValueError("Recording URL lifetime must be between 1 and 3600 seconds")

    def sign():
        client = _call_storage_client()
        result = client.storage.from_(CALL_RECORDING_BUCKET).create_signed_url(
            storage_path.removeprefix(f"{CALL_RECORDING_BUCKET}/"), expires_in_seconds
        )
        url = (
            result.get("signedURL") or result.get("signedUrl")
            if isinstance(result, dict)
            else getattr(result, "signed_url", None)
        )
        if not url:
            raise RuntimeError("Storage did not return a signed recording URL")
        return url

    return await asyncio.to_thread(sign)


def _list_bucket_entries(bucket, prefix: str) -> list[dict]:
    entries: list[dict] = []
    offset = 0
    limit = 1000
    while True:
        batch = bucket.list(prefix, {"limit": limit, "offset": offset}) or []
        entries.extend(batch)
        if len(batch) < limit:
            break
        offset += limit
    return entries


def _collect_bucket_paths(bucket, prefix: str) -> list[str]:
    clean_prefix = prefix.strip("/")
    paths: list[str] = []
    for entry in _list_bucket_entries(bucket, clean_prefix):
        name = entry.get("name")
        if not name:
            continue
        item_path = f"{clean_prefix}/{name}" if clean_prefix else name
        if entry.get("id") is None:
            paths.extend(_collect_bucket_paths(bucket, item_path))
        else:
            paths.append(item_path)
    return paths


def _normalize_emergency_path(storage_path: str) -> str:
    return storage_path.removeprefix(f"{BUCKET_NAME}/").lstrip("/")


def _remove_bucket_paths_sync(bucket, paths: list[str]) -> int:
    unique_paths = [p for p in dict.fromkeys(_normalize_emergency_path(path) for path in paths) if p]
    deleted = 0
    for start in range(0, len(unique_paths), 100):
        batch = unique_paths[start : start + 100]
        if batch:
            bucket.remove(batch)
            deleted += len(batch)
    return deleted


async def upload_greeting_bytes_to_supabase(
    org_id: str,
    audio_bytes: bytes,
    content_type: str = "audio/mpeg",
    content_hash: str | None = None,
) -> str | None:
    clean_org = str(org_id).strip("/")
    extension = "wav" if content_type == "audio/wav" else "mp3"
    filename = f"{content_hash}.{extension}" if content_hash else f"greeting.{extension}"
    storage_path = f"greetings/{clean_org}/{filename}"

    def _sync_upload() -> str | None:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return None
            try:
                supabase.storage.create_bucket(BUCKET_NAME, options={"public": False})
            except Exception:
                pass

            supabase.storage.from_(BUCKET_NAME).upload(
                path=storage_path,
                file=audio_bytes,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            return f"{BUCKET_NAME}/{storage_path}"
        except Exception as e:
            logger.error(f"Supabase greeting upload error: {e}")
            return None

    try:
        return await asyncio.to_thread(_sync_upload)
    except Exception:
        return _sync_upload()


async def delete_org_greetings_from_supabase(
    org_id: str,
    *,
    keep_storage_path: str | None = None,
    keep_storage_paths: set[str] | None = None,
) -> int:
    clean_org = str(org_id).strip("/")
    if not clean_org:
        return 0
    keep_set: set[str] = set()
    if keep_storage_path:
        norm = _normalize_emergency_path(keep_storage_path)
        if norm:
            keep_set.add(norm)
    for raw in keep_storage_paths or ():
        norm = _normalize_emergency_path(raw)
        if norm:
            keep_set.add(norm)

    def _sync_delete() -> int:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return 0
            bucket = supabase.storage.from_(BUCKET_NAME)
            candidates = _collect_bucket_paths(bucket, f"greetings/{clean_org}")
            legacy_prefix = f"{clean_org}_"
            for entry in _list_bucket_entries(bucket, "greetings"):
                name = entry.get("name") or ""
                if name == clean_org and entry.get("id") is not None:
                    candidates.append(f"greetings/{name}")
                elif name.startswith(legacy_prefix):
                    full = f"greetings/{name}"
                    if entry.get("id") is None:
                        candidates.extend(_collect_bucket_paths(bucket, full))
                    else:
                        candidates.append(full)
            to_delete = [path for path in candidates if path not in keep_set]
            return _remove_bucket_paths_sync(bucket, to_delete)
        except Exception as e:
            logger.error("Supabase greeting delete error for org %s: %s", clean_org, type(e).__name__)
            return 0

    try:
        return await asyncio.to_thread(_sync_delete)
    except Exception:
        return _sync_delete()


async def delete_greeting_paths_from_supabase(paths: list[str]) -> int:
    if not paths:
        return 0

    def _sync_delete() -> int:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return 0
            return _remove_bucket_paths_sync(supabase.storage.from_(BUCKET_NAME), paths)
        except Exception as e:
            logger.error("Supabase greeting path removal error: %s", type(e).__name__)
            return 0

    try:
        return await asyncio.to_thread(_sync_delete)
    except Exception:
        return _sync_delete()


async def delete_all_greetings_from_supabase() -> int:
    def _sync_delete() -> int:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return 0
            bucket = supabase.storage.from_(BUCKET_NAME)
            paths = _collect_bucket_paths(bucket, "greetings")
            return _remove_bucket_paths_sync(bucket, paths)
        except Exception as e:
            logger.error("Supabase global greeting cleanup error: %s", type(e).__name__)
            return 0

    try:
        return await asyncio.to_thread(_sync_delete)
    except Exception:
        return _sync_delete()


async def upload_global_prompt_bytes_to_supabase(
    kind: str,
    key: str,
    audio_bytes: bytes,
    content_type: str = "audio/mpeg",
) -> str | None:
    """Upload a shared, cross-tenant prompt (disambig / switch-ack) to Supabase.

    Returns the bucket-qualified path (``emergency-audio/global-prompts/...``)
    or ``None`` when storage is not configured. Idempotent via ``upsert``.
    """
    from app.core.config import settings

    prefix = (settings.VOICE_GLOBAL_PROMPTS_PREFIX or "global-prompts").strip("/")
    kind_clean = (kind or "").strip("/").replace("..", "")
    key_clean = (key or "").strip("/").replace("..", "")
    if not kind_clean or not key_clean:
        return None
    storage_path = f"{prefix}/{kind_clean}/{key_clean}"

    def _sync_upload() -> str | None:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return None
            try:
                supabase.storage.create_bucket(BUCKET_NAME, options={"public": False})
            except Exception:
                pass
            supabase.storage.from_(BUCKET_NAME).upload(
                path=storage_path,
                file=audio_bytes,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            return f"{BUCKET_NAME}/{storage_path}"
        except Exception as e:
            logger.error(
                "Supabase global prompt upload error kind=%s key=%s: %s", kind_clean, key_clean, type(e).__name__
            )
            return None

    try:
        return await asyncio.to_thread(_sync_upload)
    except Exception:
        return _sync_upload()


async def download_audio_bytes_from_supabase(storage_path: str) -> bytes | None:
    clean_path = _normalize_emergency_path(storage_path)

    def _sync_download() -> bytes | None:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return None
            return supabase.storage.from_(BUCKET_NAME).download(clean_path)
        except Exception as e:
            logger.error(f"Supabase download error: {e}")
            return None

    try:
        return await asyncio.to_thread(_sync_download)
    except Exception:
        return _sync_download()


async def list_global_prompt_keys_in_supabase(kind: str) -> set[str]:
    prefix = (settings.VOICE_GLOBAL_PROMPTS_PREFIX or "global-prompts").strip("/")
    kind_clean = (kind or "").strip("/").replace("..", "")
    folder = f"{prefix}/{kind_clean}"

    def _sync_list() -> set[str]:
        try:
            supabase = _optional_storage_client()
            if supabase is None:
                return set()
            bucket = supabase.storage.from_(BUCKET_NAME)
            paths = _collect_bucket_paths(bucket, folder)
            keys: set[str] = set()
            expected_prefix = f"{folder}/"
            for item in paths:
                if item.startswith(expected_prefix):
                    keys.add(item[len(expected_prefix) :])
            return keys
        except Exception as exc:
            logger.warning("Failed listing global prompt keys kind=%s error=%s", kind_clean, exc)
            return set()

    try:
        return await asyncio.to_thread(_sync_list)
    except Exception:
        return _sync_list()
