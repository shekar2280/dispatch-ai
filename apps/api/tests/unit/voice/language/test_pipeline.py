import asyncio
import io
import time
import wave
from array import array
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import openai
import pytest
from livekit import rtc
from livekit.agents import llm, stt, tts, voice
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions
from livekit.agents.voice.audio_recognition import _EndOfTurnInfo, _EndOfTurnMetrics
from pydantic import ValidationError

from app.api.v1.voice.calls import SimulatorStartRequest
from app.services.telephony import call_session as call_session_service
from app.services.telephony.call_session import SimulatorEndRequest
from app.services.telephony.tokens import TokenRequest, TokenResponse
from app.services.voice.language.acoustic_detector import (
    MIN_VOICE_RMS,
    TARGET_SAMPLE_RATE,
    AcousticLanguageProbeResult,
    GroqWhisperLanguageDetector,
    TurnAudioCollector,
    _resolve_acoustic_language,
    build_wav_bytes,
    should_replace_transcript_with_acoustic,
    should_run_acoustic_probe,
)
from app.services.voice.language.controller import LanguageController, LanguageGateResult, language_display_name
from app.services.voice.language.turn_coordinator import TurnLanguageCoordinator
from app.services.voice.session.prompts import (
    build_clinic_prompt,
    build_language_test_prompt,
    build_language_test_startup_prompt,
)
from app.services.voice.session.tools import ClinicVoiceAgent, LanguageTestVoiceAgent


def _end_of_turn_info(transcript: str, confidence: float) -> _EndOfTurnInfo:
    return _EndOfTurnInfo(
        skip_reply=False,
        new_transcript=transcript,
        transcript_confidence=confidence,
        metrics=_EndOfTurnMetrics(
            started_speaking_at=None,
            stopped_speaking_at=None,
            transcription_delay=None,
            end_of_turn_delay=None,
        ),
    )


def _pcm_frame(sample_rate: int = 16000, duration_seconds: float = 0.8, amplitude: int = 1200, num_channels: int = 1):
    frames = int(sample_rate * duration_seconds)
    values: list[int] = []
    for idx in range(frames):
        val = amplitude if idx % 2 == 0 else -amplitude
        values.extend([val] * num_channels)
    samples = array("h", values)
    return SimpleNamespace(
        data=samples.tobytes(),
        sample_rate=sample_rate,
        num_channels=num_channels,
    )


def _stt_event(event_type: stt.SpeechEventType, text: str, language: str | None, confidence: float | None):
    return SimpleNamespace(
        type=event_type,
        alternatives=[SimpleNamespace(text=text, language=language, confidence=confidence)],
    )


def _transcribed_event(text: str, *, is_final: bool, language: str | None = None, item_id: str = "u-1"):
    return SimpleNamespace(
        transcript=text,
        is_final=is_final,
        language=language,
        item_id=item_id,
    )


def _chat_message(text: str, msg_id: str = "msg-1", transcript_confidence: float | None = None):
    msg = SimpleNamespace(
        id=msg_id,
        content=[text],
        transcript_confidence=transcript_confidence,
    )
    msg.text_content = lambda: " ".join(part for part in msg.content if isinstance(part, str))
    return msg


def test_turn_audio_collector_downsamples_folds_stereo_and_computes_rms():
    collector = TurnAudioCollector(max_seconds=2.0)
    frame_48k_stereo = _pcm_frame(sample_rate=48000, duration_seconds=1.0, amplitude=1500, num_channels=2)
    collector.add_frame(frame_48k_stereo)
    pcm, rate, duration, rms = collector.snapshot()
    assert rate == TARGET_SAMPLE_RATE
    assert abs(duration - 1.0) < 0.02
    assert rms >= 1000.0
    wav_bytes = build_wav_bytes(pcm, sample_rate=rate)
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == TARGET_SAMPLE_RATE
        assert wf.getsampwidth() == 2
    collector.clear()
    pcm_after, _, duration_after, rms_after = collector.snapshot()
    assert pcm_after == b""
    assert duration_after == 0.0
    assert rms_after == 0.0

    frame_24k_mono = _pcm_frame(sample_rate=24000, duration_seconds=0.8, amplitude=1200, num_channels=1)
    collector.add_frame(frame_24k_mono)
    pcm_24k, rate_24k, dur_24k, rms_24k = collector.snapshot()
    assert rate_24k == 24000
    assert abs(dur_24k - 0.8) < 0.02
    assert rms_24k >= 1000.0
    with wave.open(io.BytesIO(build_wav_bytes(pcm_24k, sample_rate=rate_24k)), "rb") as wf24:
        assert wf24.getframerate() == 24000
        assert wf24.getnchannels() == 1


@pytest.mark.asyncio
async def test_groq_whisper_detector_parses_verbose_json_and_marathi_devanagari():
    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    client.audio.transcriptions.create = AsyncMock(
        return_value=SimpleNamespace(
            language="marathi",
            text="नमस्कार मला उद्या सकाळी डॉक्टरांची अपॉइंटमेंट हवी आहे",
            segments=[{"avg_logprob": -0.14, "no_speech_prob": 0.04}],
        )
    )
    detector = GroqWhisperLanguageDetector(api_key="test-key", client=client, timeout_seconds=1.0)
    pcm, rate, dur, rms = (
        _pcm_frame(amplitude=2000).data,
        16000,
        0.9,
        2000.0,
    )
    result = await detector.detect_language(pcm_bytes=pcm, sample_rate=rate, duration_seconds=dur, rms=rms)
    assert result.error is None
    assert result.detected_language == "mr"
    assert result.confidence > 0.75
    assert "अपॉइंटमेंट" in result.transcript


@pytest.mark.asyncio
async def test_groq_whisper_detector_rejects_hallucination_on_low_speech_short_clip():
    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    client.audio.transcriptions.create = AsyncMock(
        return_value=SimpleNamespace(
            language="english",
            text="Thank you.",
            segments=[{"avg_logprob": -0.25, "no_speech_prob": 0.45}],
        )
    )
    detector = GroqWhisperLanguageDetector(api_key="test-key", client=client)
    result = await detector.detect_language(
        pcm_bytes=_pcm_frame(amplitude=500).data,
        sample_rate=16000,
        duration_seconds=0.8,
        rms=500.0,
    )
    assert result.confidence == 0.0
    assert result.detected_language is None


@pytest.mark.asyncio
async def test_groq_whisper_detector_isolates_timeout_and_api_errors():
    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/audio/transcriptions")
    client.audio.transcriptions.create = AsyncMock(side_effect=openai.APITimeoutError(request=req))
    detector = GroqWhisperLanguageDetector(api_key="test-key", client=client, timeout_seconds=0.2)
    result = await detector.detect_language(
        pcm_bytes=_pcm_frame(amplitude=1500).data,
        sample_rate=16000,
        duration_seconds=0.9,
        rms=1500.0,
    )
    assert result.detected_language is None
    assert result.confidence == 0.0
    assert result.error == "timeout"

    disabled_detector = GroqWhisperLanguageDetector(api_key="")
    assert disabled_detector.enabled is False
    disabled_result = await disabled_detector.detect_language(
        pcm_bytes=_pcm_frame(amplitude=1500).data,
        sample_rate=16000,
        duration_seconds=0.9,
        rms=1500.0,
    )
    assert disabled_result.error == "detector_disabled"


def test_should_run_acoustic_probe_and_transcript_replacement_rules():
    assert (
        should_run_acoustic_probe(
            detector_enabled=True,
            call_mode="receptionist",
            is_substantively_locked=False,
            stt_candidate_language="hi",
            stt_confidence=0.95,
            word_count=6,
            duration_seconds=1.1,
            rms=MIN_VOICE_RMS + 100,
        )
        is True
    )
    assert (
        should_run_acoustic_probe(
            detector_enabled=True,
            call_mode="receptionist",
            is_substantively_locked=False,
            stt_candidate_language="en",
            stt_confidence=0.95,
            word_count=6,
            duration_seconds=1.2,
            rms=MIN_VOICE_RMS + 100,
        )
        is True
    )
    assert (
        should_run_acoustic_probe(
            detector_enabled=True,
            call_mode="receptionist",
            is_substantively_locked=True,
            stt_candidate_language="en",
            stt_confidence=0.95,
            word_count=6,
            duration_seconds=1.2,
            rms=MIN_VOICE_RMS + 100,
        )
        is False
    )
    assert (
        should_run_acoustic_probe(
            detector_enabled=True,
            call_mode="language_test",
            is_substantively_locked=True,
            stt_candidate_language="en",
            stt_confidence=0.98,
            word_count=8,
            duration_seconds=1.2,
            rms=MIN_VOICE_RMS + 100,
        )
        is True
    )

    ta_probe = AcousticLanguageProbeResult(
        detected_language="ta",
        raw_language="tamil",
        transcript="வணக்கம் எனக்கு நாளை அப்பாயிண்ட்மெண்ட் வேண்டும்",
        confidence=0.91,
        no_speech_prob=0.03,
        duration_seconds=1.4,
    )
    assert (
        should_replace_transcript_with_acoustic(
            deepgram_text="vanakkam appointment",
            deepgram_language="hi",
            acoustic_result=ta_probe,
        )
        is True
    )
    for cross_lang, native_text in [
        ("ml", "എനിക്ക് നാളെ അപ്പോയിന്റ്മെന്റ് വേണം"),
        ("pa", "ਮੈਨੂੰ ਕੱਲ੍ਹ ਡਾਕਟਰ ਨਾਲ ਮਿਲਣਾ ਹੈ"),
        ("hi", "मुझे कल सुबह अपॉइंटमेंट चाहिए"),
    ]:
        cross_probe = AcousticLanguageProbeResult(
            detected_language=cross_lang,
            raw_language=cross_lang,
            transcript=native_text,
            confidence=0.87,
            no_speech_prob=0.03,
            duration_seconds=1.3,
        )
        assert (
            should_replace_transcript_with_acoustic(
                deepgram_text="english gibberish",
                deepgram_language="en",
                acoustic_result=cross_probe,
            )
            is True
        )
    assert (
        should_replace_transcript_with_acoustic(
            deepgram_text="Hello I need an appointment",
            deepgram_language="en",
            acoustic_result=AcousticLanguageProbeResult(
                detected_language="en",
                raw_language="english",
                transcript="Hello I need an appointment",
                confidence=0.95,
                no_speech_prob=0.02,
                duration_seconds=1.3,
            ),
        )
        is False
    )


@pytest.mark.asyncio
async def test_coordinator_preserves_low_stt_confidence_instead_of_forcing_100_percent_lock():
    published: list[tuple[str, dict]] = []
    switches: list[tuple[str, LanguageGateResult]] = []
    controller = LanguageController(default_language="en", confidence_threshold=0.75)

    async def apply_switch(lang: str, gate_result: LanguageGateResult):
        switches.append((lang, gate_result))

    coordinator = TurnLanguageCoordinator(
        call_mode="language_test",
        default_language="en",
        language_controller=controller,
        audio_collector=TurnAudioCollector(),
        acoustic_detector=GroqWhisperLanguageDetector(api_key=""),
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda ev, **kw: published.append((ev, kw)),
        can_evaluate_turn=lambda: True,
    )

    coordinator.on_stt_event(_stt_event(stt.SpeechEventType.INTERIM_TRANSCRIPT, "uh", "en", 0.40))
    assert len(published) == 1
    assert published[0][1]["status"] == "detecting"
    assert published[0][1]["locked"] is False
    assert switches == []

    coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, "uh okay", "en", 0.42))
    coordinator.on_user_transcribed(_transcribed_event("uh okay", is_final=True, language="en"))
    assert switches == []

    await coordinator.handle_user_turn(SimpleNamespace(), _chat_message("uh okay"))
    assert len(switches) == 1
    _, gate = switches[0]
    assert gate.locked is False
    assert gate.reason == "low_confidence"
    assert gate.confidence == pytest.approx(0.42, rel=1e-3)


@pytest.mark.asyncio
async def test_coordinator_replaces_tamil_transcript_with_acoustic_before_llm_turn():
    published: list[tuple[str, dict]] = []
    switches: list[tuple[str, LanguageGateResult]] = []
    controller = LanguageController(default_language="en", confidence_threshold=0.75)
    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    client.audio.transcriptions.create = AsyncMock(
        return_value=SimpleNamespace(
            language="tamil",
            text="வணக்கம் எனக்கு நாளை காலை மருத்துவரை அப்பாயிண்ட்மெண்ட் வேண்டும்",
            segments=[{"avg_logprob": -0.10, "no_speech_prob": 0.02}],
        )
    )
    detector = GroqWhisperLanguageDetector(api_key="test-key", client=client)

    async def apply_switch(lang: str, gate_result: LanguageGateResult):
        switches.append((lang, gate_result))

    coordinator = TurnLanguageCoordinator(
        call_mode="language_test",
        default_language="en",
        language_controller=controller,
        audio_collector=TurnAudioCollector(),
        acoustic_detector=detector,
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda ev, **kw: published.append((ev, kw)),
        can_evaluate_turn=lambda: True,
    )

    coordinator.on_audio_frame(_pcm_frame(sample_rate=16000, duration_seconds=1.1, amplitude=1800))
    coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, "vanakkam doctor venum", "hi", 0.72))
    coordinator.on_user_transcribed(_transcribed_event("vanakkam doctor venum", is_final=True, language="hi"))
    msg = _chat_message("vanakkam doctor venum", msg_id="turn-ta-1")

    await coordinator.handle_user_turn(SimpleNamespace(), msg)

    assert len(switches) == 1
    switched_lang, gate = switches[0]
    assert switched_lang == "ta"
    assert gate.locked is True
    assert gate.source == "groq_whisper"
    assert "வணக்கம்" in msg.text_content()
    corrected_events = [p for ev, p in published if ev == "transcript" and p.get("corrected") is True]
    assert len(corrected_events) == 1
    assert corrected_events[0]["previous_text"] == "vanakkam doctor venum"
    assert corrected_events[0]["language"] == "ta"


@pytest.mark.asyncio
async def test_coordinator_honors_explicit_switch_even_after_substantive_lock():
    switches: list[tuple[str, LanguageGateResult]] = []
    controller = LanguageController(default_language="en")
    controller.lock_explicit_choice("en")
    assert controller.is_substantively_locked is True

    async def apply_switch(lang: str, gate_result: LanguageGateResult):
        switches.append((lang, gate_result))

    coordinator = TurnLanguageCoordinator(
        call_mode="receptionist",
        default_language="en",
        language_controller=controller,
        audio_collector=TurnAudioCollector(),
        acoustic_detector=GroqWhisperLanguageDetector(api_key=""),
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda ev, **kw: None,
        can_evaluate_turn=lambda: True,
    )

    await coordinator.handle_user_turn(SimpleNamespace(), _chat_message("Hindi mein baat karo"))
    assert len(switches) == 1
    lang, gate = switches[0]
    assert lang == "hi"
    assert gate.locked is True
    assert gate.reason == "explicit_language_switch"


@pytest.mark.asyncio
async def test_agent_hooks_wait_for_language_resolution_and_skip_shortcut_on_unsupported_turn():
    events: list[str] = []
    lang_agent = LanguageTestVoiceAgent(system_prompt="test", language="en")

    async def pending_task():
        await asyncio.sleep(0.01)
        events.append("pending_done")

    async def turn_handler(_ctx, _msg):
        events.append("handler_done")

    lang_agent.pending_language_switch = asyncio.create_task(pending_task())
    lang_agent.turn_language_handler = turn_handler
    msg = _chat_message("Hello world", msg_id="m-lang-1")
    await lang_agent.on_user_turn_completed(SimpleNamespace(), msg)
    assert events == ["pending_done", "handler_done"]
    assert lang_agent.pending_language_switch is None

    clinic_agent = ClinicVoiceAgent(system_prompt="test", language="en")
    clinic_agent.last_turn_unsupported = True
    chat_ctx = SimpleNamespace(
        items=[SimpleNamespace(role="user", text_content="bye")],
        to_dict=lambda: {"items": [{"role": "user", "content": "bye"}]},
    )

    async def fake_default_llm_node(*_args, **_kwargs):
        yield "delegated_to_llm"

    with (
        patch("app.services.voice.providers.budget.reserve_llm", AsyncMock(return_value=100)),
        patch("app.services.voice.providers.budget.settle_llm", AsyncMock()),
        patch("livekit.agents.Agent.default.llm_node", side_effect=fake_default_llm_node),
    ):
        chunks_unsupported = [
            chunk async for chunk in clinic_agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice=None))
        ]
        clinic_agent.last_turn_unsupported = False
        clinic_agent.last_turn_low_confidence = True
        chunks_low_conf = [
            chunk async for chunk in clinic_agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice=None))
        ]
    assert chunks_unsupported == ["delegated_to_llm"]
    assert chunks_low_conf == ["delegated_to_llm"]

    clinic_agent.last_turn_low_confidence = False
    chunks_normal = [chunk async for chunk in clinic_agent.llm_node(chat_ctx, [], SimpleNamespace(tool_choice=None))]
    assert chunks_normal != ["delegated_to_llm"] and len(chunks_normal) == 1


def test_call_mode_schemas_and_token_forwarding():
    req_default = SimulatorStartRequest(caller_phone="+15551234567")
    assert req_default.call_mode == "receptionist"
    assert req_default.caller_name == "Test Caller"

    with pytest.raises(ValidationError):
        SimulatorStartRequest(caller_name="Asha", caller_phone="+919876543210", call_mode="language_test")
    with pytest.raises(ValidationError):
        SimulatorStartRequest(caller_phone="+15551234567", call_mode="unknown_mode")
    with pytest.raises(ValidationError):
        SimulatorStartRequest(caller_phone="123")
    with pytest.raises(ValidationError):
        SimulatorStartRequest(caller_phone="+15551234567", org_id=str(uuid4()))

    with pytest.raises(ValidationError):
        TokenRequest(org_id=str(uuid4()), call_mode="language_test")
    assert TokenRequest(org_id=str(uuid4())).call_mode == "receptionist"
    tok_resp = TokenResponse(
        server_url="wss://example.livekit.cloud",
        room_name="room-1",
        participant_name="caller-1",
        token="jwt",
        call_id="call-1",
        call_budget_seconds=120,
        call_mode="language_test",
    )
    assert tok_resp.call_mode == "language_test"


@pytest.mark.asyncio
async def test_end_simulator_call_accepts_language_test_sessions():
    org_id = uuid4()
    call_id = uuid4()
    captured_stmt = []

    class DummyDB:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def scalar(self, stmt):
            compiled = stmt.compile()
            captured_stmt.append((str(compiled), dict(compiled.params)))
            return SimpleNamespace(id=call_id, ended_at=None)

    terminate_mock = AsyncMock()
    with (
        patch.object(call_session_service, "AsyncSessionLocal", return_value=DummyDB()),
        patch("app.services.voice.lifecycle.terminate_call", terminate_mock),
    ):
        resp = await call_session_service.end_simulator_call(
            call_id,
            SimulatorEndRequest(org_id=str(org_id), call_outcome="caller_abandoned"),
        )
    assert resp == {"status": "recorded", "call_id": str(call_id), "already_settled": False}
    terminate_mock.assert_awaited_once_with(call_id, org_id, "caller_abandoned")
    sql_text, params = captured_stmt[0]
    assert "calls.id" in sql_text and "calls.org_id" in sql_text


@pytest.mark.asyncio
async def test_coordinator_defers_provisional_opener_and_upgrades_on_turn2_marathi():
    published: list[tuple[str, dict]] = []
    switches: list[tuple[str, LanguageGateResult]] = []
    controller = LanguageController(default_language="en", confidence_threshold=0.75)

    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    client.audio.transcriptions.create = AsyncMock(
        side_effect=[
            SimpleNamespace(
                language="english",
                text="Hello doctor",
                segments=[{"avg_logprob": -0.10, "no_speech_prob": 0.02}],
            ),
            SimpleNamespace(
                language="marathi",
                text="मला उद्या सकाळी अपॉइंटमेंट हवी आहे",
                segments=[{"avg_logprob": -0.09, "no_speech_prob": 0.02}],
            ),
        ]
    )

    async def apply_switch(lang: str, gate_result: LanguageGateResult):
        switches.append((lang, gate_result))

    coordinator = TurnLanguageCoordinator(
        call_mode="receptionist",
        default_language="en",
        language_controller=controller,
        audio_collector=TurnAudioCollector(),
        acoustic_detector=GroqWhisperLanguageDetector(api_key="test-key", client=client),
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda ev, **kw: published.append((ev, kw)),
        can_evaluate_turn=lambda: True,
    )

    coordinator.on_audio_frame(_pcm_frame(sample_rate=16000, duration_seconds=0.9, amplitude=1500))
    coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, "Hello doctor", "en", 0.96))
    await coordinator.handle_user_turn(SimpleNamespace(), _chat_message("Hello doctor", msg_id="t1"))
    assert len(switches) == 1
    assert switches[0][1].provisional is True
    assert switches[0][1].reason == "provisional_opener"
    assert controller.is_substantively_locked is False

    coordinator.on_audio_frame(_pcm_frame(sample_rate=16000, duration_seconds=1.1, amplitude=1600))
    coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, "mala udya appointment", "en", 0.90))
    msg2 = _chat_message("mala udya appointment", msg_id="t2")
    await coordinator.handle_user_turn(SimpleNamespace(), msg2)
    assert len(switches) == 2
    assert switches[1][0] == "mr"
    assert switches[1][1].provisional is False
    assert controller.is_substantively_locked is True
    assert "अपॉइंटमेंट" in msg2.text_content()


class _FakeLLMStream(llm.LLMStream):
    def __init__(self, llm_inst, *, chat_ctx, tools, conn_options, reply_text: str):
        super().__init__(llm_inst, chat_ctx=chat_ctx, tools=tools, conn_options=conn_options)
        self._reply_text = reply_text

    async def _run(self) -> None:
        self._event_ch.send_nowait(
            llm.ChatChunk(id="chunk-1", delta=llm.ChoiceDelta(role="assistant", content=self._reply_text))
        )


class _RecordingLLM(llm.LLM):
    def __init__(self, reply_fn):
        super().__init__()
        self.recorded_contexts: list[list[tuple[str, str]]] = []
        self._reply_fn = reply_fn

    def chat(
        self,
        *,
        chat_ctx,
        tools=None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls=None,
        tool_choice=None,
        extra_kwargs=None,
    ) -> llm.LLMStream:
        snapshot = [(msg.role, msg.text_content or "") for msg in chat_ctx.messages()]
        self.recorded_contexts.append(snapshot)
        return _FakeLLMStream(
            self,
            chat_ctx=chat_ctx,
            tools=list(tools or []),
            conn_options=conn_options,
            reply_text=self._reply_fn(snapshot),
        )


class _TaggedChunkedStream(tts.ChunkedStream):
    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        self._tts.sink.append((self._tts.voice_tag, self._input_text))
        output_emitter.initialize(
            request_id="r-1",
            sample_rate=16000,
            num_channels=1,
            mime_type="audio/pcm",
        )
        output_emitter.push(bytes(3200))
        output_emitter.flush()


class _TaggedTTS(tts.TTS):
    def __init__(self, voice_tag: str, sink: list[tuple[str, str]]) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=16000,
            num_channels=1,
        )
        self.voice_tag = voice_tag
        self.sink = sink

    def synthesize(
        self,
        text: str,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> tts.ChunkedStream:
        return _TaggedChunkedStream(tts=self, input_text=text, conn_options=conn_options)


class _NoopAudioOutput(voice.io.AudioOutput):
    def __init__(self) -> None:
        super().__init__(label="noop", capabilities=voice.io.AudioOutputCapabilities(pause=False))
        self._has_active_segment = False

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        was_capturing = self._has_active_segment
        await super().capture_frame(frame)
        if not was_capturing:
            self._has_active_segment = True
            self.on_playback_started(created_at=time.time())

    def flush(self) -> None:
        super().flush()
        if self._has_active_segment:
            self._has_active_segment = False
            self.on_playback_finished(playback_position=0.0, interrupted=False)

    def clear_buffer(self) -> None:
        self._has_active_segment = False


def test_turn_audio_collector_rolling_buffer_preroll_and_silence_trim():
    collector = TurnAudioCollector(max_seconds=4.0)
    collector.add_frame(_pcm_frame(sample_rate=16000, duration_seconds=6.0, amplitude=0))
    collector.add_frame(_pcm_frame(sample_rate=16000, duration_seconds=0.8, amplitude=1800))
    collector.trim_to_recent(1.2)
    pcm, rate, duration, rms = collector.snapshot()
    assert rate == 16000
    assert 0.75 <= duration <= 1.25
    assert rms >= 1200.0
    assert len(pcm) > 0

    collector.clear()
    collector.add_frame(_pcm_frame(sample_rate=16000, duration_seconds=3.0, amplitude=0))
    collector.add_frame(_pcm_frame(sample_rate=16000, duration_seconds=1.0, amplitude=1600))
    collector.add_frame(_pcm_frame(sample_rate=16000, duration_seconds=2.0, amplitude=0))
    trimmed_pcm, _, trimmed_dur, trimmed_rms = collector.snapshot()
    assert len(trimmed_pcm) > 0
    assert 1.0 <= trimmed_dur <= 1.65
    assert trimmed_rms >= 1200.0


@pytest.mark.asyncio
async def test_whisper_confidence_ignores_silent_preamble_segment_and_overrides_wrong_header_with_indic_script():
    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    client.audio.transcriptions.create = AsyncMock(
        return_value=SimpleNamespace(
            language="malayalam",
            text="నమస్కారం. ఫిరోజ్ క్లినిక్ తెరిచిందా?",
            segments=[
                {"start": 0.0, "end": 1.4, "text": "", "avg_logprob": -0.9, "no_speech_prob": 0.72},
                {
                    "start": 1.4,
                    "end": 3.0,
                    "text": "నమస్కారం. ఫిరోజ్ క్లినిక్ తెరిచిందా?",
                    "avg_logprob": -0.14,
                    "no_speech_prob": 0.03,
                },
            ],
        )
    )
    detector = GroqWhisperLanguageDetector(api_key="test-key", client=client)
    res = await detector.detect_language(
        pcm_bytes=_pcm_frame(amplitude=1500).data,
        sample_rate=16000,
        duration_seconds=1.6,
        rms=1500.0,
    )
    assert res.detected_language == "te"
    assert res.confidence > 0.75
    assert _resolve_acoustic_language("malayalam", "నమస్కారం మీకు ఎలా సహాయం చేయగలను") == "te"
    assert (
        should_replace_transcript_with_acoustic(
            deepgram_text="Namaskaram. Viroj Clinic tersignal.",
            deepgram_language="en",
            acoustic_result=res,
        )
        is True
    )


@pytest.mark.asyncio
async def test_language_test_mode_ignores_explicit_request_hijack_and_detects_spoken_language():
    switches: list[tuple[str, LanguageGateResult]] = []

    async def apply_switch(lang: str, gate_result: LanguageGateResult):
        switches.append((lang, gate_result))

    test_coordinator = TurnLanguageCoordinator(
        call_mode="language_test",
        default_language="en",
        language_controller=LanguageController(default_language="en", confidence_threshold=0.75),
        audio_collector=TurnAudioCollector(),
        acoustic_detector=GroqWhisperLanguageDetector(api_key=""),
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda *_args, **_kw: None,
        can_evaluate_turn=lambda: True,
    )
    for idx, phrase_text in enumerate(["Do you know Hindi?", "Can you speak in Hindi?"], start=1):
        test_coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, phrase_text, "en", 0.96))
        await test_coordinator.handle_user_turn(SimpleNamespace(), _chat_message(phrase_text, msg_id=f"lt-{idx}"))
    assert [gate.language for _, gate in switches] == ["en", "en"]
    assert all(gate.reason == "language_test_detection" for _, gate in switches)

    rec_switches: list[tuple[str, LanguageGateResult]] = []

    async def apply_rec_switch(lang: str, gate_result: LanguageGateResult):
        rec_switches.append((lang, gate_result))

    rec_coordinator = TurnLanguageCoordinator(
        call_mode="receptionist",
        default_language="en",
        language_controller=LanguageController(default_language="en", confidence_threshold=0.75),
        audio_collector=TurnAudioCollector(),
        acoustic_detector=GroqWhisperLanguageDetector(api_key=""),
        stt_provider="deepgram",
        apply_switch=apply_rec_switch,
        publish_event=lambda *_args, **_kw: None,
        can_evaluate_turn=lambda: True,
    )
    rec_coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, "Do you know Hindi?", "en", 0.96))
    await rec_coordinator.handle_user_turn(SimpleNamespace(), _chat_message("Do you know Hindi?", msg_id="rc-1"))
    assert rec_switches[0][0] == "en"
    rec_coordinator.on_stt_event(
        _stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, "Can you speak in Hindi?", "en", 0.96)
    )
    await rec_coordinator.handle_user_turn(SimpleNamespace(), _chat_message("Can you speak in Hindi?", msg_id="rc-2"))
    assert rec_switches[-1][0] == "hi"
    assert rec_switches[-1][1].reason == "explicit_language_switch"


@pytest.mark.asyncio
async def test_real_agent_activity_5_turn_language_test_pipeline_zero_lag_and_tts_swap():
    tts_calls: list[tuple[str, str]] = []
    voice_by_lang = {
        "en": "flux-priya-en",
        "te": "flux-sravani-te",
        "hi": "flux-anjali-hi",
    }

    def reply_for_snapshot(snapshot: list[tuple[str, str]]) -> str:
        system_prompt = next((text for role, text in snapshot if role == "system"), "")
        if "DETECTED LANGUAGE = Telugu (te)" in system_prompt:
            return "నేను తెలుగు భాషను గుర్తించాను."
        if "DETECTED LANGUAGE = Hindi (hi)" in system_prompt:
            return "मैंने हिंदी भाषा को पहचाना है।"
        if "DETECTED LANGUAGE = English (en)" in system_prompt:
            return "I detected English."
        return "UNKNOWN_FALLBACK_QNA"

    fake_llm = _RecordingLLM(reply_for_snapshot)
    initial_tts = _TaggedTTS("flux-priya-en", tts_calls)
    session = voice.AgentSession(
        llm=fake_llm,
        tts=initial_tts,
        turn_handling={"preemptive_generation": {"enabled": False}},
    )
    session.output.audio = _NoopAudioOutput()

    agent = LanguageTestVoiceAgent(
        system_prompt=build_language_test_startup_prompt(),
        language="en",
    )

    client = MagicMock()
    client.audio = MagicMock()
    client.audio.transcriptions = MagicMock()
    client.audio.transcriptions.create = AsyncMock(
        side_effect=[
            SimpleNamespace(
                language="telugu",
                text="నమస్కారం. ఫిరోజ్ క్లినిక్ తెరిచిందా?",
                segments=[
                    {
                        "start": 0.0,
                        "end": 1.3,
                        "text": "నమస్కారం. ఫిరోజ్ క్లినిక్ తెరిచిందా?",
                        "avg_logprob": -0.11,
                        "no_speech_prob": 0.02,
                    }
                ],
            ),
            SimpleNamespace(
                language="english",
                text="Hello. Is the claiming coupon today?",
                segments=[
                    {
                        "start": 0.0,
                        "end": 1.2,
                        "text": "Hello. Is the claiming coupon today?",
                        "avg_logprob": -0.08,
                        "no_speech_prob": 0.01,
                    }
                ],
            ),
            SimpleNamespace(
                language="english",
                text="Do you know Hindi?",
                segments=[
                    {
                        "start": 0.0,
                        "end": 1.0,
                        "text": "Do you know Hindi?",
                        "avg_logprob": -0.06,
                        "no_speech_prob": 0.01,
                    }
                ],
            ),
            SimpleNamespace(
                language="hindi",
                text="क्या आपको हिंदी आता है?",
                segments=[
                    {
                        "start": 0.0,
                        "end": 1.2,
                        "text": "क्या आपको हिंदी आता है?",
                        "avg_logprob": -0.09,
                        "no_speech_prob": 0.02,
                    }
                ],
            ),
            SimpleNamespace(
                language="telugu",
                text="మీకు తెలుగు వచ్చా?",
                segments=[
                    {"start": 0.0, "end": 1.1, "text": "మీకు తెలుగు వచ్చా?", "avg_logprob": -0.10, "no_speech_prob": 0.02}
                ],
            ),
        ]
    )

    active_voice_tag = "flux-priya-en"

    async def apply_switch(new_lang: str, gate_result: LanguageGateResult):
        nonlocal active_voice_tag
        target_voice = voice_by_lang.get(new_lang, "flux-priya-en")
        if target_voice != active_voice_tag:
            active_voice_tag = target_voice
            agent.update_options(tts=_TaggedTTS(target_voice, tts_calls))
        agent.language = new_lang
        prompt = build_language_test_prompt(
            effective_lang=new_lang,
            candidate_label=language_display_name(gate_result.candidate_language or new_lang),
            confidence_pct=round(float(gate_result.confidence or 0.0) * 100),
            is_unsupported=gate_result.reason == "unsupported_language",
            is_low_confidence=gate_result.reason in {"unidentified_candidate", "low_confidence"},
        )
        await agent.update_instructions(prompt)

    collector = TurnAudioCollector(max_seconds=12.0)
    coordinator = TurnLanguageCoordinator(
        call_mode="language_test",
        default_language="en",
        language_controller=LanguageController(default_language="en", confidence_threshold=0.75),
        audio_collector=collector,
        acoustic_detector=GroqWhisperLanguageDetector(api_key="test-key", client=client),
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda *_args, **_kw: None,
        can_evaluate_turn=lambda: True,
    )
    agent.turn_language_handler = coordinator.handle_user_turn

    await session.start(agent, record=False)
    try:
        activity = session._activity
        turns = [
            (15.0, "Namaskaram. Viroj Clinic tersignal.", "en", 0.85, "te", "flux-sravani-te", "నమస్కారం"),
            (1.0, "Hello. Is the claiming coupon today?", "en", 0.94, "en", "flux-priya-en", "claiming coupon"),
            (1.0, "Do you know Hindi?", "en", 0.96, "en", "flux-priya-en", "Do you know Hindi?"),
            (1.0, "क्या आपको हिंदी आता है?", "hi", 0.95, "hi", "flux-anjali-hi", "हिंदी"),
            (1.0, "Miku Telugu vachha", "en", 0.88, "te", "flux-sravani-te", "తెలుగు"),
        ]
        for idx, (
            pre_silence_sec,
            dg_text,
            dg_lang,
            dg_conf,
            expected_lang,
            expected_voice,
            expected_user_substr,
        ) in enumerate(turns):
            if pre_silence_sec > 0:
                coordinator.on_audio_frame(_pcm_frame(sample_rate=16000, duration_seconds=pre_silence_sec, amplitude=0))
            coordinator.on_stt_event(SimpleNamespace(type=stt.SpeechEventType.START_OF_SPEECH))
            coordinator.on_audio_frame(_pcm_frame(sample_rate=16000, duration_seconds=1.1, amplitude=1800))
            coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, dg_text, dg_lang, dg_conf))
            assert activity.on_end_of_turn(_end_of_turn_info(dg_text, dg_conf)) is True
            await activity.wait_for_idle()
            recorded_ctx = fake_llm.recorded_contexts[idx]
            system_msgs = [text for role, text in recorded_ctx if role == "system"]
            user_msgs = [text for role, text in recorded_ctx if role == "user"]
            assistant_msgs = [text for role, text in recorded_ctx if role == "assistant"]
            assert len(system_msgs) == 1
            assert f"({expected_lang})" in system_msgs[0]
            assert len(user_msgs) == 1
            assert expected_user_substr in user_msgs[0]
            assert assistant_msgs == []
            assert tts_calls[-1][0] == expected_voice
    finally:
        await session.aclose()


@pytest.mark.asyncio
async def test_real_agent_activity_receptionist_mode_syncs_turn_ctx_and_preserves_history():
    tts_calls: list[tuple[str, str]] = []

    def reply_for_snapshot(snapshot: list[tuple[str, str]]) -> str:
        system_prompt = next((text for role, text in snapshot if role == "system"), "")
        if "LOCKED CONVERSATION LANGUAGE: Hindi (hi)" in system_prompt:
            return "नमस्ते, कृपया बताइए आपको किस समय अपॉइंटमेंट चाहिए?"
        return "Hello! How can I help?"

    fake_llm = _RecordingLLM(reply_for_snapshot)
    session = voice.AgentSession(
        llm=fake_llm,
        tts=_TaggedTTS("flux-priya-en", tts_calls),
        turn_handling={"preemptive_generation": {"enabled": False}},
    )
    session.output.audio = _NoopAudioOutput()

    initial_prompt = await build_clinic_prompt(
        db=None,
        org_id=uuid4(),
        clinic_name="Viroj Clinic",
        tz_name="Asia/Kolkata",
        caller_name=None,
        caller_phone="+919999999999",
        closure_notice=None,
        language="en",
    )
    agent = ClinicVoiceAgent(system_prompt=initial_prompt, language="en")

    async def apply_switch(new_lang: str, gate_result: LanguageGateResult):
        if gate_result.provisional or new_lang == agent.language:
            return
        agent.language = new_lang
        agent.update_options(tts=_TaggedTTS(f"flux-{new_lang}", tts_calls))
        switched_prompt = await build_clinic_prompt(
            db=None,
            org_id=uuid4(),
            clinic_name="Viroj Clinic",
            tz_name="Asia/Kolkata",
            caller_name=None,
            caller_phone="+919999999999",
            closure_notice=None,
            language=new_lang,
        )
        await agent.update_instructions(switched_prompt)

    coordinator = TurnLanguageCoordinator(
        call_mode="receptionist",
        default_language="en",
        language_controller=LanguageController(default_language="en", confidence_threshold=0.75),
        audio_collector=TurnAudioCollector(),
        acoustic_detector=GroqWhisperLanguageDetector(api_key=""),
        stt_provider="deepgram",
        apply_switch=apply_switch,
        publish_event=lambda *_args, **_kw: None,
        can_evaluate_turn=lambda: True,
    )
    agent.turn_language_handler = coordinator.handle_user_turn

    await session.start(agent, record=False)
    try:
        activity = session._activity
        with (
            patch("app.services.voice.providers.budget.reserve_llm", AsyncMock(return_value=100)),
            patch("app.services.voice.providers.budget.settle_llm", AsyncMock()),
            patch("app.services.voice.providers.budget.reserve_budget", AsyncMock(return_value=None)),
        ):
            hi_text = "नमस्ते मुझे कल सुबह डॉक्टर से मिलना है"
            coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, hi_text, "hi", 0.94))
            assert activity.on_end_of_turn(_end_of_turn_info(hi_text, 0.94)) is True
            await activity.wait_for_idle()
            turn1_ctx = fake_llm.recorded_contexts[0]
            assert any(
                role == "system" and "LOCKED CONVERSATION LANGUAGE: Hindi (hi)" in text for role, text in turn1_ctx
            )
            assert tts_calls[0][0] == "flux-hi"

            follow_up = "हाँ, सुबह दस बजे ठीक है"
            coordinator.on_stt_event(_stt_event(stt.SpeechEventType.FINAL_TRANSCRIPT, follow_up, "hi", 0.92))
            assert activity.on_end_of_turn(_end_of_turn_info(follow_up, 0.92)) is True
            await activity.wait_for_idle()
            turn2_ctx = fake_llm.recorded_contexts[1]
            turn2_users = [text for role, text in turn2_ctx if role == "user"]
            turn2_assistants = [text for role, text in turn2_ctx if role == "assistant"]
            assert turn2_users == [hi_text, follow_up]
            assert len(turn2_assistants) == 1
    finally:
        await session.aclose()
