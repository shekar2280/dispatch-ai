import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.call import Call

logger = logging.getLogger(__name__)

_CALL_TRANSCRIPTS: dict[UUID, list[dict[str, str]]] = {}
_LOCK = asyncio.Lock()
_CHECKPOINT_EVERY_TURNS = 5


async def record_call_turn(
    call_id: UUID,
    role: str,
    text: str,
    db: AsyncSession | None = None,
):
    async with _LOCK:
        turns = _CALL_TRANSCRIPTS.setdefault(call_id, [])
        turns.append({"role": role, "text": text, "at": datetime.now(UTC).isoformat()})
        should_checkpoint = len(turns) % _CHECKPOINT_EVERY_TURNS == 0
        turns_copy = list(turns)

    if should_checkpoint:
        await _save_transcript_to_db(call_id, turns_copy, db=db)


async def finalize_call_transcript(
    call_id: UUID,
    summary: str | None = None,
    db: AsyncSession | None = None,
):
    async with _LOCK:
        turns = _CALL_TRANSCRIPTS.pop(call_id, [])

    await _save_transcript_to_db(call_id, turns, summary=summary, db=db)


async def _save_transcript_to_db(
    call_id: UUID,
    turns: list[dict[str, str]],
    summary: str | None = None,
    db: AsyncSession | None = None,
):
    if not turns and summary is None:
        return

    async def _execute(session: AsyncSession):
        call = await session.get(Call, call_id)
        if call:
            if turns:
                call.transcript = turns
            if summary is not None:
                call.summary = summary
            await session.commit()

    try:
        if db is not None:
            await _execute(db)
        else:
            async with AsyncSessionLocal() as session:
                await _execute(session)
    except Exception as exc:
        logger.error(f"Failed to persist transcript for call {call_id}: {exc}")
