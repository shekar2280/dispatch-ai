import asyncio
import io
import wave
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from app.services.audio.greeting_playback import _audio_cache, load_greeting_frames, matching_greeting_asset
from app.services.audio.voice_configuration import resolve_speech_route


def test_saved_greeting_requires_matching_text_language_and_voice():
    route = resolve_speech_route("flux-ajay-hi", "hi")
    org = SimpleNamespace(
        voice_settings={"greeting_asset": {"status": "ready", "content_hash": route.cache_key("Welcome")}}
    )
    assert matching_greeting_asset(org, route, "Welcome")
    assert matching_greeting_asset(org, route, "Welcome to another clinic") is None
    assert matching_greeting_asset(org, resolve_speech_route("flux-anjali-hi", "hi"), "Welcome") is None
    assert matching_greeting_asset(org, resolve_speech_route("flux-priya-en", "en"), "Welcome") is None
    org.voice_settings["greeting_asset"]["status"] = "pending"
    assert matching_greeting_asset(org, route, "Welcome") is None


def test_saved_wav_decodes_without_synthesis(tmp_path, monkeypatch):
    route = resolve_speech_route("flux-ajay-hi", "hi")
    key = route.cache_key("Cached greeting")
    org = SimpleNamespace(
        id="clinic",
        voice_settings={
            "greeting_asset": {
                "status": "ready",
                "content_hash": key,
                "codec": "wav",
                "audio_url": "/backend-only/greeting.wav",
            }
        },
    )
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    directory = tmp_path / "greetings"
    directory.mkdir()
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\0\0" * 2400)
    (directory / f"clinic_{key}.wav").write_bytes(output.getvalue())
    _audio_cache.clear()
    frames = asyncio.run(load_greeting_frames(org, route, "Cached greeting"))
    assert frames
    assert sum(frame.samples_per_channel for frame in frames) == 2400
    _audio_cache.clear()


@patch("app.services.infra.storage._optional_storage_client")
async def test_upload_greeting_uses_org_id_folder_and_hash(mock_client_fn):
    from app.services.infra.storage import upload_greeting_bytes_to_supabase

    org_id = uuid4()
    bucket = MagicMock()
    client = MagicMock()
    client.storage.from_.return_value = bucket
    mock_client_fn.return_value = client

    path = await upload_greeting_bytes_to_supabase(
        str(org_id), b"RIFF0000", content_type="audio/wav", content_hash="abc123"
    )
    assert path == f"emergency-audio/greetings/{org_id}/abc123.wav"
    bucket.upload.assert_called_once()
    call_kwargs = bucket.upload.call_args.kwargs
    assert call_kwargs["path"] == f"greetings/{org_id}/abc123.wav"


@patch("app.services.infra.storage._optional_storage_client")
async def test_delete_org_greetings_removes_old_and_legacy_preserving_keep(mock_client_fn):
    from app.services.infra.storage import delete_org_greetings_from_supabase

    org_id = uuid4()
    other_org = uuid4()
    bucket = MagicMock()
    client = MagicMock()
    client.storage.from_.return_value = bucket
    mock_client_fn.return_value = client

    def list_side_effect(prefix, options=None):
        if prefix == f"greetings/{org_id}":
            return [
                {"name": "oldhash.mp3", "id": "1"},
                {"name": "newhash.mp3", "id": "2"},
            ]
        if prefix == "greetings":
            return [
                {"name": str(org_id), "id": None},
                {"name": f"{org_id}_priya_legacy", "id": None},
                {"name": f"{other_org}_priya_keep", "id": None},
            ]
        if prefix == f"greetings/{org_id}_priya_legacy":
            return [{"name": "greeting.mp3", "id": "3"}]
        return []

    bucket.list.side_effect = list_side_effect
    deleted = await delete_org_greetings_from_supabase(
        str(org_id), keep_storage_path=f"emergency-audio/greetings/{org_id}/newhash.mp3"
    )
    assert deleted == 2
    removed_paths = bucket.remove.call_args.args[0]
    assert set(removed_paths) == {
        f"greetings/{org_id}/oldhash.mp3",
        f"greetings/{org_id}_priya_legacy/greeting.mp3",
    }


async def test_synthesize_and_publish_replaces_old_asset_and_cleans_temp(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.services.clinic.organization import _synthesize_and_publish_greeting

    org_id = uuid4()
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "service-key")
    cache_dir = tmp_path / "greetings"
    cache_dir.mkdir()
    stale_temp = cache_dir / f"{org_id}_oldhash.mp3"
    stale_temp.write_bytes(b"stale")

    org = SimpleNamespace(
        id=org_id,
        voice_settings={"settings_version": 2, "greeting_asset": {"status": "pending"}},
    )
    session = AsyncMock()
    session.get.return_value = org
    session_cm = MagicMock()
    session_cm.__aenter__ = AsyncMock(return_value=session)
    session_cm.__aexit__ = AsyncMock(return_value=False)

    route = resolve_speech_route("aura-asteria-en", "en")
    expected_hash = route.cache_key("Welcome to Sunrise Clinic")
    audio_bytes = b"ID3" + b"\0" * 150

    with (
        patch("app.core.database.AsyncSessionLocal", return_value=session_cm),
        patch("app.services.audio.tts.generate_voice_speech", new_callable=AsyncMock, return_value=audio_bytes),
        patch(
            "app.services.infra.storage.upload_greeting_bytes_to_supabase",
            new_callable=AsyncMock,
            return_value=f"emergency-audio/greetings/{org_id}/{expected_hash}.mp3",
        ) as mock_upload,
        patch(
            "app.services.infra.storage.delete_org_greetings_from_supabase",
            new_callable=AsyncMock,
            return_value=1,
        ) as mock_delete_old,
        patch("app.services.clinic.organization.redis_service.invalidate_clinic_config", new_callable=AsyncMock),
    ):
        await _synthesize_and_publish_greeting(
            org_id, 2, expected_hash, "aura-asteria-en", "Welcome to Sunrise Clinic", "en"
        )

    mock_upload.assert_awaited_once()
    assert org.voice_settings["greeting_asset"]["status"] == "ready"
    assert (
        org.voice_settings["greeting_asset"]["audio_url"] == f"emergency-audio/greetings/{org_id}/{expected_hash}.mp3"
    )
    mock_delete_old.assert_awaited_once_with(
        str(org_id), keep_storage_path=f"emergency-audio/greetings/{org_id}/{expected_hash}.mp3"
    )
    assert not stale_temp.exists()
    assert (cache_dir / f"{org_id}_{expected_hash}.mp3").exists()


async def test_ensure_organization_greeting_creates_for_signup_and_reuses_when_valid(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.services.clinic.organization import ensure_organization_greeting

    org_id = uuid4()
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "service-key")

    org = SimpleNamespace(
        id=org_id,
        name="Sunrise Clinic",
        voice_settings={
            "ai_voice_name": "priya",
            "ai_language_mode": "en_hi_bilingual",
            "ai_greeting_prompt": "Hello! Welcome to Sunrise Clinic. How can I help you today?",
        },
        ai_voice_name="priya",
        ai_greeting_prompt="Hello! Welcome to Sunrise Clinic. How can I help you today?",
        custom_greeting=None,
    )
    db = AsyncMock()
    db.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=org))
    audio_bytes = b"ID3" + b"\0" * 150
    expected_hash = resolve_speech_route("aura-asteria-en", "en").cache_key(org.ai_greeting_prompt)

    with (
        patch(
            "app.services.audio.tts.generate_voice_speech", new_callable=AsyncMock, return_value=audio_bytes
        ) as mock_tts,
        patch(
            "app.services.infra.storage.upload_greeting_bytes_to_supabase",
            new_callable=AsyncMock,
            return_value=f"emergency-audio/greetings/{org_id}/{expected_hash}.mp3",
        ),
        patch("app.services.infra.storage.delete_org_greetings_from_supabase", new_callable=AsyncMock, return_value=0),
        patch("app.services.clinic.organization.redis_service.invalidate_clinic_config", new_callable=AsyncMock),
    ):
        first = await ensure_organization_greeting(db, org_id)
        second = await ensure_organization_greeting(db, org_id)

    assert first["status"] == "ready"
    assert first["cached"] is False
    assert first["greeting_asset"]["audio_url"] == f"emergency-audio/greetings/{org_id}/{expected_hash}.mp3"
    assert second["status"] == "ready"
    assert second["cached"] is True
    assert mock_tts.await_count == 1


async def test_delete_organization_service_cleans_greetings():
    from app.services.clinic.organization import delete_organization_service

    org_id = uuid4()
    org = SimpleNamespace(id=org_id)
    db = AsyncMock()
    db.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=org))

    with (
        patch("app.services.clinic.organization._delete_org_greetings_safely", new_callable=AsyncMock) as mock_clean,
        patch("app.services.clinic.organization.redis_service.invalidate_clinic_config", new_callable=AsyncMock),
    ):
        res = await delete_organization_service(db, org_id)

    assert res["status"] == "success"
    db.delete.assert_awaited_once_with(org)
    db.commit.assert_awaited_once()
    mock_clean.assert_awaited_once_with(org_id)
