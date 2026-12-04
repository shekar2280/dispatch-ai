from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.audio.tts import generate_voice_speech  # noqa: E402
from app.services.audio.voice_configuration import (  # noqa: E402
    DEEPGRAM_VOICE_LANGUAGES,
    VOICE_PROFILE_LANGUAGE_VOICES,
)
from app.services.voice.language.disambiguation import SUPPORTED_LANGUAGES  # noqa: E402
from app.services.voice.language.localization import (  # noqa: E402
    DISAMBIG_PROMPTS,
    SWITCH_ACKS,
    disambig_prompt_key,
    disambig_prompt_text,
    switch_ack_text,
)

logger = logging.getLogger("dispatch.voice.seed_global_prompts")


DEFAULT_REQUEST_GAP_SECONDS = 1.5
MAX_RENDER_ATTEMPTS = 3
INITIAL_RETRY_BACKOFF_SECONDS = 2.0


async def _render(
    text: str,
    voice_id: str,
    language: str,
    max_attempts: int = MAX_RENDER_ATTEMPTS,
    initial_backoff: float = INITIAL_RETRY_BACKOFF_SECONDS,
) -> bytes | None:
    for attempt in range(max_attempts):
        try:
            return await generate_voice_speech(
                text,
                voice_id=voice_id,
                language=language,
                reserve_preview=False,
            )
        except Exception as exc:
            logger.warning(
                "Render attempt %d failed voice=%s lang=%s: %s",
                attempt + 1,
                voice_id,
                language,
                type(exc).__name__,
            )
            if attempt < max_attempts - 1:
                await asyncio.sleep(initial_backoff * (2**attempt))
    return None


def _voice_for(gender: str, language: str) -> str | None:
    table = VOICE_PROFILE_LANGUAGE_VOICES.get(gender, {})
    return table.get(language) or table.get("en")


async def _upload(kind: str, key: str, audio: bytes, *, dry_run: bool) -> str | None:
    from app.services.infra.storage import upload_global_prompt_bytes_to_supabase

    content_type = "audio/wav" if audio.startswith(b"RIFF") else "audio/mpeg"
    if dry_run:
        logger.info(
            "[dry-run] would upload kind=%s key=%s bytes=%d codec=%s",
            kind,
            key,
            len(audio),
            content_type,
        )
        return f"(dry-run) {kind}/{key}"
    return await upload_global_prompt_bytes_to_supabase(kind, key, audio, content_type)


async def seed_disambig_prompts(
    dry_run: bool,
    force: bool = False,
    gap_seconds: float = DEFAULT_REQUEST_GAP_SECONDS,
) -> list[str]:
    from app.services.infra.storage import list_global_prompt_keys_in_supabase

    existing_keys = set() if (force or dry_run) else await list_global_prompt_keys_in_supabase("disambig")
    uploaded: list[str] = []
    for primary in DISAMBIG_PROMPTS:
        if primary not in SUPPORTED_LANGUAGES:
            continue
        voice = _voice_for("female", primary)
        if not voice:
            logger.warning("Skip disambig primary=%s — no voice resolved", primary)
            continue
        prompt_key = disambig_prompt_key(primary)
        if not force and not dry_run and (f"{prompt_key}.mp3" in existing_keys or f"{prompt_key}.wav" in existing_keys):
            logger.info("Disambig prompt already exists primary=%s (skipping)", primary)
            uploaded.append(f"disambig/{primary}")
            continue
        text = disambig_prompt_text(primary)
        synth_lang = primary if primary in DEEPGRAM_VOICE_LANGUAGES else "en"
        audio = await _render(text, voice, synth_lang)
        if not audio:
            continue
        ext = "wav" if audio.startswith(b"RIFF") else "mp3"
        path = await _upload("disambig", f"{prompt_key}.{ext}", audio, dry_run=dry_run)
        if path:
            uploaded.append(path)
            logger.info("Disambig seeded primary=%s voice=%s path=%s", primary, voice, path)
        if gap_seconds > 0:
            await asyncio.sleep(gap_seconds)
    return uploaded


async def seed_switch_acks(
    dry_run: bool,
    force: bool = False,
    gap_seconds: float = DEFAULT_REQUEST_GAP_SECONDS,
) -> list[str]:
    from app.services.infra.storage import list_global_prompt_keys_in_supabase

    existing_keys = set() if (force or dry_run) else await list_global_prompt_keys_in_supabase("switch-ack")
    uploaded: list[str] = []
    for gender in ("female", "male"):
        for target in SWITCH_ACKS:
            if target not in SUPPORTED_LANGUAGES:
                continue
            voice = _voice_for(gender, target)
            if not voice:
                logger.warning("Skip switch-ack gender=%s target=%s — no voice", gender, target)
                continue
            if (
                not force
                and not dry_run
                and (f"{gender}/{target}.mp3" in existing_keys or f"{gender}/{target}.wav" in existing_keys)
            ):
                logger.info("Switch-ack already exists gender=%s target=%s (skipping)", gender, target)
                uploaded.append(f"switch-ack/{gender}/{target}")
                continue
            text = switch_ack_text(target)
            synth_lang = target if target in DEEPGRAM_VOICE_LANGUAGES else "en"
            audio = await _render(text, voice, synth_lang)
            if not audio:
                continue
            ext = "wav" if audio.startswith(b"RIFF") else "mp3"
            path = await _upload("switch-ack", f"{gender}/{target}.{ext}", audio, dry_run=dry_run)
            if path:
                uploaded.append(path)
                logger.info(
                    "Switch-ack seeded gender=%s target=%s voice=%s path=%s",
                    gender,
                    target,
                    voice,
                    path,
                )
            if gap_seconds > 0:
                await asyncio.sleep(gap_seconds)
    return uploaded


async def main_async(dry_run: bool, force: bool = False, gap_seconds: float = DEFAULT_REQUEST_GAP_SECONDS) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        disambig = await seed_disambig_prompts(dry_run, force=force, gap_seconds=gap_seconds)
        acks = await seed_switch_acks(dry_run, force=force, gap_seconds=gap_seconds)
    except Exception:
        logger.exception("Global prompt seed failed")
        return 2
    logger.info("Done. disambig=%d switch_ack=%d", len(disambig), len(acks))
    return 0 if (disambig or acks) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Render audio but skip Supabase upload.")
    parser.add_argument("--force", action="store_true", help="Re-upload even when the Supabase object exists.")
    parser.add_argument(
        "--gap",
        type=float,
        default=DEFAULT_REQUEST_GAP_SECONDS,
        help="Seconds to wait between Deepgram TTS requests to avoid rate limits.",
    )
    args = parser.parse_args()
    return asyncio.run(main_async(dry_run=args.dry_run, force=args.force, gap_seconds=args.gap))


if __name__ == "__main__":
    sys.exit(main())
