import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.call import Call
from app.services.infra.storage import CALL_RECORDING_BUCKET, _call_storage_client

logger = logging.getLogger(__name__)


def _storage_object_path(recording_path: str) -> str:
    prefix = f"{CALL_RECORDING_BUCKET}/"
    return recording_path[len(prefix) :] if recording_path.startswith(prefix) else recording_path


async def purge_expired_audio_recordings(batch_size: int = 100) -> int:
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=settings.VOICE_AUDIO_RETENTION_DAYS)
    purged_count = 0

    async with AsyncSessionLocal() as db:
        query = (
            select(Call)
            .where(
                Call.ended_at < cutoff,
                Call.recording_path.is_not(None),
            )
            .limit(batch_size)
        )
        calls = (await db.scalars(query)).all()
        if not calls:
            return 0

        paths_to_delete = [_storage_object_path(c.recording_path) for c in calls if c.recording_path]

        try:
            client = _call_storage_client()
            if client and paths_to_delete:
                await asyncio.to_thread(client.storage.from_(CALL_RECORDING_BUCKET).remove, paths_to_delete)
        except Exception as exc:
            logger.warning("Failed to delete audio paths from storage: %s", exc)

        for call in calls:
            call.recording_path = None
            call.audio_purged_at = now
            purged_count += 1

        await db.commit()

    return purged_count


async def purge_org_audio(org_id) -> int:
    now = datetime.now(UTC)
    purged = 0
    async with AsyncSessionLocal() as db:
        calls = (await db.scalars(select(Call).where(Call.org_id == org_id, Call.recording_path.is_not(None)))).all()
        if not calls:
            return 0
        paths = [_storage_object_path(c.recording_path) for c in calls if c.recording_path]
        try:
            client = _call_storage_client()
            if client and paths:
                await asyncio.to_thread(client.storage.from_(CALL_RECORDING_BUCKET).remove, paths)
        except Exception as exc:
            logger.warning("Failed to delete org audio paths: %s", exc)
        for call in calls:
            call.recording_path = None
            call.audio_purged_at = now
            purged += 1
        await db.commit()
    return purged


async def scrub_expired_transcripts(batch_size: int = 500) -> int:
    retention_days = settings.VOICE_TRANSCRIPT_RETENTION_DAYS
    if retention_days <= 0:
        return 0

    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    async with AsyncSessionLocal() as db:
        res = await db.execute(
            update(Call).where(Call.ended_at < cutoff, Call.summary.is_not(None)).values(transcript=[], summary=None)
        )
        await db.commit()
        return res.rowcount or 0


purge_expired_calls = scrub_expired_transcripts
redact_expired_transcripts = scrub_expired_transcripts


async def run_daily_retention_sweep() -> dict:
    purged_audio = 0
    scrubbed = 0
    try:
        purged_audio = await purge_expired_audio_recordings()
    except Exception as exc:
        logger.exception("audio retention sweep failed: %s", exc)
    try:
        scrubbed = await scrub_expired_transcripts()
    except Exception as exc:
        logger.exception("transcript retention sweep failed: %s", exc)
    return {"purged_audio": purged_audio, "scrubbed_transcripts": scrubbed}


async def retention_sweep_loop() -> None:
    from app.services.infra.job_heartbeat import run_with_heartbeat

    interval = max(1, settings.VOICE_RETENTION_SWEEP_INTERVAL_HOURS) * 3600
    await asyncio.sleep(60)
    while True:
        try:
            result = await run_with_heartbeat("retention_sweep", run_daily_retention_sweep)
            logger.info(
                "retention_sweep_complete audio=%s transcripts=%s",
                result.get("purged_audio"),
                result.get("scrubbed_transcripts"),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("retention_sweep_failed: %s", exc)
        await asyncio.sleep(interval)
