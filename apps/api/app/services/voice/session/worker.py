import asyncio
import logging
import multiprocessing.connection  # noqa: F401
import os

from livekit.agents import (
    AutoSubscribe,
    JobContext,
    JobProcess,
    WorkerOptions,
    cli,
)
from sqlalchemy import select

from app.core.database import AsyncSessionLocal, engine
from app.models.call import Call
from app.models.organization import Organization
from app.services.voice.lifecycle import call_deadline
from app.services.voice.session.call_context import parse_participant_call_context
from app.services.voice.session.session import run_clinic_session

logger = logging.getLogger("app.services.voice.session.worker")
logging.getLogger("hpack").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


async def _warm_database_pool() -> None:
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(select(1))
    except Exception:
        logger.warning("Database warm-up failed; first tool call may be slow", exc_info=True)


async def entrypoint(ctx: JobContext):
    await engine.dispose(close=False)
    logging.getLogger("livekit.agents").setLevel(logging.WARNING)
    logging.getLogger("livekit.plugins").setLevel(logging.WARNING)
    warmup = asyncio.create_task(_warm_database_pool())
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    await warmup
    participant = await asyncio.wait_for(ctx.wait_for_participant(), 30)

    try:
        context = parse_participant_call_context(participant.metadata, dict(participant.attributes))
        async with AsyncSessionLocal() as db:
            call = await db.get(Call, context.call_id) if context.call_id else None
            if call is None or call_deadline(call) is None:
                raise ValueError("Call was not admitted or has already ended")
            if context.org_id and str(context.org_id) != str(call.org_id):
                raise ValueError("Call organization mismatch")
            org = await db.get(Organization, call.org_id)
            if not org:
                raise ValueError("Call organization does not exist")
            caller_phone = call.caller_phone or context.caller_phone or "+1000000000"
            caller_name = context.caller_name or "Caller"
    except (ValueError, TypeError):
        logger.warning("Rejecting worker session with invalid call context")
        await ctx.room.disconnect()
        return

    is_lang_test = context.call_mode == "language_test"
    await run_clinic_session(
        ctx=ctx,
        org=org,
        caller_phone=caller_phone,
        caller_name=caller_name,
        stt_provider="deepgram",
        call_session_id=call.id,
        participant_identity=participant.identity,
        browser_audio_processed=False,
        call_mode="language_test" if is_lang_test else "receptionist",
    )


def prewarm(proc: JobProcess):
    import importlib

    from livekit.plugins import silero
    from sqlalchemy.orm import configure_mappers

    from app.services.voice.session.tools import ClinicVoiceAgent

    importlib.import_module("app.services.clinic.config")
    importlib.import_module("app.services.voice.language.controller")
    importlib.import_module("app.services.voice.language.turn_coordinator")
    importlib.import_module("app.services.voice.providers.cost_ledger")
    importlib.import_module("app.services.costs.metered")
    importlib.import_module("app.services.voice.workflow.spoken")
    importlib.import_module("app.services.voice.providers.router")
    importlib.import_module("app.services.audio.greeting_playback")
    importlib.import_module("app.services.voice.providers.circuit_breaker")
    importlib.import_module("openai.lib.streaming.chat._types")
    importlib.import_module("openai.pagination")
    importlib.import_module("openai.resources.models")
    importlib.import_module("openai.resources.audio")
    importlib.import_module("livekit.plugins.google")
    importlib.import_module("livekit.plugins.openai")
    importlib.import_module("livekit.plugins.openai.realtime")
    importlib.import_module("google.genai.types")
    importlib.import_module("openai.types.realtime.realtime_response")
    importlib.import_module("anyio._core._sockets")
    from app.services.voice.providers.budget import voice_tokenizer

    voice_tokenizer()
    configure_mappers()
    proc.userdata["vad"] = silero.VAD.load(min_silence_duration=0.5)
    ClinicVoiceAgent(system_prompt="Warmup instructions")


if __name__ == "__main__":
    logging.getLogger("livekit.agents").setLevel(logging.WARNING)
    idle_processes = max(0, int(os.environ.get("VOICE_IDLE_PROCESSES", "1")))
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            num_idle_processes=idle_processes,
            initialize_process_timeout=60,
            shutdown_process_timeout=60,
        )
    )
