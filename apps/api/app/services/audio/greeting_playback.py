import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)
_audio_cache: dict[str, bytes] = {}
_global_prompt_cache: dict[str, bytes] = {}
_GLOBAL_PROMPT_CACHE_LIMIT = 64


def _write_disk_cache(path: Path, audio: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(audio)
        tmp.replace(path)
    except OSError:
        logger.debug("Greeting disk cache write skipped path=%s", path)


def matching_greeting_asset(org, route, text):
    asset = (org.voice_settings or {}).get("greeting_asset") or {}
    if asset.get("status") != "ready" or asset.get("content_hash") != route.cache_key(text):
        return None
    return asset


async def load_greeting_frames(org, route, text):
    asset = matching_greeting_asset(org, route, text)
    if not asset:
        return None
    from livekit.agents import utils

    from app.services.infra.storage import BUCKET_NAME, download_audio_bytes_from_supabase

    key = route.cache_key(text)
    try:
        audio = _audio_cache.get(key)
        if audio is None:
            location = asset.get("audio_url") or ""
            suffix = "wav" if asset.get("codec") == "wav" else "mp3"
            path = Path(tempfile.gettempdir()) / "greetings" / f"{org.id}_{key}.{suffix}"
            if path.is_file():
                audio = await asyncio.to_thread(path.read_bytes)
            elif location.startswith(f"{BUCKET_NAME}/greetings/"):
                audio = await asyncio.wait_for(download_audio_bytes_from_supabase(location), 5)
                if audio:
                    await asyncio.to_thread(_write_disk_cache, path, audio)
            else:
                return None
            if not audio or len(audio) > 10_000_000:
                return None
            if len(_audio_cache) >= 32:
                _audio_cache.pop(next(iter(_audio_cache)))
            _audio_cache[key] = audio
        decoder = utils.codecs.AudioStreamDecoder(
            sample_rate=24000, num_channels=1, format="audio/wav" if audio.startswith(b"RIFF") else "audio/mpeg"
        )
        try:
            decoder.push(audio)
            decoder.end_input()
            frames = [frame async for frame in decoder]
            return frames or None
        finally:
            await decoder.aclose()
    except Exception:
        logger.warning("Saved greeting unavailable; using live TTS org=%s", org.id)
        return None


async def greeting_frames(frames):
    for frame in frames:
        yield frame


def _global_prompt_path(kind: str, key: str) -> str:
    from app.core.config import settings
    from app.services.infra.storage import BUCKET_NAME

    prefix = (settings.VOICE_GLOBAL_PROMPTS_PREFIX or "global-prompts").strip("/")
    kind_clean = kind.strip("/").replace("..", "")
    key_clean = key.strip("/").replace("..", "")
    return f"{BUCKET_NAME}/{prefix}/{kind_clean}/{key_clean}"


async def load_global_prompt_frames(
    kind: Literal["disambig", "switch-ack"],
    key: str,
    *,
    codec_hint: str | None = None,
):
    from livekit.agents import utils

    from app.services.infra.storage import download_audio_bytes_from_supabase

    if kind not in {"disambig", "switch-ack"}:
        logger.warning("Rejecting unknown global prompt kind=%s", kind)
        return None
    cache_key = f"{kind}:{key}"
    try:
        audio = _global_prompt_cache.get(cache_key)
        if audio is None:
            location = _global_prompt_path(kind, key)
            audio = await asyncio.wait_for(download_audio_bytes_from_supabase(location), 5)
            if not audio or len(audio) > 10_000_000:
                return None
            if len(_global_prompt_cache) >= _GLOBAL_PROMPT_CACHE_LIMIT:
                _global_prompt_cache.pop(next(iter(_global_prompt_cache)))
            _global_prompt_cache[cache_key] = audio
        is_wav = audio.startswith(b"RIFF") or codec_hint == "wav"
        decoder = utils.codecs.AudioStreamDecoder(
            sample_rate=24000,
            num_channels=1,
            format="audio/wav" if is_wav else "audio/mpeg",
        )
        try:
            decoder.push(audio)
            decoder.end_input()
            frames = [frame async for frame in decoder]
            return frames or None
        finally:
            await decoder.aclose()
    except Exception:
        logger.warning(
            "Global prompt unavailable kind=%s key=%s — falling back to live TTS",
            kind,
            key,
        )
        return None
