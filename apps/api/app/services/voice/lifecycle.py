import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.call import Call
from app.services.billing.voice_quota import settle_call_usage
from app.services.voice.observability.call_logger import finalize_call_transcript

logger = logging.getLogger(__name__)


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def call_deadline(call: Call) -> datetime | None:
    if call.ended_at is not None or not call.reserved_seconds or not call.started_at:
        return None
    return _aware(call.started_at) + timedelta(seconds=int(call.reserved_seconds))


async def activate_call(call_id: UUID) -> datetime:
    async with AsyncSessionLocal() as db:
        call = await db.get(Call, call_id)
    deadline = call_deadline(call) if call else None
    if deadline is None:
        raise ValueError("Call has no active voice reservation")
    return deadline


def _json_safe(telemetry: dict[str, Any] | None) -> dict[str, Any] | None:
    if not telemetry:
        return None
    try:
        return json.loads(json.dumps(telemetry, default=str))
    except (TypeError, ValueError):
        return None


CLIENT_REPORTED_END_REASONS = frozenset({"caller_abandoned", "simulator_ended", "line_busy"})


def _log_voice_telemetry(call_id: UUID, telemetry: dict[str, Any]) -> None:
    try:
        serialized = json.dumps({"call_id": str(call_id), "voice_telemetry": telemetry}, default=str)
    except (TypeError, ValueError):
        logger.debug("Dropping unserializable telemetry for call %s", call_id)
        return
    logger.info("voice_telemetry_emit %s", serialized)


async def _persist_call_diagnostics(call_id: UUID, end_reason: str | None, telemetry: dict[str, Any] | None) -> None:
    safe = _json_safe(telemetry)
    if not end_reason and safe is None:
        return
    try:
        async with AsyncSessionLocal() as db:
            call = await db.get(Call, call_id)
            if not call:
                return
            if end_reason and (
                not call.end_reason
                or (call.end_reason in CLIENT_REPORTED_END_REASONS and end_reason not in CLIENT_REPORTED_END_REASONS)
            ):
                call.end_reason = end_reason[:120]
            if safe is not None:
                call.telemetry = safe
            await db.commit()
    except Exception:
        logger.warning("Failed to persist diagnostics for call %s", call_id, exc_info=True)


OFFERED_LANGUAGES = frozenset({"en", "hi", "bn", "gu", "kn", "mr", "ta", "te"})


async def end_call_lifecycle(
    call_id: UUID,
    duration_seconds: int,
    summary: str | None = None,
    telemetry: dict[str, Any] | None = None,
    end_reason: str | None = None,
    language: str | None = None,
) -> None:
    async with AsyncSessionLocal() as db:
        await settle_call_usage(db, call_id, duration_seconds)
        await finalize_call_transcript(call_id, summary=summary, db=db)

    await _persist_call_diagnostics(call_id, end_reason, telemetry)
    if language and language in OFFERED_LANGUAGES:
        async with AsyncSessionLocal() as db:
            call = await db.get(Call, call_id)
            if call:
                call.language = language
                await db.commit()
    try:
        from app.services.costs.metered import record_call_usage

        async with AsyncSessionLocal() as db:
            call = await db.get(Call, call_id)
            if call:
                await record_call_usage(db, call)
    except Exception:
        logger.warning("Failed recording metered usage for call %s", call_id, exc_info=True)
    if telemetry:
        _log_voice_telemetry(call_id, telemetry)


_OUTCOME_BY_TRACKER = {
    "appointment_booked": "booking",
    "appointment_cancelled": "cancel",
    "emergency_deflected": "emergency",
    "transferred_to_staff": "transferred",
    "staff_takeover": "transferred",
    "booking_failed": "other",
    "cancellation_failed": "other",
    "staff_transfer_unavailable": "other",
    "completed": "inquiry",
    "inquiry": "inquiry",
}


def call_outcome_for(tracker_outcome: str | None, caller_spoke: bool) -> str | None:
    outcome = _OUTCOME_BY_TRACKER.get(tracker_outcome or "")
    if outcome == "inquiry" and not caller_spoke:
        return None
    return outcome


async def terminate_call(
    call_id: UUID,
    org_id: UUID,
    reason: str | None = None,
    summary: str | None = None,
    telemetry: dict[str, Any] | None = None,
    outcome: str | None = None,
    language: str | None = None,
) -> None:
    now = datetime.now(UTC)
    duration = 0
    async with AsyncSessionLocal() as db:
        call = await db.get(Call, call_id)
        if call:
            changed = False
            if summary:
                call.summary = summary
                changed = True
            if outcome and (call.outcome is None or outcome == "emergency"):
                call.outcome = outcome
                changed = True
            if changed:
                await db.commit()
            if call.started_at and call.ended_at is None:
                started_at = call.started_at.replace(tzinfo=UTC) if call.started_at.tzinfo is None else call.started_at
                duration = max(0, int((now - started_at).total_seconds()))
            elif call.duration_seconds:
                duration = call.duration_seconds
    await end_call_lifecycle(
        call_id, duration, summary=summary, telemetry=telemetry, end_reason=reason, language=language
    )


async def _cleanup_livekit(room_name: str) -> None:
    if not room_name or not settings.LIVEKIT_URL or not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
        return
    try:
        from livekit.api import DeleteRoomRequest, LiveKitAPI

        async with LiveKitAPI(
            url=settings.LIVEKIT_URL,
            api_key=settings.LIVEKIT_API_KEY,
            api_secret=settings.LIVEKIT_API_SECRET,
        ) as lkapi:
            await lkapi.room.delete_room(DeleteRoomRequest(room=room_name))
    except Exception:
        logger.debug("LiveKit room cleanup skipped for %s", room_name, exc_info=True)


async def reconcile_stale_db_calls() -> int:
    from sqlalchemy import select

    now = datetime.now(UTC)
    grace = timedelta(seconds=settings.VOICE_CALL_GRACE_SECONDS)
    earliest_overdue = now - grace - timedelta(seconds=settings.VOICE_MIN_CALL_SECONDS)
    reconciled = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Call)
            .where(Call.ended_at.is_(None), Call.started_at < earliest_overdue)
            .order_by(Call.started_at)
            .limit(200)
        )
        open_calls = list(result.scalars().all())

    for call in open_calls:
        started_at = _aware(call.started_at)
        allowed_seconds = int(call.reserved_seconds or settings.VOICE_MAX_CALL_SECONDS)
        if started_at + timedelta(seconds=allowed_seconds) + grace > now:
            continue
        try:
            raw_duration = max(0, int((now - started_at).total_seconds()))
            duration = min(allowed_seconds, raw_duration)
            await end_call_lifecycle(
                call.id,
                duration,
                summary="Call ended: voice allowance window closed",
                end_reason="allowance_window_closed",
            )
            await _cleanup_livekit(f"call_{call.id.hex}")
            reconciled += 1
        except Exception:
            logger.warning("Failed to reconcile stale DB call %s", call.id)

    return reconciled


async def reconciliation_loop():
    while True:
        try:
            await asyncio.sleep(15)
            from app.services.infra.job_heartbeat import run_with_heartbeat

            await run_with_heartbeat("reconciliation", reconcile_stale_db_calls)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Stale call reconciliation failed", exc_info=True)
