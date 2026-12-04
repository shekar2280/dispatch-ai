from __future__ import annotations

import asyncio
import io
import logging
import math
import wave
from array import array
from collections import deque
from dataclasses import dataclass
from typing import Any

import httpx
import openai

from app.core.config import settings
from app.services.voice.language.controller import (
    SUPPORTED_LANGUAGES,
    has_indic_script,
    infer_script_language,
    normalize_language_code,
)

logger = logging.getLogger("dispatch.voice.acoustic_lid")

GROQ_OPENAI_BASE_URL = "https://api.groq.com/openai/v1"
WHISPER_LID_MODEL = "whisper-large-v3"
TARGET_SAMPLE_RATE = 16000
MAX_COLLECTED_AUDIO_SECONDS = 12.0
PRE_ROLL_SECONDS = 0.6
ACTIVE_WINDOW_SECONDS = 0.02
SILENCE_TRIM_PAD_SECONDS = 0.25
MIN_ACOUSTIC_PROBE_SECONDS = 0.65
MIN_VOICE_RMS = 120.0
MAX_NO_SPEECH_PROB = 0.55
HALLUCINATION_NO_SPEECH_THRESHOLD = 0.40
MIN_HALLUCINATION_DURATION_SECONDS = 1.0
DEFAULT_PROBE_TIMEOUT_SECONDS = 2.0
MIN_ACOUSTIC_CONFIDENCE = 0.60
MIN_TRANSCRIPT_REPLACE_CONFIDENCE = 0.65
MIN_LOGPROB_CLAMP = -3.0
DEFAULT_MISSING_SEGMENTS_LOGPROB = -0.18
BYTES_PER_SAMPLE = 2

NON_MULTI_REGIONAL_LANGUAGES = frozenset({"mr", "bn", "ta", "te", "kn", "gu"})
UNIQUE_SCRIPT_LANGUAGES = frozenset({"pa", "gu", "od", "ta", "te", "kn", "ml"})

WHISPER_HALLUCINATION_PHRASES = frozenset(
    {
        "thank you",
        "thank you.",
        "thanks for watching",
        "thanks for watching.",
        "bye",
        "bye.",
        "you",
        "subtitles by",
    }
)


@dataclass(frozen=True)
class AcousticLanguageProbeResult:
    detected_language: str | None
    raw_language: str | None
    transcript: str
    confidence: float
    no_speech_prob: float
    duration_seconds: float
    provider: str = "groq_whisper"
    error: str | None = None


def _samples_rms(samples: array) -> float:
    if not samples:
        return 0.0
    mean_square = sum(sample * sample for sample in samples) / float(len(samples))
    return math.sqrt(mean_square)


class TurnAudioCollector:
    def __init__(self, max_seconds: float = MAX_COLLECTED_AUDIO_SECONDS) -> None:
        self._max_seconds = max_seconds
        self._chunks: deque[bytes] = deque()
        self._sample_rate = TARGET_SAMPLE_RATE
        self._total_samples = 0

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def duration_seconds(self) -> float:
        if self._sample_rate <= 0:
            return 0.0
        return self._total_samples / float(self._sample_rate)

    def clear(self) -> None:
        self._chunks.clear()
        self._sample_rate = TARGET_SAMPLE_RATE
        self._total_samples = 0

    def _trim_front_to_samples(self, target_samples: int) -> None:
        target = max(0, target_samples)
        while self._total_samples > target and self._chunks:
            excess = self._total_samples - target
            front = self._chunks[0]
            front_samples = len(front) // BYTES_PER_SAMPLE
            if front_samples <= excess:
                self._chunks.popleft()
                self._total_samples -= front_samples
            else:
                cut_bytes = excess * BYTES_PER_SAMPLE
                self._chunks[0] = front[cut_bytes:]
                self._total_samples -= excess

    def trim_to_recent(self, seconds: float) -> None:
        if self._sample_rate <= 0 or not self._chunks:
            return
        self._trim_front_to_samples(int(max(0.0, seconds) * self._sample_rate))

    def add_frame(self, frame: Any) -> None:
        raw_data = getattr(frame, "data", None)
        frame_rate = int(getattr(frame, "sample_rate", TARGET_SAMPLE_RATE) or TARGET_SAMPLE_RATE)
        channels = int(getattr(frame, "num_channels", 1) or 1)
        if not raw_data or frame_rate <= 0 or channels <= 0:
            return

        samples = array("h")
        samples.frombytes(bytes(raw_data))
        if not samples:
            return

        if channels > 1:
            mono = array("h")
            total = len(samples) - (len(samples) % channels)
            for idx in range(0, total, channels):
                mono.append(sum(samples[idx : idx + channels]) // channels)
            samples = mono

        if frame_rate > TARGET_SAMPLE_RATE and frame_rate % TARGET_SAMPLE_RATE == 0:
            stride = frame_rate // TARGET_SAMPLE_RATE
            samples = array("h", samples[::stride])
            effective_rate = TARGET_SAMPLE_RATE
        else:
            effective_rate = frame_rate

        if not self._chunks:
            self._sample_rate = effective_rate
        elif effective_rate != self._sample_rate:
            return

        max_samples = int(self._max_seconds * self._sample_rate)
        if max_samples <= 0:
            return

        self._chunks.append(samples.tobytes())
        self._total_samples += len(samples)
        self._trim_front_to_samples(max_samples)

    def snapshot(self) -> tuple[bytes, int, float, float]:
        if not self._chunks or self._total_samples <= 0:
            return b"", self._sample_rate, 0.0, 0.0
        pcm_bytes = b"".join(self._chunks)
        samples = array("h")
        samples.frombytes(pcm_bytes)
        if not samples:
            return b"", self._sample_rate, 0.0, 0.0

        window_len = max(1, int(self._sample_rate * ACTIVE_WINDOW_SECONDS))
        first_active: int | None = None
        last_active: int = 0
        for idx in range(0, len(samples), window_len):
            window = samples[idx : idx + window_len]
            if _samples_rms(window) >= MIN_VOICE_RMS:
                if first_active is None:
                    first_active = idx
                last_active = min(len(samples), idx + len(window))

        if first_active is None:
            return pcm_bytes, self._sample_rate, self.duration_seconds, _samples_rms(samples)

        pad_samples = int(SILENCE_TRIM_PAD_SECONDS * self._sample_rate)
        start_idx = max(0, first_active - pad_samples)
        end_idx = min(len(samples), last_active + pad_samples)
        trimmed = samples[start_idx:end_idx]
        active_rms = _samples_rms(samples[first_active:last_active])
        trimmed_duration = len(trimmed) / float(self._sample_rate)
        return trimmed.tobytes(), self._sample_rate, trimmed_duration, active_rms


def build_wav_bytes(pcm_bytes: bytes, sample_rate: int, num_channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(num_channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return buf.getvalue()


def _has_arabic_script(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def _has_devanagari_script(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


def _segment_field(seg: Any, name: str) -> Any:
    return seg.get(name) if isinstance(seg, dict) else getattr(seg, name, None)


def _aggregate_segment_stats(
    segments: list[Any],
) -> tuple[float, float]:
    """Duration-weighted average of avg_logprob and no_speech_prob across segments."""
    lp_weight = 0.0
    lp_sum = 0.0
    ns_weight = 0.0
    ns_sum = 0.0
    for seg in segments:
        start_t = _segment_field(seg, "start")
        end_t = _segment_field(seg, "end")
        w = max(0.1, float(end_t) - float(start_t)) if start_t is not None and end_t is not None else 1.0
        avg_lp = _segment_field(seg, "avg_logprob")
        no_sp = _segment_field(seg, "no_speech_prob")
        if avg_lp is not None:
            lp_sum += float(avg_lp) * w
            lp_weight += w
        if no_sp is not None:
            ns_sum += float(no_sp) * w
            ns_weight += w

    avg_logprob = lp_sum / lp_weight if lp_weight > 0.0 else DEFAULT_MISSING_SEGMENTS_LOGPROB
    no_speech = ns_sum / ns_weight if ns_weight > 0.0 else 0.10
    return avg_logprob, no_speech


def _is_hallucination(
    transcript: str,
    no_speech: float,
    duration_seconds: float,
) -> bool:
    if no_speech >= MAX_NO_SPEECH_PROB:
        return True
    cleaned = transcript.strip().lower()
    return cleaned in WHISPER_HALLUCINATION_PHRASES and (
        duration_seconds < MIN_HALLUCINATION_DURATION_SECONDS or no_speech >= HALLUCINATION_NO_SPEECH_THRESHOLD
    )


def _compute_whisper_confidence(
    segments: list[Any],
    transcript: str,
    duration_seconds: float,
) -> tuple[float, float]:
    if not transcript.strip():
        return 0.0, 1.0

    non_empty = [seg for seg in segments if (_segment_field(seg, "text") or "").strip()]
    avg_logprob, no_speech = _aggregate_segment_stats(non_empty or segments)

    if _is_hallucination(transcript, no_speech, duration_seconds):
        return 0.0, no_speech

    clamped_lp = max(MIN_LOGPROB_CLAMP, min(0.0, avg_logprob))
    confidence = math.exp(clamped_lp) * (1.0 - min(0.95, no_speech * 0.7))
    return round(max(0.0, min(1.0, confidence)), 4), round(no_speech, 4)


def _resolve_acoustic_language(raw_language: str | None, transcript: str) -> str | None:
    normalized = normalize_language_code(raw_language)
    if not transcript:
        return normalized

    script_lang = infer_script_language(transcript)

    # Unique-script languages (Tamil, Telugu, Kannada, Gujarati, etc.) are
    # unambiguous — the script alone identifies the language.
    if script_lang in UNIQUE_SCRIPT_LANGUAGES:
        return script_lang

    # Bengali script is shared only with Assamese; prefer Bengali unless
    # Whisper explicitly said Assamese.
    if script_lang == "bn" and normalized != "as":
        return "bn"

    # Whisper often misidentifies Indic languages as Urdu when Devanagari is
    # present — correct to the script-detected language or Hindi.
    if normalized == "ur" and not _has_arabic_script(transcript):
        return script_lang or "hi" if (_has_devanagari_script(transcript) or script_lang in {"hi", "mr"}) else None

    # For Devanagari-script languages (hi/mr) or when Whisper returned a
    # vague code, trust the script-level detection if it maps to a known
    # non-multi-regional Indic language.
    if script_lang in NON_MULTI_REGIONAL_LANGUAGES and script_lang in SUPPORTED_LANGUAGES:
        return script_lang

    return normalized


class GroqWhisperLanguageDetector:
    def __init__(
        self,
        api_key: str | None = None,
        client: openai.AsyncOpenAI | None = None,
        timeout_seconds: float = DEFAULT_PROBE_TIMEOUT_SECONDS,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.GROQ_API_KEY
        self._client = client
        self._timeout_seconds = timeout_seconds

    @property
    def enabled(self) -> bool:
        return bool(self._client is not None or (self._api_key and self._api_key.strip()))

    def _get_client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            self._client = openai.AsyncOpenAI(
                api_key=self._api_key,
                base_url=GROQ_OPENAI_BASE_URL,
                max_retries=0,
                timeout=httpx.Timeout(self._timeout_seconds, connect=1.5),
            )
        return self._client

    async def detect_language(
        self,
        pcm_bytes: bytes,
        sample_rate: int,
        duration_seconds: float,
        rms: float,
    ) -> AcousticLanguageProbeResult:
        if not self.enabled:
            return AcousticLanguageProbeResult(
                detected_language=None,
                raw_language=None,
                transcript="",
                confidence=0.0,
                no_speech_prob=1.0,
                duration_seconds=duration_seconds,
                error="detector_disabled",
            )
        if not pcm_bytes or duration_seconds < MIN_ACOUSTIC_PROBE_SECONDS or rms < MIN_VOICE_RMS:
            return AcousticLanguageProbeResult(
                detected_language=None,
                raw_language=None,
                transcript="",
                confidence=0.0,
                no_speech_prob=1.0,
                duration_seconds=duration_seconds,
                error="insufficient_audio",
            )

        wav_bytes = build_wav_bytes(pcm_bytes, sample_rate=sample_rate)
        client = self._get_client()
        try:
            resp = await asyncio.wait_for(
                client.audio.transcriptions.create(
                    file=("turn.wav", wav_bytes, "audio/wav"),
                    model=WHISPER_LID_MODEL,
                    response_format="verbose_json",
                    temperature=0.0,
                ),
                timeout=self._timeout_seconds,
            )
        except (TimeoutError, openai.APITimeoutError) as exc:
            logger.warning("Acoustic language probe timed out: %s", exc)
            return AcousticLanguageProbeResult(
                detected_language=None,
                raw_language=None,
                transcript="",
                confidence=0.0,
                no_speech_prob=1.0,
                duration_seconds=duration_seconds,
                error="timeout",
            )
        except (openai.APIError, httpx.HTTPError) as exc:
            logger.warning("Acoustic language probe failed: %s", exc)
            return AcousticLanguageProbeResult(
                detected_language=None,
                raw_language=None,
                transcript="",
                confidence=0.0,
                no_speech_prob=1.0,
                duration_seconds=duration_seconds,
                error=str(exc),
            )

        raw_language = getattr(resp, "language", None)
        transcript = (getattr(resp, "text", None) or "").strip()
        segments = list(getattr(resp, "segments", None) or [])
        confidence, no_speech = _compute_whisper_confidence(
            segments=segments,
            transcript=transcript,
            duration_seconds=duration_seconds,
        )
        detected = _resolve_acoustic_language(raw_language, transcript) if confidence > 0.0 else None
        return AcousticLanguageProbeResult(
            detected_language=detected,
            raw_language=raw_language,
            transcript=transcript,
            confidence=confidence,
            no_speech_prob=no_speech,
            duration_seconds=duration_seconds,
        )


def should_run_acoustic_probe(
    *,
    detector_enabled: bool,
    call_mode: str,
    is_substantively_locked: bool,
    stt_candidate_language: str | None,
    stt_confidence: float | None,
    word_count: int,
    duration_seconds: float,
    rms: float,
    is_hard_locked: bool = False,
) -> bool:
    if not detector_enabled:
        return False
    if duration_seconds < MIN_ACOUSTIC_PROBE_SECONDS or rms < MIN_VOICE_RMS:
        return False
    # Language-test mode intentionally bypasses stickiness — it is a
    # one-shot diagnostic flow and must always consult the acoustic probe.
    if call_mode == "language_test":
        return True
    # Once the primary transcript has confirmed a language twice in its
    # native script, a mid-call acoustic probe is more likely to introduce
    # jitter than correct an error. The caller-facing language stays stable
    # for the rest of the call unless an explicit user switch request occurs,
    # which flows through switch_explicit_choice on the controller side.
    if is_hard_locked:
        return False
    return not is_substantively_locked


def should_replace_transcript_with_acoustic(
    *,
    deepgram_text: str,
    deepgram_language: str | None,
    acoustic_result: AcousticLanguageProbeResult | None,
) -> bool:
    if acoustic_result is None or not acoustic_result.transcript:
        return False
    if acoustic_result.confidence < MIN_TRANSCRIPT_REPLACE_CONFIDENCE:
        return False
    if not acoustic_result.detected_language:
        return False

    dg_stripped = deepgram_text.strip()
    if not dg_stripped:
        return True
    if has_indic_script(dg_stripped):
        return False
    # Whisper returned Indic script but Deepgram didn't — Whisper is more
    # trustworthy for non-Latin transcripts.
    return has_indic_script(acoustic_result.transcript)
