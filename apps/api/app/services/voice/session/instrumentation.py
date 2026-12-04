import asyncio
import logging
import re
from typing import Any

from livekit.agents import stt
from livekit.agents.llm.chat_context import Instructions
from livekit.agents.voice import Agent
from livekit.agents.voice.generation import INSTRUCTIONS_MESSAGE_ID, update_instructions

logger = logging.getLogger(__name__)

STALLED_INTERIM_SECONDS = 2.5
_SOURCE_DONE = object()


def _comparable(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", "", text or "").casefold().split())


async def promote_stalled_interims(source, *, call_id=None, stall_seconds: float = STALLED_INTERIM_SECONDS):
    queue: asyncio.Queue = asyncio.Queue()

    async def pump():
        try:
            async for event in source:
                await queue.put(event)
        finally:
            await queue.put(_SOURCE_DONE)

    pump_task = asyncio.create_task(pump())
    stalled: Any = None
    promoted: str | None = None
    try:
        while True:
            try:
                event = await (asyncio.wait_for(queue.get(), stall_seconds) if stalled else queue.get())
            except TimeoutError:
                text = stalled.alternatives[0].text
                logger.warning("stt_final_missing call=%s promoting interim after %.1fs", call_id, stall_seconds)
                promoted = _comparable(text)
                yield stt.SpeechEvent(
                    type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                    request_id=stalled.request_id,
                    alternatives=stalled.alternatives,
                )
                stalled = None
                continue
            if event is _SOURCE_DONE:
                return
            event_type = getattr(event, "type", None)
            alternatives = getattr(event, "alternatives", None) or []
            text = alternatives[0].text if alternatives else ""
            if event_type == stt.SpeechEventType.INTERIM_TRANSCRIPT:
                stalled = event if text.strip() else None
            elif event_type == stt.SpeechEventType.FINAL_TRANSCRIPT:
                stalled = None
                if promoted is not None:
                    duplicate = _comparable(text) == promoted
                    promoted = None
                    if duplicate:
                        continue
            yield event
    finally:
        pump_task.cancel()


async def tap_stt_node(agent: Agent, audio, model_settings):
    async def _tapped_audio():
        async for frame in audio:
            tap = getattr(agent, "audio_frame_tap", None)
            if tap is not None:
                tap(frame)
            yield frame

    source = Agent.default.stt_node(agent, _tapped_audio(), model_settings)
    async for event in promote_stalled_interims(source, call_id=getattr(agent, "call_session_id", None)):
        event_tap = getattr(agent, "stt_event_tap", None)
        if event_tap is not None:
            event_tap(event)
        record_stt_confidence(agent, event)
        yield event


def record_stt_confidence(agent: Agent, event: Any) -> None:
    event_type = getattr(event, "type", None)
    if event_type and str(event_type).lower() not in {"final_transcript", "finaltranscript"}:
        return
    alternatives = getattr(event, "alternatives", None)
    if not alternatives:
        return
    first = alternatives[0]
    confidence = getattr(first, "confidence", None)
    if confidence is None and isinstance(first, dict):
        confidence = first.get("confidence")
    if confidence is None:
        return
    try:
        value = float(confidence)
    except (TypeError, ValueError):
        return
    agent.last_stt_confidence = value
    history = getattr(agent, "stt_confidence_history", None)
    if isinstance(history, list):
        history.append(value)
        if len(history) > 16:
            del history[0]
    from app.core.config import settings

    if value < settings.VOICE_STT_CONFIDENCE_LOW:
        telemetry = getattr(agent, "telemetry", None)
        if telemetry is not None and hasattr(telemetry, "record_quality_event"):
            telemetry.record_quality_event("low_stt_confidence", {"confidence": round(value, 3)})


def sync_turn_context(
    turn_ctx: Any,
    instructions: Any,
    *,
    isolate_turns: bool = False,
) -> None:
    if turn_ctx is None:
        return
    items = getattr(turn_ctx, "items", None)
    if isolate_turns and isinstance(items, list):
        turn_ctx.items = [item for item in items if getattr(item, "id", None) == INSTRUCTIONS_MESSAGE_ID]
    if (
        isinstance(instructions, (str, Instructions))
        and hasattr(turn_ctx, "index_by_id")
        and isinstance(getattr(turn_ctx, "items", None), list)
    ):
        update_instructions(turn_ctx, instructions=instructions, add_if_missing=True)
