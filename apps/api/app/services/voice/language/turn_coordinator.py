from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from livekit.agents import stt
from livekit.agents.llm import StopResponse

from app.services.voice.language.acoustic_detector import (
    MIN_ACOUSTIC_PROBE_SECONDS,
    PRE_ROLL_SECONDS,
    AcousticLanguageProbeResult,
    GroqWhisperLanguageDetector,
    TurnAudioCollector,
    should_replace_transcript_with_acoustic,
    should_run_acoustic_probe,
)
from app.services.voice.language.controller import (
    LanguageController,
    LanguageGateResult,
    explicit_language_request,
    foreign_script_language,
    has_indic_script,
    language_display_name,
    normalize_language_code,
)
from app.services.voice.language.disambiguation import language_change_request
from app.services.voice.language.region_fsm import (
    RegionLanguageStateMachine,
    RegionStateAction,
)

DEFAULT_DETECTING_FALLBACK_CONFIDENCE = 0.0
LOCKED_PROBE_MAX_STT_CONFIDENCE = 0.55
LOCKED_PROBE_MIN_ACOUSTIC_CONFIDENCE = 0.8


@dataclass(frozen=True)
class SpeechFinalObservation:
    language: str | None
    confidence: float | None
    text: str


def _extract_message_text(message: Any) -> str:
    value = getattr(message, "text_content", None)
    if callable(value):
        value = value()
    if isinstance(value, str):
        return value.strip()
    raw = getattr(message, "raw_text_content", "")
    return raw.strip() if isinstance(raw, str) else ""


def _aggregate_speech_observations(
    observations: list[SpeechFinalObservation],
    fallback_confidence: float | None = None,
) -> tuple[str | None, float | None]:
    if not observations:
        if fallback_confidence is not None and fallback_confidence > 0.0:
            return None, float(fallback_confidence)
        return None, None

    lang_weights: dict[str, float] = {}
    lang_confs: dict[str, list[tuple[float, float]]] = {}
    all_confs: list[tuple[float, float]] = []

    for obs in observations:
        text_weight = float(max(len(obs.text), 1))
        conf = obs.confidence
        if conf is not None:
            all_confs.append((float(conf), text_weight))
        norm = normalize_language_code(obs.language) if obs.language else None
        if norm:
            conf_weight = max(float(conf), 0.1) if conf is not None else 0.5
            lang_weights[norm] = lang_weights.get(norm, 0.0) + (text_weight * conf_weight)
            if conf is not None:
                lang_confs.setdefault(norm, []).append((float(conf), text_weight))

    best_lang = max(lang_weights.items(), key=lambda pair: pair[1])[0] if lang_weights else None
    chosen_confs = lang_confs.get(best_lang, []) if best_lang else all_confs
    if not chosen_confs:
        chosen_confs = all_confs
    if chosen_confs:
        total_w = sum(w for _, w in chosen_confs)
        weighted_conf = sum(c * w for c, w in chosen_confs) / total_w if total_w > 0 else None
        return best_lang, weighted_conf
    if fallback_confidence is not None and fallback_confidence > 0.0:
        return best_lang, float(fallback_confidence)
    return best_lang, None


class TurnLanguageCoordinator:
    def __init__(
        self,
        *,
        call_mode: str,
        default_language: str,
        language_controller: LanguageController,
        audio_collector: TurnAudioCollector,
        acoustic_detector: GroqWhisperLanguageDetector,
        stt_provider: str,
        apply_switch: Callable[[str, LanguageGateResult], Awaitable[None]],
        publish_event: Callable[..., None],
        can_evaluate_turn: Callable[[], bool],
        region_state_machine: RegionLanguageStateMachine | None = None,
        handle_region_action: Callable[[RegionStateAction], Awaitable[bool]] | None = None,
        on_speech_activity: Callable[[], None] | None = None,
        handle_locked_turn: Callable[[str, str | None], Awaitable[bool]] | None = None,
    ) -> None:
        self._call_mode = call_mode
        self._default_language = default_language
        self._language_controller = language_controller
        self._audio_collector = audio_collector
        self._acoustic_detector = acoustic_detector
        self._stt_provider = stt_provider
        self._apply_switch = apply_switch
        self._publish_event = publish_event
        self._can_evaluate_turn = can_evaluate_turn
        self._region_state_machine = region_state_machine
        self._handle_region_action = handle_region_action
        self._on_speech_activity = on_speech_activity
        self._handle_locked_turn = handle_locked_turn
        self._speech_finals: list[SpeechFinalObservation] = []
        self._switch_lock = asyncio.Lock()
        self._detecting_emitted = False
        self._speech_started_in_turn = False

    @property
    def _uses_region_state_machine(self) -> bool:
        return self._region_state_machine is not None and self._call_mode != "language_test"

    def _is_locked(self) -> bool:
        return self._call_mode != "language_test" and (
            self._language_controller.is_substantively_locked
            or (self._uses_region_state_machine and self._region_state_machine.is_locked)
        )

    def _locked_language(self) -> str | None:
        if self._uses_region_state_machine and self._region_state_machine.is_locked:
            return self._region_state_machine.final_language
        return self._language_controller.locked_language

    def on_audio_frame(self, frame: Any) -> None:
        if self._handle_locked_turn is not None and self._acoustic_detector.enabled and self._is_locked():
            self._audio_collector.add_frame(frame)
            return
        if self._uses_region_state_machine:
            return
        if self._call_mode == "language_test" or not self._language_controller.is_substantively_locked:
            self._audio_collector.add_frame(frame)

    async def _locked_turn_language(
        self,
        turn_text: str,
        locked: str | None,
        finals_snapshot: list,
        new_message: Any,
        audio: tuple,
    ) -> str | None:
        detected = foreign_script_language(turn_text, locked)
        if detected or not turn_text or not self._acoustic_detector.enabled:
            return detected
        pcm_bytes, sample_rate, duration_sec, rms = audio
        if duration_sec < MIN_ACOUSTIC_PROBE_SECONDS:
            return None
        fallback_conf = getattr(new_message, "transcript_confidence", None)
        _, stt_confidence = _aggregate_speech_observations(
            finals_snapshot,
            fallback_confidence=float(fallback_conf) if fallback_conf is not None else None,
        )
        if stt_confidence is None or stt_confidence >= LOCKED_PROBE_MAX_STT_CONFIDENCE:
            return None
        result = await self._acoustic_detector.detect_language(
            pcm_bytes=pcm_bytes,
            sample_rate=sample_rate,
            duration_seconds=duration_sec,
            rms=rms,
        )
        if result is None or result.error or result.confidence < LOCKED_PROBE_MIN_ACOUSTIC_CONFIDENCE:
            return None
        candidate = normalize_language_code(result.detected_language) or (result.raw_language or None)
        if not candidate or candidate == locked:
            return None
        return candidate

    def on_stt_event(self, event: Any) -> None:
        ev_type = getattr(event, "type", None)
        if ev_type == stt.SpeechEventType.START_OF_SPEECH:
            if self._on_speech_activity:
                self._on_speech_activity()
            if not self._uses_region_state_machine and not self._speech_started_in_turn:
                self._speech_started_in_turn = True
                self._audio_collector.trim_to_recent(PRE_ROLL_SECONDS)
            return
        alts = getattr(event, "alternatives", None) or []
        if ev_type == stt.SpeechEventType.FINAL_TRANSCRIPT and alts:
            alt0 = alts[0]
            raw_lang = getattr(alt0, "language", None)
            raw_conf = getattr(alt0, "confidence", None)
            text = (getattr(alt0, "text", None) or "").strip()
            conf = float(raw_conf) if raw_conf is not None else None
            if text and self._on_speech_activity:
                self._on_speech_activity()
            if text or raw_lang:
                self._speech_finals.append(
                    SpeechFinalObservation(
                        language=str(raw_lang) if raw_lang else None,
                        confidence=conf,
                        text=text,
                    )
                )
        elif ev_type == stt.SpeechEventType.INTERIM_TRANSCRIPT and alts:
            alt0 = alts[0]
            interim_text = (getattr(alt0, "text", None) or "").strip()
            if interim_text and self._on_speech_activity:
                self._on_speech_activity()
            if self._uses_region_state_machine:
                return
            if not self._detecting_emitted and (
                self._call_mode == "language_test" or not self._language_controller.is_substantively_locked
            ):
                cand = normalize_language_code(str(alt0.language)) if getattr(alt0, "language", None) else None
                raw_conf = getattr(alt0, "confidence", DEFAULT_DETECTING_FALLBACK_CONFIDENCE)
                conf_pct = round(max(0.0, min(1.0, float(raw_conf or 0.0))) * 100)
                self._detecting_emitted = True
                self._publish_event(
                    "language_detected",
                    status="detecting",
                    language=self._default_language,
                    language_name=language_display_name(self._default_language),
                    candidate_language=cand,
                    candidate_language_name=language_display_name(cand),
                    confidence=conf_pct,
                    locked=False,
                    provisional=True,
                    reason="awaiting_more_speech",
                )

    def _find_matching_final_observation(
        self,
        text: str,
        event_language: Any,
    ) -> tuple[str | None, float | None]:
        cleaned = text.strip()
        for obs in reversed(self._speech_finals):
            if obs.text and obs.text == cleaned:
                return obs.language, obs.confidence
        if self._speech_finals:
            latest = self._speech_finals[-1]
            return latest.language or (str(event_language) if event_language else None), latest.confidence
        return (str(event_language) if event_language else None), None

    def on_user_transcribed(self, event: Any) -> None:
        text = getattr(event, "transcript", "")
        if not text or not text.strip():
            return
        cleaned = text.strip()
        if self._on_speech_activity:
            self._on_speech_activity()
        self._publish_event(
            "transcript",
            role="guest",
            text=cleaned,
            event_id=str(getattr(event, "item_id", None) or "interim_user"),
        )
        if not getattr(event, "is_final", False):
            return
        if self._uses_region_state_machine:
            return
        if not self._can_evaluate_turn():
            return

        is_lang_test = self._call_mode == "language_test"
        if not is_lang_test and self._language_controller.is_substantively_locked:
            return

        cand_lang, raw_conf = self._find_matching_final_observation(cleaned, getattr(event, "language", None))
        if not any(obs.text == cleaned for obs in self._speech_finals):
            self._speech_finals.append(
                SpeechFinalObservation(
                    language=cand_lang,
                    confidence=raw_conf,
                    text=cleaned,
                )
            )
        norm_cand = normalize_language_code(cand_lang) if cand_lang else None
        conf_pct = round(max(0.0, min(1.0, float(raw_conf if raw_conf is not None else 0.0))) * 100)
        if not self._detecting_emitted or norm_cand is not None:
            self._detecting_emitted = True
            self._publish_event(
                "language_detected",
                status="detecting",
                language=self._default_language,
                language_name=language_display_name(self._default_language),
                candidate_language=norm_cand,
                candidate_language_name=language_display_name(norm_cand),
                confidence=conf_pct,
                locked=False,
                provisional=True,
                reason="awaiting_more_speech",
            )

    async def handle_user_turn(self, turn_ctx: Any, new_message: Any) -> None:
        self._detecting_emitted = False
        self._speech_started_in_turn = False
        turn_text = _extract_message_text(new_message)
        pcm_bytes, sample_rate, duration_sec, rms = self._audio_collector.snapshot()
        self._audio_collector.clear()
        finals_snapshot = list(self._speech_finals)
        self._speech_finals.clear()

        if self._is_locked():
            current = self._locked_language()
            requested = language_change_request(turn_text, current) if turn_text else None
            if not requested:
                if self._handle_locked_turn is None or not turn_text:
                    return
                if not self._can_evaluate_turn():
                    return
                detected = await self._locked_turn_language(
                    turn_text, current, finals_snapshot, new_message, (pcm_bytes, sample_rate, duration_sec, rms)
                )
                async with self._switch_lock:
                    should_stop = await self._handle_locked_turn(turn_text, detected)
                if should_stop:
                    raise StopResponse()
                return
            if not self._uses_region_state_machine:
                gate_result = self._language_controller.switch_explicit_choice(requested)
                async with self._switch_lock:
                    await self._apply_switch(gate_result.language, gate_result)
                return

        if self._uses_region_state_machine:
            if turn_text and self._on_speech_activity:
                self._on_speech_activity()
            if not self._can_evaluate_turn():
                return
            fallback_conf = getattr(new_message, "transcript_confidence", None)
            _, stt_confidence = _aggregate_speech_observations(
                finals_snapshot,
                fallback_confidence=float(fallback_conf) if fallback_conf is not None else None,
            )
            action = self._region_state_machine.on_transcript(turn_text, stt_confidence)
            if action.action == "noop":
                return
            should_stop = False
            if self._handle_region_action is not None:
                async with self._switch_lock:
                    should_stop = await self._handle_region_action(action)
            if should_stop:
                raise StopResponse()
            return

        if not turn_text and duration_sec < MIN_ACOUSTIC_PROBE_SECONDS:
            return
        if not self._can_evaluate_turn():
            return

        is_lang_test = self._call_mode == "language_test"
        explicit_req = None if is_lang_test else (explicit_language_request(turn_text) if turn_text else None)
        needs_eval = (
            is_lang_test
            or not self._language_controller.is_substantively_locked
            or bool(explicit_req)
            or (self._language_controller.locked_language == "en" and bool(turn_text and has_indic_script(turn_text)))
        )
        if not needs_eval:
            return

        fallback_conf = getattr(new_message, "transcript_confidence", None)
        stt_candidate, stt_confidence = _aggregate_speech_observations(
            finals_snapshot,
            fallback_confidence=float(fallback_conf) if fallback_conf is not None else None,
        )

        acoustic_result: AcousticLanguageProbeResult | None = None
        if not explicit_req and should_run_acoustic_probe(
            detector_enabled=self._acoustic_detector.enabled,
            call_mode=self._call_mode,
            is_substantively_locked=self._language_controller.is_substantively_locked,
            stt_candidate_language=stt_candidate,
            stt_confidence=stt_confidence,
            word_count=len(turn_text.split()),
            duration_seconds=duration_sec,
            rms=rms,
            is_hard_locked=self._language_controller.is_hard_locked,
        ):
            acoustic_result = await self._acoustic_detector.detect_language(
                pcm_bytes=pcm_bytes,
                sample_rate=sample_rate,
                duration_seconds=duration_sec,
                rms=rms,
            )

        if explicit_req:
            gate_result = self._language_controller.switch_explicit_choice(explicit_req)
        else:
            gate_result = self._language_controller.process_transcript(
                candidate_language=stt_candidate,
                confidence=stt_confidence,
                is_final=True,
                text=turn_text or None,
                provider=self._stt_provider,
                is_end_of_turn=True,
                force=is_lang_test,
                acoustic_language=acoustic_result.detected_language if acoustic_result else None,
                acoustic_confidence=acoustic_result.confidence if acoustic_result else None,
                acoustic_text=acoustic_result.transcript if acoustic_result else None,
                allow_explicit_switch=not is_lang_test,
            )

        if should_replace_transcript_with_acoustic(
            deepgram_text=turn_text,
            deepgram_language=stt_candidate,
            acoustic_result=acoustic_result,
        ):
            original_text = turn_text
            corrected_text = acoustic_result.transcript
            if hasattr(new_message, "content"):
                new_message.content = [corrected_text]
            turn_text = corrected_text
            self._publish_event(
                "transcript",
                role="guest",
                text=corrected_text,
                event_id=str(getattr(new_message, "id", None) or "corrected_turn"),
                corrected=True,
                previous_text=original_text,
                language=gate_result.language,
            )

        async with self._switch_lock:
            await self._apply_switch(gate_result.language, gate_result)
