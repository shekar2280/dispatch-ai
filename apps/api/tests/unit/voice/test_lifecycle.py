import io
import wave
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.services.audio.circular_audio_buffer import (
    BYTES_PER_SAMPLE,
    BYTES_PER_SEC,
    NUM_CHANNELS,
    SAMPLE_RATE,
    ChunkedAudioBuffer,
    stitch_wav_chunks,
)
from app.services.infra.storage import sign_call_recording


def generate_pcm_frame(duration_sec: float, sample_val: int = 500) -> bytes:
    num_samples = int(duration_sec * SAMPLE_RATE)
    return (sample_val.to_bytes(2, byteorder="little", signed=True)) * num_samples


def test_chunked_audio_buffer_memory_ceiling():
    buf = ChunkedAudioBuffer("test_ceiling", chunk_duration_sec=2.0)
    chunk_bytes = int(2.0 * BYTES_PER_SEC)
    one_second_pcm = generate_pcm_frame(1.0, 100)

    for _ in range(10):
        buf.push_caller_frame(one_second_pcm)
        if buf.ready_chunk():
            chunk = buf.pop_chunk()
            assert chunk is not None
            assert len(buf.caller_buffer) < chunk_bytes

    assert len(buf.caller_buffer) <= chunk_bytes


def test_chunked_audio_buffer_pop_and_stitch():
    buf = ChunkedAudioBuffer("test_pop", chunk_duration_sec=1.0)
    frame1 = generate_pcm_frame(1.0, 300)
    frame2 = generate_pcm_frame(1.0, 400)

    buf.push_caller_frame(frame1)
    assert buf.ready_chunk() is True
    res1 = buf.pop_chunk()
    assert res1 is not None
    wav1, idx1, offset1, dur1 = res1
    assert idx1 == 0
    assert offset1 == 0.0
    assert dur1 == 1.0

    buf.push_caller_frame(frame2)
    assert buf.ready_chunk() is True
    res2 = buf.pop_chunk()
    assert res2 is not None
    wav2, idx2, offset2, dur2 = res2
    assert idx2 == 1
    assert offset2 == 1.0
    assert dur2 == 1.0

    stitched = stitch_wav_chunks([wav1, wav2])
    assert stitched is not None
    with wave.open(io.BytesIO(stitched), "rb") as wf:
        assert wf.getnchannels() == NUM_CHANNELS
        assert wf.getsampwidth() == BYTES_PER_SAMPLE
        assert wf.getframerate() == SAMPLE_RATE
        assert wf.getnframes() == int(2.0 * SAMPLE_RATE)


def test_chunked_buffer_partial_flush():
    buf = ChunkedAudioBuffer("test_partial", chunk_duration_sec=5.0)
    half_sec_pcm = generate_pcm_frame(0.5, 150)
    buf.push_caller_frame(half_sec_pcm)

    assert buf.ready_chunk() is False
    assert buf.pop_chunk(force=False) is None

    forced = buf.pop_chunk(force=True)
    assert forced is not None
    wav, idx, offset, dur = forced
    assert idx == 0
    assert dur == 0.5
    with wave.open(io.BytesIO(wav), "rb") as wf:
        assert wf.getnframes() == int(0.5 * SAMPLE_RATE)


@pytest.mark.asyncio
async def test_sign_call_recording_url():
    org_id = uuid4()
    call_id = uuid4()
    path = f"call-recordings/{org_id}/{call_id}.wav"

    fake_client = MagicMock()
    fake_client.storage.from_.return_value.create_signed_url.return_value = {"signedURL": "https://signed.url/rec.wav"}

    with patch("app.services.infra.storage._call_storage_client", return_value=fake_client):
        url = await sign_call_recording(path, org_id, call_id, expires_in_seconds=300)
        assert url == "https://signed.url/rec.wav"


class DummyProcess:
    def __init__(self):
        self.userdata = {}


def test_prewarm_populates_userdata_vad():
    from app.services.voice.session.worker import prewarm

    proc = DummyProcess()
    prewarm(proc)
    assert "vad" in proc.userdata
    vad = proc.userdata["vad"]
    assert vad is not None
    assert hasattr(vad, "stream")
