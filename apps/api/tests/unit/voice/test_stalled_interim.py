import asyncio

import pytest
from livekit.agents import stt

from app.services.voice.session.instrumentation import promote_stalled_interims


def _event(kind, text=""):
    return stt.SpeechEvent(
        type=kind,
        request_id="r1",
        alternatives=[stt.SpeechData(language="en", text=text)] if text else [],
    )


async def _source(script):
    for delay, event in script:
        await asyncio.sleep(delay)
        yield event


async def _collect(script, stall=0.05):
    return [
        (e.type, e.alternatives[0].text if e.alternatives else "")
        async for e in promote_stalled_interims(_source(script), stall_seconds=stall)
    ]


@pytest.mark.asyncio
async def test_interim_without_final_is_promoted_to_final():
    out = await _collect(
        [
            (0, _event(stt.SpeechEventType.INTERIM_TRANSCRIPT, "Priya Sahoo.")),
            (0.2, _event(stt.SpeechEventType.END_OF_SPEECH)),
        ]
    )
    assert (stt.SpeechEventType.FINAL_TRANSCRIPT, "Priya Sahoo.") in out


@pytest.mark.asyncio
async def test_late_final_with_same_text_is_not_repeated():
    out = await _collect(
        [
            (0, _event(stt.SpeechEventType.INTERIM_TRANSCRIPT, "Priya Sahoo.")),
            (0.2, _event(stt.SpeechEventType.FINAL_TRANSCRIPT, "priya sahoo")),
        ]
    )
    finals = [text for kind, text in out if kind == stt.SpeechEventType.FINAL_TRANSCRIPT]
    assert finals == ["Priya Sahoo."]


@pytest.mark.asyncio
async def test_normal_final_passes_through_without_promotion():
    out = await _collect(
        [
            (0, _event(stt.SpeechEventType.INTERIM_TRANSCRIPT, "Priya")),
            (0.01, _event(stt.SpeechEventType.FINAL_TRANSCRIPT, "Priya Sahoo.")),
            (0.2, _event(stt.SpeechEventType.END_OF_SPEECH)),
        ]
    )
    finals = [text for kind, text in out if kind == stt.SpeechEventType.FINAL_TRANSCRIPT]
    assert finals == ["Priya Sahoo."]


@pytest.mark.asyncio
async def test_steady_interims_while_speaking_are_not_cut_off():
    script = [(0.02, _event(stt.SpeechEventType.INTERIM_TRANSCRIPT, "I want to book" + " x" * i)) for i in range(8)]
    script.append((0.01, _event(stt.SpeechEventType.FINAL_TRANSCRIPT, "I want to book tomorrow")))
    out = await _collect(script)
    finals = [text for kind, text in out if kind == stt.SpeechEventType.FINAL_TRANSCRIPT]
    assert finals == ["I want to book tomorrow"]
