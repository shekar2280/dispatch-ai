from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.infra.storage import list_global_prompt_keys_in_supabase
from scripts.seed_global_voice_prompts import (
    _render,
    seed_disambig_prompts,
    seed_switch_acks,
)


@pytest.mark.asyncio
async def test_seed_disambig_skips_existing_keys():
    existing = {"hi.mp3", "en.mp3", "ta.mp3"}
    with (
        patch(
            "app.services.infra.storage.list_global_prompt_keys_in_supabase",
            new_callable=AsyncMock,
            return_value=existing,
        ),
        patch(
            "scripts.seed_global_voice_prompts._render", new_callable=AsyncMock, return_value=b"RIFFdummywavdata"
        ) as mock_render,
        patch(
            "scripts.seed_global_voice_prompts._upload",
            new_callable=AsyncMock,
            return_value="emergency-audio/path.wav",
        ) as mock_upload,
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        results = await seed_disambig_prompts(dry_run=False, force=False, gap_seconds=0.0)
        uploaded_keys = [call.args[1] for call in mock_upload.call_args_list]
        assert "hi.wav" not in uploaded_keys
        assert "en.wav" not in uploaded_keys
        assert "ta.wav" not in uploaded_keys
        assert len(results) > 0
        assert mock_render.await_count == mock_upload.await_count


@pytest.mark.asyncio
async def test_seed_disambig_force_re_renders_all():
    with (
        patch(
            "app.services.infra.storage.list_global_prompt_keys_in_supabase",
            new_callable=AsyncMock,
            return_value={"hi.mp3"},
        ),
        patch(
            "scripts.seed_global_voice_prompts._render", new_callable=AsyncMock, return_value=b"dummybytes1234567890"
        ) as mock_render,
        patch(
            "scripts.seed_global_voice_prompts._upload",
            new_callable=AsyncMock,
            return_value="emergency-audio/path.mp3",
        ),
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        results = await seed_disambig_prompts(dry_run=False, force=True, gap_seconds=0.0)
        rendered_languages = [call.args[2] for call in mock_render.call_args_list]
        assert "hi" in rendered_languages
        assert len(results) >= 8


@pytest.mark.asyncio
async def test_seed_switch_acks_skips_existing_keys():
    existing = {"female/hi.mp3", "male/hi.mp3"}
    with (
        patch(
            "app.services.infra.storage.list_global_prompt_keys_in_supabase",
            new_callable=AsyncMock,
            return_value=existing,
        ),
        patch(
            "scripts.seed_global_voice_prompts._render", new_callable=AsyncMock, return_value=b"dummybytes1234567890"
        ) as mock_render,
        patch(
            "scripts.seed_global_voice_prompts._upload",
            new_callable=AsyncMock,
            return_value="emergency-audio/path.mp3",
        ),
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        results = await seed_switch_acks(dry_run=False, force=False, gap_seconds=0.0)
        assert len(results) >= 2
        assert mock_render.await_count > 0


@pytest.mark.asyncio
async def test_seed_prompts_respects_gap():
    with (
        patch(
            "app.services.infra.storage.list_global_prompt_keys_in_supabase", new_callable=AsyncMock, return_value=set()
        ),
        patch(
            "scripts.seed_global_voice_prompts._render", new_callable=AsyncMock, return_value=b"dummybytes1234567890"
        ),
        patch(
            "scripts.seed_global_voice_prompts._upload",
            new_callable=AsyncMock,
            return_value="emergency-audio/path.mp3",
        ),
        patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
    ):
        await seed_disambig_prompts(dry_run=False, force=True, gap_seconds=0.5)
        assert mock_sleep.call_count >= 8
        mock_sleep.assert_called_with(0.5)


@pytest.mark.asyncio
async def test_render_retries_on_failure():
    mock_generate = AsyncMock(side_effect=[Exception("rate limited"), b"valid-audio-bytes"])
    with patch("scripts.seed_global_voice_prompts.generate_voice_speech", mock_generate):
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            audio = await _render("test text", "flux-anjali-hi", "hi", max_attempts=2, initial_backoff=0.1)
            assert audio == b"valid-audio-bytes"
            assert mock_generate.call_count == 2
            mock_sleep.assert_called_once_with(0.1)


@pytest.mark.asyncio
async def test_generate_voice_speech_reserve_preview_flag():
    from app.services.audio.tts import generate_voice_speech

    with (
        patch("app.services.voice.providers.budget.reserve_budget", new_callable=AsyncMock) as mock_budget,
        patch(
            "app.services.audio.tts._synthesize_deepgram_audio",
            new_callable=AsyncMock,
            return_value=b"RIFF" + b"x" * 200,
        ),
    ):
        res = await generate_voice_speech("hello world", voice_id="aura-asteria-en", reserve_preview=False)
        assert len(res) > 100
        called_scopes = [call.args[0] for call in mock_budget.call_args_list]
        assert "voice-tts-characters" in called_scopes
        assert "deepgram-preview" not in called_scopes


@pytest.mark.asyncio
async def test_list_global_prompt_keys_in_supabase_parses_paths():
    fake_bucket = MagicMock()
    with patch("app.services.infra.storage._optional_storage_client") as mock_client:
        mock_client.return_value.storage.from_.return_value = fake_bucket
        with patch(
            "app.services.infra.storage._collect_bucket_paths",
            return_value=[
                "global-prompts/disambig/hi.mp3",
                "global-prompts/disambig/ta.wav",
                "global-prompts/other/noise.mp3",
            ],
        ):
            keys = await list_global_prompt_keys_in_supabase("disambig")
            assert keys == {"hi.mp3", "ta.wav"}
