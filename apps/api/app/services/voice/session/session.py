import asyncio
import json
import logging
from contextlib import suppress
from datetime import UTC, datetime

from livekit.agents import APIConnectOptions, JobContext, llm, room_io
from livekit.agents.voice import AgentSession
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.plugins import deepgram, silero

from app.core.clinic_config import require_clinic_timezone
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.services.audio.call_recording import CallRecorder
from app.services.audio.greeting_playback import (
    greeting_frames as _global_prompt_frames,
)
from app.services.audio.greeting_playback import (
    load_global_prompt_frames,
)
from app.services.voice.country_emergency import resolve_emergency_phone
from app.services.voice.language.acoustic_detector import (
    GroqWhisperLanguageDetector,
    TurnAudioCollector,
)
from app.services.voice.language.disambiguation import LanguageDisambigCoordinator
from app.services.voice.language.localization import guard_phrase, switch_ack_text, transfer_phrase
from app.services.voice.language.locked_guard import LockedLanguageGuard
from app.services.voice.language.turn_coordinator import TurnLanguageCoordinator
from app.services.voice.lifecycle import _cleanup_livekit, activate_call, terminate_call
from app.services.voice.observability.call_logger import record_call_turn
from app.services.voice.observability.telemetry import VoiceTelemetry
from app.services.voice.providers.diagnostics import ErrorCategory, classify_provider_error
from app.services.voice.session.prompts import (
    LANGUAGE_NAMES,
    build_clinic_prompt,
    build_language_test_prompt,
    build_language_test_startup_prompt,
)
from app.services.voice.session.session_control import until_stopped
from app.services.voice.session.tools import ClinicVoiceAgent, LanguageTestVoiceAgent
from app.services.voice.transfer import (
    HOLD_REPEAT_SECONDS,
    TRANSFER_WAIT_SECONDS,
    build_transfer_summary,
    clear_transfer_request,
    publish_transfer_request,
)
from app.services.voice.workflow.closing import asks_anything_else
from app.services.voice.workflow.state import WorkflowStage

logger = logging.getLogger(__name__)


DEFAULT_STT_ENDPOINTING_MS = 250
DEFAULT_STT_UTTERANCE_END_MS = 1000
SILENCE_IDLE_TIMEOUT_SECONDS = 15
LLM_CONNECT_MAX_RETRY = 1
MAX_UNRECOGNIZED_LANGUAGE_TURNS = 3
MAX_SLOT_SEARCH_ATTEMPTS = 4


async def _speak_and_stop_on_guard_timeout(
    session, stop: asyncio.Event, reason: str, language: str | None = "en"
) -> None:
    from app.services.voice.language.localization import end_notice

    if not stop.is_set():
        notice = end_notice("time_limit" if reason == "time_limit" else "idle", language)
        with suppress(Exception):
            await asyncio.wait_for(
                session.say(notice, allow_interruptions=False),
                timeout=3.0,
            )
    stop.set()


async def _notify_and_end_on_provider_error(session, agent, stop: asyncio.Event, end_reason: str) -> None:
    from app.services.voice.language.localization import end_notice

    if not stop.is_set():
        transferred = False
        if end_reason != "tts_failure" and hasattr(agent, "_transfer_to_staff"):
            with suppress(Exception):
                transferred = bool(await asyncio.wait_for(agent._transfer_to_staff(end_reason), timeout=3.0))
        notice = end_notice("technical_transfer" if transferred else "technical_end", getattr(agent, "language", None))
        with suppress(Exception):
            await asyncio.wait_for(session.say(notice, allow_interruptions=False), timeout=4.0)
        if transferred:
            return
    stop.set()


async def run_clinic_session(
    ctx: JobContext,
    org,
    caller_phone: str,
    caller_name=None,
    stt_provider="deepgram",
    call_session_id=None,
    participant_identity=None,
    browser_audio_processed=False,
    call_mode="receptionist",
):
    if not call_session_id or not participant_identity:
        raise ValueError("An admitted call and bound caller are required")
    recovery_ctx = None
    from app.services.audio.voice_configuration import (
        LANGUAGES,
        build_live_tts,
        configuration_for_org,
        greeting_for_org,
        resolve_profile_speech_route,
        resolve_speech_route,
    )
    from app.services.voice.language.controller import (
        SUPPORTED_LANGUAGES,
        LanguageController,
        LanguageGateResult,
        build_language_routing_telemetry,
        language_display_name,
        log_language_routing,
        normalize_language_code,
        persist_language_routing,
        resolve_initial_stt_route,
        resolve_stt_route,
    )
    from app.services.voice.language.localization import fallback_choice_prompt, phrase
    from app.services.voice.language.region_fsm import (
        RegionLanguageStateMachine,
        RegionStateAction,
    )

    voice_config = configuration_for_org(org)
    configured_language = voice_config.language
    language_controller = LanguageController(default_language=configured_language)
    use_region_router = (
        call_mode != "language_test"
        and voice_config.routing_mode == "primary_fallback"
        and not settings.VOICE_LANGUAGE_DISAMBIG_ENABLED
    )
    if call_mode != "language_test" and not use_region_router:
        language_controller.lock_explicit_choice(configured_language, source="clinic_primary")
    region_state_machine = (
        RegionLanguageStateMachine(
            primary_language=configured_language,
            fallback_languages=voice_config.fallback_languages,
        )
        if use_region_router
        else None
    )
    recovery_ctx = None
    if call_mode != "language_test":
        from app.services.voice.workflow.recovery import load_recovery_context

        recovery_ctx = await load_recovery_context(org.id, caller_phone)
    locked_language = configured_language
    greeting = greeting_for_org(org, voice_config)
    if recovery_ctx:
        from app.services.voice.workflow.recovery import build_recovery_greeting

        greeting = build_recovery_greeting(org.name, recovery_ctx, locked_language)
    workflow_stage = "intake"

    mode = (org.voice_settings or {}).get("ai_language_mode") or (org.voice_settings or {}).get("language_mode")
    initial_multilingual = (call_mode == "language_test") or (
        not recovery_ctx
        and region_state_machine is None
        and mode != "monolingual"
        and not settings.VOICE_LANGUAGE_DISAMBIG_ENABLED
    )
    voice_name = (org.voice_settings or {}).get("voice") or (org.voice_settings or {}).get("ai_voice_name")
    profile_route = resolve_profile_speech_route(voice_name, locked_language)
    speech_route = profile_route.speech_route
    stt_route = resolve_initial_stt_route(locked_language, allow_multilingual=initial_multilingual)

    routing_telemetry = build_language_routing_telemetry(
        configured_default_language=configured_language,
        detected_language=locked_language,
        locked_language=locked_language,
        confidence=language_controller._locked_result.confidence if language_controller._locked_result else 1.0,
        detection_provider=language_controller._locked_result.source
        if language_controller._locked_result
        else "default",
        detection_model=stt_route.model,
        stt_route=stt_route,
        tts_route=speech_route,
        profile_route=profile_route,
        fallback_reason=language_controller._locked_result.reason if language_controller._locked_result else "none",
    )
    try:
        async with AsyncSessionLocal() as db:
            await persist_language_routing(
                db=db,
                call_session_id=call_session_id,
                org_id=org.id,
                routing_payload=routing_telemetry,
            )
    except Exception:
        logger.warning("Language routing persistence bypassed for call %s", call_session_id, exc_info=True)

    log_language_routing(
        call_id=call_session_id,
        profile_id=profile_route.profile_id,
        locked_language=locked_language,
        stt_route=stt_route,
        tts_route=speech_route,
        confidence=language_controller._locked_result.confidence if language_controller._locked_result else 1.0,
        fallback_reason=language_controller._locked_result.reason if language_controller._locked_result else "none",
    )

    emergency_phone = resolve_emergency_phone(org.emergency_phone, org.country_code)
    async with AsyncSessionLocal() as db:
        from app.services.clinic.config import get_cached_clinic_context

        clinic = await get_cached_clinic_context(org.id, db)
        prompt = await build_clinic_prompt(
            db=db,
            org_id=org.id,
            clinic_name=org.name,
            tz_name=require_clinic_timezone(org),
            caller_name=caller_name,
            caller_phone=caller_phone,
            closure_notice=clinic.get("closure_notice"),
            custom_greeting=greeting,
            emergency_deflection_phone=emergency_phone,
            language=locked_language,
        )
    voice = speech_route.voice_id
    stt_keyterms: list[str] = []
    try:
        from app.services.voice.language.keyterms import collect_org_keyterms

        async with AsyncSessionLocal() as db:
            stt_keyterms = await collect_org_keyterms(db, org.id, org=org)
    except Exception:
        logger.warning("Keyterm collection failed call=%s", call_session_id, exc_info=True)

    def build_stt_plugin(route):
        kwargs = {
            "model": route.model,
            "language": route.provider_language,
            "api_key": settings.DEEPGRAM_API_KEY,
            "tags": [f"call:{call_session_id}", f"org:{org.id}", f"env:{settings.ENVIRONMENT}"],
            "interim_results": True,
            "punctuate": True,
            "smart_format": True,
            "endpointing_ms": DEFAULT_STT_ENDPOINTING_MS,
            "utterance_end_ms": DEFAULT_STT_UTTERANCE_END_MS,
        }
        if stt_keyterms:
            try:
                return deepgram.STT(keyterm=stt_keyterms, **kwargs)
            except TypeError:
                try:
                    return deepgram.STT(keyterms=stt_keyterms, **kwargs)
                except TypeError:
                    logger.info("Deepgram STT plugin without keyterms support; proceeding without keyterm bias")
        return deepgram.STT(**kwargs)

    def build_tts_plugin(route):
        tts = build_live_tts(route)
        if not voice_config.fallback_voice_id:
            return tts
        from livekit.agents.tts import FallbackAdapter

        try:
            fallback_route = resolve_speech_route(voice_config.fallback_voice_id, route.language)
        except ValueError:
            return tts
        return FallbackAdapter(
            [
                tts,
                build_live_tts(fallback_route),
            ],
            max_retry_per_tts=0,
        )

    stt_plugin = build_stt_plugin(stt_route)
    tts_plugin = build_tts_plugin(speech_route)
    from app.services.audio.greeting_playback import greeting_frames, load_greeting_frames

    saved_greeting = None
    if not recovery_ctx and call_mode != "language_test":
        saved_greeting = await load_greeting_frames(org, speech_route, greeting)
        if saved_greeting is None:
            from app.services.clinic.organization import schedule_greeting_refresh

            schedule_greeting_refresh(org.id)
    from app.services.voice.providers.circuit_breaker import circuit_breaker
    from app.services.voice.providers.router import provider_router, route_key

    route = provider_router.select_route()
    selected_provider = route.provider
    selected_model = route.model
    from app.services.voice.providers.llm_factory import build_llm_for_route

    llm_plugin = build_llm_for_route(route)
    vad_plugin = getattr(getattr(ctx, "proc", None), "userdata", {}).get("vad")
    if vad_plugin is None:
        vad_plugin = silero.VAD.load(min_silence_duration=0.35)
    session = AgentSession(
        stt=stt_plugin,
        tts=tts_plugin,
        llm=llm_plugin,
        vad=vad_plugin,
        turn_handling={
            "interruption": {
                "enabled": True,
                "mode": "vad",
                "min_duration": 0.5,
                "min_words": 1,
                "resume_false_interruption": True,
            },
            "endpointing": {"min_delay": 0.5, "max_delay": 1.2},
            "preemptive_generation": {"enabled": False},
        },
        max_tool_steps=2,
        conn_options=SessionConnectOptions(
            llm_conn_options=APIConnectOptions(
                max_retry=LLM_CONNECT_MAX_RETRY, timeout=settings.VOICE_LLM_TIMEOUT_SECONDS, retry_interval=0.5
            ),
            stt_conn_options=APIConnectOptions(max_retry=2, timeout=5.0, retry_interval=0.5),
            tts_conn_options=APIConnectOptions(max_retry=1, timeout=5.0, retry_interval=0.5),
        ),
    )
    telemetry = VoiceTelemetry(
        call_session_id=call_session_id, provider=selected_provider, model=selected_model, workflow_stage=workflow_stage
    )
    if route.is_fallback:
        telemetry.record_quality_event("model_fallback", {"provider": selected_provider, "model": selected_model})
    if call_mode == "language_test":
        prompt = build_language_test_startup_prompt()
        agent = LanguageTestVoiceAgent(
            system_prompt=prompt,
            language=locked_language,
            room=ctx.room,
        )
    else:
        agent = ClinicVoiceAgent(
            system_prompt=prompt,
            org_id=org.id,
            caller_phone=caller_phone,
            emergency_phone=emergency_phone,
            room=ctx.room,
            language=locked_language,
        )
    agent.call_session_id = call_session_id
    agent.clinic_tz = require_clinic_timezone(org)
    agent.telemetry = telemetry
    agent.provider = selected_provider
    agent.model = selected_model
    agent.llm_plugin_provider = selected_provider
    agent.llm_plugin_model = selected_model
    agent.workflow_stage = workflow_stage
    if recovery_ctx and isinstance(agent, ClinicVoiceAgent):
        agent.recovery_context = recovery_ctx
        agent.workflow.recovery_offered = True
        agent.workflow.resumed_from_call_id = str(recovery_ctx.original_call_id)
        agent.workflow.transition_to(WorkflowStage.RECOVERY)
    recorder = CallRecorder(ctx.room, org.id, call_session_id)
    record_audio = True
    turns, seen_items = [], set()
    stop = asyncio.Event()
    end_reason = "caller_disconnected"
    last_activity = asyncio.get_running_loop().time()
    activated = False
    durable_tasks = set()
    background_io: set[asyncio.Task] = set()

    def publish_room_event(event_type: str, **payload):
        if not getattr(ctx.room, "local_participant", None):
            return
        message = json.dumps({"type": event_type, "call_id": str(call_session_id), **payload}).encode("utf-8")
        schedule(ctx.room.local_participant.publish_data(message, reliable=True))

    def schedule(coro):
        task = asyncio.create_task(coro)
        durable_tasks.add(task)

        def finished(completed):
            durable_tasks.discard(completed)
            if not completed.cancelled() and completed.exception():
                logger.error("Call persistence failed", exc_info=completed.exception())
                stop.set()

        task.add_done_callback(finished)

    settled_language: str | None = (
        language_controller.locked_language if language_controller.is_substantively_locked else None
    )
    audio_collector = TurnAudioCollector()
    acoustic_detector = GroqWhisperLanguageDetector()

    async def apply_language_switch(new_lang: str, gate_result):
        nonlocal speech_route, profile_route, stt_route, stt_plugin, tts_plugin, voice, settled_language
        try:
            is_provisional = bool(getattr(gate_result, "provisional", False))
            is_unsupported = gate_result.reason == "unsupported_language"
            is_low_conf = gate_result.reason in {"unidentified_candidate", "low_confidence"}
            normalized_target = normalize_language_code(new_lang)
            candidate_raw = getattr(gate_result, "candidate_language", None) or new_lang
            candidate_norm = normalize_language_code(candidate_raw) or (
                str(candidate_raw).strip().lower() if candidate_raw else None
            )
            fallback_lang = configured_language if configured_language in SUPPORTED_LANGUAGES else "en"
            if is_unsupported or is_low_conf or not normalized_target or normalized_target not in SUPPORTED_LANGUAGES:
                effective_lang = "en" if is_unsupported else fallback_lang
                if (
                    not is_unsupported
                    and not is_low_conf
                    and (not normalized_target or normalized_target not in SUPPORTED_LANGUAGES)
                ):
                    is_unsupported = True
                    effective_lang = "en"
            else:
                effective_lang = normalized_target

            try:
                new_profile = resolve_profile_speech_route(voice_name, effective_lang)
            except ValueError:
                is_unsupported = True
                effective_lang = "en"
                new_profile = resolve_profile_speech_route(voice_name, "en")

            had_fallback_prompt = bool(agent.last_turn_unsupported or agent.last_turn_low_confidence)
            agent.last_turn_unsupported = is_unsupported
            agent.last_turn_low_confidence = is_low_conf
            if is_unsupported or is_low_conf:
                agent.workflow.consecutive_unrecognized += 1
                if agent.workflow.consecutive_unrecognized >= MAX_UNRECOGNIZED_LANGUAGE_TURNS:
                    schedule(_notify_and_end_on_provider_error(session, agent, stop, "language_limit"))
            else:
                agent.workflow.consecutive_unrecognized = 0

            ui_locked = bool(gate_result.locked and not is_provisional and not is_unsupported and not is_low_conf)
            if is_unsupported:
                status = "unsupported"
            elif is_low_conf:
                status = "low_confidence"
            elif is_provisional:
                status = "detecting"
            elif gate_result.reason in {"explicit_user_request", "explicit_language_switch"} or (
                settled_language is not None and effective_lang != settled_language
            ):
                status = "switched"
            else:
                status = "locked"

            if ui_locked:
                settled_language = effective_lang

            if call_mode != "language_test" and ui_locked and hasattr(stt_plugin, "update_options"):
                new_stt_route = resolve_stt_route(
                    effective_lang,
                    preferred_provider=stt_route.provider,
                    allow_multilingual=False,
                )
                if (
                    new_stt_route.provider_language != stt_route.provider_language
                    or new_stt_route.model != stt_route.model
                ):
                    stt_plugin.update_options(
                        language=new_stt_route.provider_language,
                        model=new_stt_route.model,
                    )
                    stt_route = new_stt_route

            route_changed = (
                effective_lang != speech_route.language
                or is_unsupported
                or is_low_conf
                or had_fallback_prompt
                or call_mode == "language_test"
            )

            if route_changed and not is_provisional:
                new_speech = new_profile.speech_route
                if new_speech != speech_route:
                    new_tts = build_tts_plugin(new_speech)
                    agent.update_options(tts=new_tts)
                    speech_route = new_speech
                    tts_plugin = new_tts
                    voice = new_speech.voice_id
                agent.language = effective_lang
                profile_route = new_profile
                lang_greeting = (
                    (
                        voice_config.greetings.get(effective_lang)
                        or LANGUAGES.get(effective_lang, {}).get("greeting", "")
                    )
                    .replace("{clinic_name}", org.name)
                    .replace("{{clinic_name}}", org.name)
                )
                if call_mode == "language_test":
                    conf_pct = round(float(gate_result.confidence or 0.0) * 100)
                    new_prompt = build_language_test_prompt(
                        effective_lang=effective_lang,
                        candidate_label=language_display_name(candidate_norm),
                        confidence_pct=conf_pct,
                        is_unsupported=is_unsupported,
                        is_low_confidence=is_low_conf,
                    )
                    await agent.update_instructions(new_prompt)
                else:
                    new_prompt = await build_clinic_prompt(
                        db=None,
                        org_id=org.id,
                        clinic_name=org.name,
                        tz_name=require_clinic_timezone(org),
                        caller_name=caller_name,
                        caller_phone=caller_phone,
                        closure_notice=clinic.get("closure_notice"),
                        custom_greeting=lang_greeting or None,
                        emergency_deflection_phone=emergency_phone,
                        language=effective_lang,
                    )
                    new_prompt += "\nContinue the current task with the existing caller and appointment details. Do not greet again."
                    if is_unsupported:
                        detected_label = language_display_name(candidate_norm) if candidate_norm else "your language"
                        supported_list = ", ".join(
                            language_display_name(c) for c in sorted(SUPPORTED_LANGUAGES) if c not in ("en", "hi")
                        )
                        new_prompt += (
                            f"\nThe caller appears to be speaking {detected_label}, which is not yet supported. "
                            f"Politely acknowledge this in English AND Hindi (bilingual, so the caller understands at least one): "
                            f"explain that you currently support English, Hindi, {supported_list}, "
                            f"and ask whether they would like to continue in English or Hindi. "
                            f"Example: 'I noticed you may be speaking {detected_label}. Unfortunately I cannot assist in {detected_label} yet. "
                            f"I can help you in English or Hindi — which would you prefer? "
                            f"(मुझे खेद है, मैं अभी {detected_label} में मदद नहीं कर सकती। क्या आप English या हिंदी में बात करना चाहेंगे?)' "
                            "Do not guess appointment details or claim a booking, cancellation, or reschedule succeeded."
                        )
                    elif is_low_conf:
                        lang_label = language_display_name(effective_lang)
                        new_prompt += (
                            f"\nBriefly explain in {lang_label}: I could not hear or understand that clearly. Could you repeat a full sentence? "
                            "Do not guess appointment details or claim a booking, cancellation, or reschedule succeeded."
                        )
                    await agent.update_instructions(new_prompt)
            elif is_provisional and effective_lang != agent.language:
                agent.language = effective_lang

            effective_reason = "unsupported_language" if is_unsupported else gate_result.reason
            updated_telemetry = build_language_routing_telemetry(
                configured_default_language=configured_language,
                detected_language=candidate_norm or normalized_target or new_lang,
                locked_language=effective_lang,
                confidence=gate_result.confidence,
                detection_provider=gate_result.source,
                detection_model=stt_route.model,
                stt_route=stt_route,
                tts_route=speech_route,
                profile_route=profile_route,
                fallback_reason=effective_reason,
            )

            async def _persist_routing(payload=updated_telemetry):
                try:
                    async with AsyncSessionLocal() as db:
                        await persist_language_routing(
                            db=db,
                            call_session_id=call_session_id,
                            org_id=org.id,
                            routing_payload=payload,
                        )
                except Exception:
                    logger.warning("Language routing persistence bypassed for call %s", call_session_id, exc_info=True)

            routing_task = asyncio.create_task(_persist_routing())
            background_io.add(routing_task)
            routing_task.add_done_callback(background_io.discard)
            log_language_routing(
                call_id=call_session_id,
                profile_id=profile_route.profile_id,
                locked_language=effective_lang,
                stt_route=stt_route,
                tts_route=speech_route,
                confidence=gate_result.confidence,
                fallback_reason=effective_reason,
            )
            conf_pct = round(max(0.0, min(1.0, float(gate_result.confidence or 0.0))) * 100)
            publish_room_event(
                "language_detected",
                status=status,
                language=effective_lang,
                language_name=LANGUAGE_NAMES.get(effective_lang, language_display_name(effective_lang)),
                candidate_language=candidate_norm,
                candidate_language_name=language_display_name(candidate_norm) if candidate_norm else None,
                confidence=conf_pct,
                locked=ui_locked,
                provisional=is_provisional,
                reason=effective_reason,
            )
        except Exception:
            logger.warning("Language switch failed for call %s", call_session_id, exc_info=True)

    def can_evaluate_language_turn() -> bool:
        return getattr(agent.workflow, "intent", None) != "emergency" and not agent.confirmation.proposal

    speech_activity_event = asyncio.Event()

    def mark_speech_activity() -> None:
        speech_activity_event.set()

    async def apply_region_state_action(action: RegionStateAction) -> bool:
        nonlocal stt_route, end_reason
        if action.action == "reprompt_primary":
            session.say(phrase("reprompt_primary", action.target_language), allow_interruptions=True)
            schedule_first_utterance_timeout(8.0)
            return True
        if action.action == "ask_fallback":
            if action.switch_stt_language and hasattr(stt_plugin, "update_options"):
                bridge_route = resolve_initial_stt_route(action.target_language, allow_multilingual=True)
                stt_plugin.update_options(
                    language=bridge_route.provider_language,
                    model=bridge_route.model,
                )
                stt_route = bridge_route
            publish_room_event(
                "language_detected",
                status="detecting",
                language=action.target_language,
                language_name=LANGUAGE_NAMES.get(action.target_language, language_display_name(action.target_language)),
                candidate_language=None,
                candidate_language_name=None,
                confidence=0,
                locked=False,
                provisional=True,
                reason=action.reason,
            )
            fallback_order = region_state_machine.fallback_languages if region_state_machine else ("hi", "en")
            session.say(fallback_choice_prompt(action.target_language, fallback_order), allow_interruptions=True)
            schedule_first_utterance_timeout(10.0)
            return True
        if action.action == "exit":
            if await agent._transfer_to_staff(action.reason or "unintelligible_first_turn"):
                session.say(transfer_phrase("connecting", action.target_language), allow_interruptions=False)
                return True
            agent.outcome_tracker["call_outcome"] = "staff_transfer_unavailable"
            end_reason = action.reason or "unintelligible_first_turn"
            speech = session.say(phrase("exit_ununderstood", action.target_language), allow_interruptions=False)
            with suppress(Exception):
                await asyncio.wait_for(speech.wait_for_playout(), 8.0)
            stop.set()
            return True
        if action.action in {"lock", "switch_and_lock", "explicit_switch"}:
            gate = LanguageGateResult(
                language=action.target_language,
                confidence=1.0,
                source="region_router",
                locked=True,
                reason="explicit_user_request" if action.action == "explicit_switch" else action.reason,
                needs_fallback_detection=False,
            )
            await apply_language_switch(action.target_language, gate)
            return False
        return False

    timeout_task_ref: dict[str, asyncio.Task | None] = {"task": None}

    def schedule_first_utterance_timeout(timeout_seconds: float) -> None:
        if region_state_machine is None or stop.is_set():
            return
        existing = timeout_task_ref.get("task")
        if existing and not existing.done():
            existing.cancel()
        speech_activity_event.clear()

        async def _watch_first_utterance() -> None:
            try:
                await asyncio.wait_for(speech_activity_event.wait(), timeout=timeout_seconds)
            except TimeoutError:
                if stop.is_set() or region_state_machine is None or region_state_machine.is_locked:
                    return
                timeout_action = region_state_machine.on_silence_timeout()
                await apply_region_state_action(timeout_action)
            except asyncio.CancelledError:
                return

        task = asyncio.create_task(_watch_first_utterance())
        timeout_task_ref["task"] = task
        background.append(task)

    transfer_state: dict = {"task": None}

    def staff_identity_in_room() -> str | None:
        for participant in (getattr(ctx.room, "remote_participants", None) or {}).values():
            identity = getattr(participant, "identity", "") or ""
            metadata = getattr(participant, "metadata", "") or ""
            if identity.startswith("staff_") or '"role":"staff"' in metadata or '"role": "staff"' in metadata:
                return identity
        return None

    def hand_call_to_staff(identity: str) -> None:
        agent.workflow.agent_paused = True
        agent.workflow.transfer_pending = False
        agent.outcome_tracker["call_outcome"] = "staff_takeover"
        with suppress(Exception):
            session.interrupt()
        if ctx.room.local_participant:
            for pub in ctx.room.local_participant.track_publications.values():
                if getattr(pub, "track", None):
                    with suppress(Exception):
                        pub.track.set_mute(True)
        schedule(
            clear_transfer_request(str(org.id), str(call_session_id), "CALL_TRANSFER_CLAIMED", staff_identity=identity)
        )

    async def wait_for_reception() -> None:
        nonlocal end_reason
        loop = asyncio.get_running_loop()
        deadline = loop.time() + TRANSFER_WAIT_SECONDS
        next_hold = loop.time() + HOLD_REPEAT_SECONDS
        try:
            while not stop.is_set():
                identity = staff_identity_in_room()
                if identity:
                    hand_call_to_staff(identity)
                    return
                now = loop.time()
                if now >= deadline:
                    break
                if now >= next_hold:
                    with suppress(Exception):
                        session.say(transfer_phrase("hold", agent.language), allow_interruptions=False)
                    next_hold = now + HOLD_REPEAT_SECONDS
                await asyncio.sleep(0.5)
            if stop.is_set():
                await clear_transfer_request(str(org.id), str(call_session_id), "CALL_TRANSFER_CANCELLED")
                return
            agent.workflow.transfer_pending = False
            agent.outcome_tracker["call_outcome"] = "staff_transfer_unavailable"
            await clear_transfer_request(str(org.id), str(call_session_id), "CALL_TRANSFER_EXPIRED")
            end_reason = "staff_transfer_unavailable"
            with suppress(Exception):
                speech = session.say(transfer_phrase("unavailable", agent.language), allow_interruptions=False)
                await asyncio.wait_for(speech.wait_for_playout(), 12.0)
            stop.set()
        finally:
            transfer_state["task"] = None

    async def request_reception(reason: str, announce: bool = False) -> bool:
        if agent.workflow.transfer_pending:
            return True
        summary = build_transfer_summary(agent, reason)
        published = await publish_transfer_request(
            str(org.id),
            str(call_session_id),
            {
                "room_name": getattr(ctx.room, "name", None),
                "caller_phone": caller_phone,
                "caller_name": agent.workflow.booking_patient_name or agent.workflow.caller_name or caller_name,
                "language": agent.language,
                "reason": reason,
                "summary": summary,
            },
        )
        if not published:
            return False
        agent.workflow.transfer_pending = True
        agent.workflow.agent_paused = True
        agent.outcome_tracker["chief_complaint"] = agent.outcome_tracker.get("chief_complaint") or " | ".join(summary)
        if announce:
            with suppress(Exception):
                session.say(transfer_phrase("connecting", agent.language), allow_interruptions=False)
        transfer_state["task"] = asyncio.create_task(wait_for_reception())
        return True

    agent.reception_requester = request_reception
    locked_guard = LockedLanguageGuard()

    async def handle_locked_language_turn(text: str, detected: str | None) -> bool:
        if agent.workflow.agent_paused:
            return False
        action = locked_guard.on_turn(text, detected)
        current = agent.language or configured_language
        if action.action == "noop":
            return False
        if action.action == "confirm_switch":
            session.say(guard_phrase("confirm_switch", action.language), allow_interruptions=True)
            return True
        if action.action == "stay":
            session.say(guard_phrase("stay", current), allow_interruptions=True)
            return True
        if action.action == "switch":
            gate = language_controller.switch_explicit_choice(action.language)
            if region_state_machine is not None:
                region_state_machine.lock_to(gate.language, "confirmed_language_switch")
            await apply_language_switch(gate.language, gate)
            session.say(switch_ack_text(gate.language), allow_interruptions=True)
            return True
        if action.action == "offer_reception":
            session.say(guard_phrase("unsupported_offer", current), allow_interruptions=True)
            return True
        if await agent._transfer_to_staff("unsupported_language"):
            session.say(transfer_phrase("connecting", current), allow_interruptions=False)
            return True
        await _notify_and_end_on_provider_error(session, agent, stop, "language_limit")
        return True

    language_coordinator = TurnLanguageCoordinator(
        call_mode=call_mode,
        default_language=configured_language,
        language_controller=language_controller,
        audio_collector=audio_collector,
        acoustic_detector=acoustic_detector,
        stt_provider=stt_route.provider,
        apply_switch=apply_language_switch,
        publish_event=publish_room_event,
        can_evaluate_turn=can_evaluate_language_turn,
        region_state_machine=region_state_machine,
        handle_region_action=apply_region_state_action,
        on_speech_activity=mark_speech_activity,
        handle_locked_turn=handle_locked_language_turn,
    )
    agent.audio_frame_tap = language_coordinator.on_audio_frame
    agent.stt_event_tap = language_coordinator.on_stt_event
    agent.turn_language_handler = language_coordinator.handle_user_turn

    if settings.VOICE_LANGUAGE_DISAMBIG_ENABLED and call_mode != "language_test":

        async def _disambig_apply_switch(target_lang: str) -> None:
            gate = LanguageGateResult(
                language=target_lang,
                confidence=1.0,
                source="disambiguation",
                locked=True,
                reason="explicit_user_request",
                needs_fallback_detection=False,
            )
            await apply_language_switch(target_lang, gate)

        async def _play_global(kind: str, key: str, fallback_text: str) -> None:
            frames = await load_global_prompt_frames(kind, key)
            if frames is None and key.endswith(".mp3"):
                frames = await load_global_prompt_frames(kind, key[:-4] + ".wav")
            try:
                speech = (
                    session.say(
                        fallback_text,
                        audio=_global_prompt_frames(frames),
                        allow_interruptions=True,
                    )
                    if frames
                    else session.say(fallback_text, allow_interruptions=True)
                )
                await speech.wait_for_playout()
            except Exception:
                logger.warning(
                    "Global prompt playback failed kind=%s key=%s",
                    kind,
                    key,
                    exc_info=True,
                )

        async def _disambig_play_prompt(text: str, kind: str, key: str) -> None:
            await _play_global(kind, key, text)

        async def _disambig_play_ack(target_lang: str, profile: str) -> None:
            key = f"{profile}/{target_lang}.mp3"
            await _play_global("switch-ack", key, switch_ack_text(target_lang))

        async def _disambig_give_up() -> None:
            nonlocal end_reason
            if await agent._transfer_to_staff("disambig_give_up"):
                session.say(transfer_phrase("connecting", agent.language), allow_interruptions=False)
                return
            agent.outcome_tracker["call_outcome"] = "staff_transfer_unavailable"
            end_reason = "disambig_give_up"
            try:
                await session.say(
                    phrase("exit_ununderstood", agent.language),
                    allow_interruptions=False,
                ).wait_for_playout()
            except Exception:
                logger.warning("Disambig give-up farewell failed", exc_info=True)
            stop.set()

        disambig_coordinator = LanguageDisambigCoordinator(
            primary_language=configured_language,
            low_confidence_threshold=settings.VOICE_STT_CONFIDENCE_LOW,
            voice_profile=profile_route.profile_id,
            apply_switch=_disambig_apply_switch,
            play_prompt=_disambig_play_prompt,
            play_ack=_disambig_play_ack,
            on_give_up=_disambig_give_up,
        )
        agent.disambig_coordinator = disambig_coordinator
        logger.info(
            "Disambig coordinator installed call=%s primary=%s profile=%s threshold=%.2f",
            call_session_id,
            configured_language,
            profile_route.profile_id,
            settings.VOICE_STT_CONFIDENCE_LOW,
        )

    @session.on("user_input_transcribed")
    def on_user_transcribed(event):
        language_coordinator.on_user_transcribed(event)

    @session.on("conversation_item_added")
    def on_item(event):
        nonlocal last_activity
        item = event.item
        role = getattr(item, "role", "")
        if role not in {"user", "assistant"}:
            return
        item_metrics = getattr(item, "metrics", {})
        telemetry.record_message_metrics(getattr(item, "id", ""), role, item_metrics)
        if role == "assistant" and getattr(item, "text_content", None):
            circuit_breaker.record_success(route_key(agent.provider, agent.model))
        value = getattr(item, "text_content", None)
        if callable(value):
            value = value()
        if not isinstance(value, str):
            value = getattr(item, "raw_text_content", "")
        if not isinstance(value, str) or not value.strip():
            return
        event_id = str(getattr(item, "id", ""))
        if not event_id or event_id in seen_items:
            return
        seen_items.add(event_id)
        last_activity = asyncio.get_running_loop().time()
        turns.append(
            {
                "role": "user" if role == "user" else "agent",
                "text": value,
                "event_id": event_id,
                "interrupted": bool(getattr(item, "interrupted", False)),
                "offset_seconds": max(0, last_activity - getattr(recorder, "started_at", last_activity)),
            }
        )
        publish_room_event("transcript", role="guest" if role == "user" else "agent", text=value, event_id=event_id)
        if role == "user":
            agent.observe_caller_turn(event_id, value)
            agent.workflow.last_completed_event_id = event_id
        schedule(record_call_turn(call_session_id, "user" if role == "user" else "agent", value))
        if role == "assistant" and agent.confirmation.proposal:
            interrupted = bool(getattr(item, "interrupted", False))
            agent.confirmation.readback(event_id, value, interrupted)
        if role == "assistant":
            interrupted = bool(getattr(item, "interrupted", False))
            agent.workflow.awaiting_anything_else = not interrupted and asks_anything_else(value)
            if agent.workflow.hangup_requested:
                if interrupted and hasattr(agent, "_cancel_hangup"):
                    agent._cancel_hangup()
                else:
                    schedule(hang_up_after_goodbye())
        if agent.workflow.service_unavailable:

            async def end_after_notice():
                nonlocal end_reason
                end_reason = getattr(agent.workflow, "failure_reason", None) or "provider_limit"
                await asyncio.sleep(3)
                stop.set()

            schedule(end_after_notice())

    async def hang_up_after_goodbye():
        nonlocal end_reason
        end_reason = "completed"
        with suppress(Exception):
            session.shutdown(drain=True)
        stop.set()

    @session.on("session_usage_updated")
    def on_session_usage_updated(event):
        telemetry.record_session_usage(event.usage)

    @session.on("error")
    def on_error(event):
        nonlocal end_reason
        diag = classify_provider_error(event.error)
        if diag.category == ErrorCategory.CANCELED:
            logger.debug(
                "Voice provider operation cancelled call=%s wrapper=%s underlying=%s",
                call_session_id,
                diag.wrapper_type,
                diag.underlying_type,
            )
            return
        telemetry.record_error(diag)
        if isinstance(getattr(event, "source", None), llm.LLM):
            circuit_breaker.record_failure(
                route_key(agent.provider, agent.model), status_code=diag.status_code, retry_after=diag.retry_after
            )
        logger.error(
            "Voice provider failed call=%s category=%s wrapper=%s underlying=%s status=%s request_id=%s msg=%s",
            call_session_id,
            diag.category.value,
            diag.wrapper_type,
            diag.underlying_type,
            diag.status_code,
            diag.request_id,
            diag.sanitized_message,
        )
        if diag.recoverable or diag.category in (ErrorCategory.TRANSIENT_NETWORK, ErrorCategory.RATE_LIMITED):
            return
        wrapper_lower = f"{diag.wrapper_type.lower()} {diag.underlying_type.lower()}"
        if "stt" in wrapper_lower:
            end_reason = "stt_failure"
        elif "tts" in wrapper_lower:
            end_reason = "tts_failure"
        elif diag.category.value == "rate_limited":
            end_reason = "provider_limit"
        else:
            end_reason = "provider_unavailable"
        schedule(_notify_and_end_on_provider_error(session, agent, stop, end_reason))

    @session.on("close")
    def on_close(event):
        nonlocal end_reason
        if agent.workflow.call_completed:
            end_reason = "completed"
        stop.set()

    @session.on("agent_false_interruption")
    def on_false_interruption(event):
        telemetry.record_quality_event("false_interruption", {"resumed": bool(getattr(event, "resumed", True))})

    @session.on("function_tools_executed")
    def on_tools(event):
        names = [getattr(call, "name", "") for call in getattr(event, "function_calls", [])]
        for out in getattr(event, "function_call_outputs", []) or []:
            is_err = bool(getattr(out, "is_error", False))
            raw_out = str(getattr(out, "output", "") or "")
            if is_err or '"error"' in raw_out or "'error'" in raw_out:
                telemetry.record_quality_event("tool_error", {"output": raw_out[:120]})
                break
        for name in names:
            if name in {
                "confirm_appointment_booking",
                "cancel_appointment",
                "reschedule_appointment",
                "check_availability",
            }:
                publish_room_event("tool", action=name, status="completed")
        if "deflect_emergency" in names:
            session.shutdown(drain=True)

    @session.on("agent_state_changed")
    def on_agent_state(event):
        nonlocal last_activity
        last_activity = asyncio.get_running_loop().time()

    @session.on("user_state_changed")
    def on_user_state(event):
        nonlocal last_activity
        last_activity = asyncio.get_running_loop().time()

    def disconnected(*args):
        stop.set()

    ctx.room.on("disconnected", disconnected)

    def on_room_data(data_packet):
        try:
            raw = getattr(data_packet, "data", b"")
            if isinstance(raw, str):
                raw = raw.encode("utf-8")
            payload = json.loads(raw.decode("utf-8"))
            msg_type = payload.get("type")
            if msg_type == "takeover_claim":
                agent.workflow.agent_paused = True
                session.interrupt()
                if ctx.room.local_participant:
                    for pub in ctx.room.local_participant.track_publications.values():
                        if getattr(pub, "track", None):
                            with suppress(Exception):
                                pub.track.set_mute(True)
                agent.outcome_tracker["call_outcome"] = "staff_takeover"
                ack = json.dumps({"type": "takeover_ack", "status": "claimed", "call_id": str(call_session_id)}).encode(
                    "utf-8"
                )
                schedule(ctx.room.local_participant.publish_data(ack, reliable=True))
            elif msg_type == "takeover_release":
                agent.workflow.agent_paused = False
                if ctx.room.local_participant:
                    for pub in ctx.room.local_participant.track_publications.values():
                        if getattr(pub, "track", None):
                            with suppress(Exception):
                                pub.track.set_mute(False)
                ack = json.dumps(
                    {"type": "takeover_ack", "status": "released", "call_id": str(call_session_id)}
                ).encode("utf-8")
                schedule(ctx.room.local_participant.publish_data(ack, reliable=True))
        except Exception:
            logger.warning("Failed processing room data packet", exc_info=True)

    ctx.room.on("data_received", on_room_data)

    last_resume_snapshot: dict | None = None

    async def save_resume_snapshot():
        nonlocal last_resume_snapshot
        if not isinstance(agent, ClinicVoiceAgent):
            return
        from app.services.voice.workflow.recovery import build_snapshot, save_resume_state

        snapshot = build_snapshot(agent)
        if snapshot is None:
            return
        comparable = {k: v for k, v in snapshot.items() if k != "saved_at"}
        if comparable == last_resume_snapshot:
            return
        if await save_resume_state(org.id, caller_phone, snapshot):
            last_resume_snapshot = comparable

    async def checkpoint():
        while True:
            await asyncio.sleep(3)
            with suppress(Exception):
                await save_resume_snapshot()

    async def _warm_db_pool():
        from sqlalchemy import text

        try:
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT 1"))
        except Exception:
            logger.debug("DB warm-up skipped call=%s", call_session_id, exc_info=True)

    async def guard(deadline):
        nonlocal end_reason, last_activity
        while not stop.is_set():
            now = datetime.now(UTC)
            if now >= deadline:
                end_reason = "time_limit"
                await _speak_and_stop_on_guard_timeout(session, stop, end_reason, agent.language)
                return
            is_idle = (
                getattr(session, "agent_state", "listening") == "listening"
                and getattr(session, "user_state", "listening") == "listening"
            )
            current_time = asyncio.get_running_loop().time()
            if not is_idle or agent.workflow.agent_paused or agent.workflow.transfer_pending:
                last_activity = current_time
            elif current_time - last_activity >= SILENCE_IDLE_TIMEOUT_SECONDS:
                if agent.workflow.call_completed:
                    end_reason = "completed"
                    stop.set()
                    return
                end_reason = "idle_timeout"
                await _speak_and_stop_on_guard_timeout(session, stop, end_reason, agent.language)
                return
            elif current_time - last_activity >= max(5.0, SILENCE_IDLE_TIMEOUT_SECONDS * 0.6):
                telemetry.record_quality_event("long_silence", {"idle_seconds": round(current_time - last_activity, 1)})
            await asyncio.sleep(min(1, max(0.1, (deadline - now).total_seconds())))

    background = []
    try:
        deadline = await activate_call(call_session_id)
        activated = True
        background = [asyncio.create_task(guard(deadline)), asyncio.create_task(checkpoint())]
        if record_audio:
            recorder.start()
        started = await until_stopped(
            session.start(
                agent=agent,
                room=ctx.room,
                record=False,
                room_options=room_io.RoomOptions(
                    participant_identity=participant_identity,
                    text_input=False,
                    close_on_disconnect=True,
                    audio_input=room_io.AudioInputOptions(auto_gain_control=not browser_audio_processed),
                    text_output=room_io.TextOutputOptions(sync_transcription=True),
                ),
            ),
            stop,
            timeout=max(0.1, min(15, (deadline - datetime.now(UTC)).total_seconds())),
        )
        if not started:
            return
        publish_room_event(
            "call_state",
            state="connected",
            call_mode=call_mode,
            auto_detect=initial_multilingual,
            language=locked_language,
            language_name=LANGUAGE_NAMES.get(locked_language, language_display_name(locked_language)),
        )
        if call_mode != "language_test":
            background.append(asyncio.create_task(_warm_db_pool()))
            logger.info(
                "Greeting playback requested call=%s provider=%s language=%s",
                call_session_id,
                speech_route.provider,
                speech_route.language,
            )
            interruption_opts = getattr(getattr(session, "options", None), "interruption", None)
            saved_min_words = None
            if isinstance(interruption_opts, dict) and "min_words" in interruption_opts:
                saved_min_words = interruption_opts["min_words"]
                interruption_opts["min_words"] = 0
            try:
                speech = (
                    session.say(greeting, audio=greeting_frames(saved_greeting), allow_interruptions=True)
                    if saved_greeting
                    else session.say(greeting, allow_interruptions=True)
                )
                logger.info(
                    "Greeting audio source call=%s source=%s",
                    call_session_id,
                    "saved" if saved_greeting else "live_tts",
                )
                greeted = await until_stopped(
                    speech.wait_for_playout(),
                    stop,
                    timeout=max(0.1, min(40, (deadline - datetime.now(UTC)).total_seconds())),
                )
            except TimeoutError:
                end_reason = "tts_failure"
                logger.error(
                    "Greeting playback timed out call=%s provider=%s language=%s",
                    call_session_id,
                    speech_route.provider,
                    speech_route.language,
                )
                return
            finally:
                if saved_min_words is not None:
                    interruption_opts["min_words"] = saved_min_words
            if not greeted:
                return
            if getattr(speech, "interrupted", False):
                logger.info("Greeting interrupted by caller call=%s", call_session_id)
            logger.info("Greeting playback completed call=%s", call_session_id)
            schedule_first_utterance_timeout(6.0)
        await stop.wait()
    except Exception:
        end_reason = "service_unavailable"
        logger.exception("Clinic voice session failed")
    finally:
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        pending_transfer = transfer_state.get("task")
        if pending_transfer is not None:
            pending_transfer.cancel()
            await asyncio.gather(pending_transfer, return_exceptions=True)
        if agent.workflow.transfer_pending:
            agent.workflow.transfer_pending = False
            with suppress(Exception):
                await asyncio.wait_for(
                    clear_transfer_request(str(org.id), str(call_session_id), "CALL_TRANSFER_CANCELLED"), 2.0
                )
        recorder_finalize_task = None
        if activated and record_audio:
            recorder_finalize_task = asyncio.create_task(recorder.finalize())
        cleanup_coros = []
        if durable_tasks:
            cleanup_coros.append(asyncio.gather(*list(durable_tasks), return_exceptions=True))
        cleanup_coros.append(session.aclose())
        cleanup_coros.extend(plugin.aclose() for plugin in (stt_plugin, tts_plugin, llm_plugin))
        with suppress(Exception):
            await asyncio.wait_for(asyncio.gather(*cleanup_coros, return_exceptions=True), 2.0)
        try:
            summary = agent.outcome_tracker.get("chief_complaint") or agent.outcome_tracker.get("call_outcome")
            telemetry_payload = None
            try:
                telemetry_payload = telemetry.payload()
            except Exception:
                logger.debug("Failed to snapshot telemetry at call end", exc_info=True)
            from app.services.voice.lifecycle import call_outcome_for

            await terminate_call(
                call_session_id,
                org.id,
                end_reason,
                summary=summary,
                telemetry=telemetry_payload,
                outcome=call_outcome_for(
                    agent.outcome_tracker.get("call_outcome"),
                    any(turn.get("role") == "user" for turn in turns),
                ),
                language=getattr(agent, "language", None),
            )
        except Exception:
            logger.exception("Media termination pending; independent reconciler will retry")
        if isinstance(agent, ClinicVoiceAgent):
            from app.services.voice.workflow.recovery import persist_call_end

            with suppress(Exception):
                await asyncio.wait_for(persist_call_end(agent, org.id, caller_phone, end_reason), 2.0)
        if recorder_finalize_task:
            with suppress(Exception):
                await asyncio.wait_for(recorder_finalize_task, 7.0)
        with suppress(Exception):
            await asyncio.wait_for(_cleanup_livekit(ctx.room.name), 5.0)
        from app.services.infra.websocket_manager import ws_manager

        await ws_manager.broadcast_to_org(
            str(org.id),
            {"event": "CALL_ENDED", "call_id": str(call_session_id), "room_name": ctx.room.name, "reason": end_reason},
        )
