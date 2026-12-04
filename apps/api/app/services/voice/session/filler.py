import asyncio
import json
import logging
import time
from contextvars import ContextVar
from functools import wraps

from app.services.voice.session.filler_phrases import FillerPicker

logger = logging.getLogger(__name__)

FILLER_FIRST_DELAY_SECONDS = 1.5
FILLER_REPEAT_SECONDS = 7.0
MAX_FILLERS_PER_TOOL = 4
SLOW_READ_TOOL_TIMEOUT_SECONDS = 25.0

INLINE_PROGRESS: ContextVar[bool] = ContextVar("voice_inline_progress", default=False)


def _slow_tool_result(scenario_key: str) -> str:
    return json.dumps(
        {
            "status": "busy",
            "tool": scenario_key,
            "message": (
                "The scheduling system is responding slowly. Tell the caller you are still checking "
                "and ask them to hold briefly, or offer to try again or contact reception. "
                "Do not invent slots or claim a booking was made."
            ),
        }
    )


def _picker_for(agent) -> FillerPicker:
    picker = getattr(agent, "_filler_picker", None)
    if picker is None:
        picker = FillerPicker()
        agent._filler_picker = picker
    return picker


async def _record_outcome(agent, inline: bool, ok: bool) -> None:
    if inline:
        return
    record = getattr(agent, "_record_backend_outcome", None)
    if record is None:
        return
    try:
        await record(ok)
    except Exception:
        logger.warning("Backend outcome tracking failed", exc_info=True)


def with_delayed_voice_filler(scenario_key: str, *, read_only: bool = False):
    def decorate(tool_func):
        @wraps(tool_func)
        async def wrapped(agent, *args, **kwargs):
            started = time.perf_counter()
            inline = INLINE_PROGRESS.get()
            outcome = "ok"
            operation = asyncio.create_task(tool_func(agent, *args, **kwargs))
            finished = asyncio.Event()

            async def speak_while_waiting():
                if INLINE_PROGRESS.get():
                    return
                delay = FILLER_FIRST_DELAY_SECONDS
                for idx in range(MAX_FILLERS_PER_TOOL):
                    try:
                        await asyncio.wait_for(finished.wait(), timeout=delay)
                        return
                    except TimeoutError:
                        pass
                    try:
                        cue = _picker_for(agent).pick(
                            getattr(agent, "language", None) or "en",
                            scenario_key,
                            first=idx == 0,
                        )
                        agent.session.say(
                            cue,
                            allow_interruptions=True,
                            add_to_chat_ctx=False,
                        )
                    except Exception:
                        logger.warning("Voice progress cue failed for %s", scenario_key, exc_info=True)
                        return
                    delay = FILLER_REPEAT_SECONDS

            filler = asyncio.create_task(speak_while_waiting())
            try:
                if read_only:
                    try:
                        result = await asyncio.wait_for(operation, timeout=SLOW_READ_TOOL_TIMEOUT_SECONDS)
                    except TimeoutError:
                        logger.warning(
                            "Read tool %s exceeded %.0fs; returning busy result",
                            scenario_key,
                            SLOW_READ_TOOL_TIMEOUT_SECONDS,
                        )
                        outcome = "timeout"
                        result = _slow_tool_result(scenario_key)
                else:
                    result = await operation
            except asyncio.CancelledError:
                outcome = "cancelled"
                finished.set()
                filler.cancel()
                await asyncio.gather(filler, return_exceptions=True)
                raise
            except BaseException:
                outcome = "error"
                finished.set()
                filler.cancel()
                await asyncio.gather(filler, return_exceptions=True)
                await _record_outcome(agent, inline, False)
                raise
            finally:
                finished.set()
                if read_only and not operation.done():
                    operation.cancel()
                    await asyncio.gather(operation, return_exceptions=True)
                logger.info(
                    "voice_tool_timing tool=%s call=%s elapsed_ms=%d outcome=%s",
                    scenario_key,
                    getattr(agent, "call_session_id", None),
                    round((time.perf_counter() - started) * 1000),
                    outcome,
                )

            if not filler.done():
                filler.cancel()
            await asyncio.gather(filler, return_exceptions=True)
            await _record_outcome(agent, inline, outcome == "ok")
            return result

        return wrapped

    return decorate
