from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.api.v1.org.organization import OrgSettingsUpdate
from app.models.organization import Organization
from app.services.audio.tts import SUPPORTED_VOICE_CATALOG, resolve_voice
from app.services.clinic.organization import update_organization_settings
from app.services.voice.session.prompts import build_system_prompt, get_system_prompt


def test_organization_model_columns():
    org = Organization(
        id=uuid4(),
        name="Apex Clinic",
        voice_settings={"ai_voice_name": "alloy", "ai_language_mode": "en_hi_bilingual"},
        timezone="Asia/Kolkata",
        country_code="IN",
        currency_code="INR",
    )
    assert org.name == "Apex Clinic"
    assert org.voice_settings["ai_voice_name"] == "alloy"
    assert org.timezone == "Asia/Kolkata"


def test_pydantic_org_settings_update():
    update_payload = OrgSettingsUpdate(
        name="Apex Doctor Clinic",
        voice_settings={"ai_voice_name": "nova"},
        consultation_fee=500.0,
    )
    assert update_payload.name == "Apex Doctor Clinic"
    assert update_payload.voice_settings["ai_voice_name"] == "nova"
    assert update_payload.consultation_fee == 500.0


def test_get_system_prompt_custom_greeting():
    custom_text = "Good morning! Dr. Mehta's office. How can I assist you today?"
    prompt = get_system_prompt(
        clinic_name="Mehta Clinic",
        tz_name="Asia/Kolkata",
        custom_greeting=custom_text,
    )
    assert custom_text in prompt
    assert f'ALWAYS greet neutrally using your opening script: "{custom_text}"' in prompt


def test_get_system_prompt_default_fallback():
    prompt = get_system_prompt(
        clinic_name="City Hospital",
        tz_name="Asia/Kolkata",
        custom_greeting=None,
    )
    assert (
        'ALWAYS greet neutrally: "Hello! Thank you for calling City Hospital. How can I assist you today?".' in prompt
    )


def test_get_system_prompt_preserves_hinglish_register_guidance():
    prompt = get_system_prompt(clinic_name="Apex Care", tz_name="Asia/Kolkata", language="hi")
    assert "code-mixing" in prompt
    assert "native script" in prompt


@pytest.mark.asyncio
async def test_build_system_prompt_integration():
    mock_cursor = MagicMock()
    mock_cursor.fetchall.return_value = []
    mock_db = AsyncMock()
    mock_db.execute.return_value = mock_cursor

    custom_text = "Hello! Sharma Orthopedics. Are you calling to book a consultation?"
    prompt = await build_system_prompt(
        db=mock_db,
        org_id=uuid4(),
        clinic_name="Sharma Orthopedics",
        tz_name="Asia/Kolkata",
        caller_name="Priya",
        caller_phone="+919876543210",
        closure_notice=None,
        available_dispatchers=1,
        custom_greeting=custom_text,
    )
    assert custom_text in prompt
    assert "CLINIC VOICE RECEPTIONIST & APPOINTMENT PROTOCOL" in prompt


def test_greeting_resolution_hierarchy():
    org_mock = MagicMock()
    org_mock.name = "Apollo Clinic"
    org_mock.ai_greeting_prompt = "Custom AI greeting from doctor settings."
    org_mock.custom_greeting = "Legacy greeting."

    greeting = (
        getattr(org_mock, "ai_greeting_prompt", None)
        or getattr(org_mock, "custom_greeting", None)
        or f"Hello! Thank you for calling {org_mock.name}. How can I assist you today?"
    ).strip()
    assert greeting == "Custom AI greeting from doctor settings."

    org_mock.ai_greeting_prompt = None
    greeting_fallback_legacy = (
        getattr(org_mock, "ai_greeting_prompt", None)
        or getattr(org_mock, "custom_greeting", None)
        or f"Hello! Thank you for calling {org_mock.name}. How can I assist you today?"
    ).strip()
    assert greeting_fallback_legacy == "Legacy greeting."

    org_mock.custom_greeting = None
    greeting_default = (
        getattr(org_mock, "ai_greeting_prompt", None)
        or getattr(org_mock, "custom_greeting", None)
        or f"Hello! Thank you for calling {org_mock.name}. How can I assist you today?"
    ).strip()
    assert greeting_default == "Hello! Thank you for calling Apollo Clinic. How can I assist you today?"


@pytest.mark.asyncio
async def test_voice_preview_endpoint():
    from app.api.v1.org.organization import VoicePreviewRequest, preview_voice_greeting

    req = VoicePreviewRequest(
        text="Hello! Thank you for calling Dr. Roy's clinic.",
        voice_id="priya",
    )
    store = {}

    async def get_preview(lang, voice, text):
        return store.get((lang, voice, text))

    async def set_preview(lang, voice, text, audio, ttl=1800):
        store[(lang, voice, text)] = audio

    with (
        patch("app.services.audio.tts.generate_voice_speech", new_callable=AsyncMock) as mock_tts,
        patch("app.services.infra.redis_cache.distributed_redis.get_tts_preview", side_effect=get_preview),
        patch("app.services.infra.redis_cache.distributed_redis.set_tts_preview", side_effect=set_preview),
    ):
        mock_tts.return_value = b"MOCK_MP3_AUDIO_STREAM_BYTES"
        res = await preview_voice_greeting(req)
        assert res.media_type == "audio/mpeg"
        assert res.body == b"MOCK_MP3_AUDIO_STREAM_BYTES"
        mock_tts.assert_called_once_with(
            "Hello! Thank you for calling Dr. Roy's clinic.",
            voice_id="aura-asteria-en",
            language="en",
        )

        res2 = await preview_voice_greeting(req)
        assert res2.media_type == "audio/mpeg"
        assert res2.body == b"MOCK_MP3_AUDIO_STREAM_BYTES"
        assert mock_tts.call_count == 1


def test_voice_catalog_lists_supported_deepgram_voices():
    assert len(SUPPORTED_VOICE_CATALOG) >= 5
    ids = {item["id"] for item in SUPPORTED_VOICE_CATALOG}
    assert "aura-asteria-en" in ids
    assert "flux-priya-en" in ids
    assert "flux-anjali-hi" in ids
    assert "flux-ajay-hi" in ids
    assert "flux-sravani-te" in ids
    assert "flux-kavya-ta" in ids
    assert "flux-manjunath-kn" in ids
    assert "flux-pooja-mr" in ids
    assert "flux-afsana-bn" in ids
    assert "flux-bhavna-gu" in ids
    for voice in SUPPORTED_VOICE_CATALOG:
        assert voice["provider"] == "deepgram"


def test_resolve_voice_maps_aliases_and_rejects_unsupported():
    assert resolve_voice("priya") == "aura-asteria-en"
    assert resolve_voice("gemini-aoede") == "aura-asteria-en"
    assert resolve_voice("gemini-kore") == "aura-asteria-en"
    assert resolve_voice("rohan") == "aura-asteria-en"
    assert resolve_voice("meena") == "aura-asteria-en"
    assert resolve_voice("aura-zeus-en") == "aura-asteria-en"
    assert resolve_voice("flux-anjali-hi") == "flux-anjali-hi"
    assert resolve_voice("flux-ajay-hi") == "flux-ajay-hi"
    assert resolve_voice("sarvam-aditya-hi") == "flux-ajay-hi"
    assert resolve_voice("sarvam-shreya-hi") == "flux-anjali-hi"
    assert resolve_voice("flux-pavan-te") == "flux-sravani-te"

    with pytest.raises(ValueError):
        resolve_voice("fake-voice-id", strict=True)


@pytest.mark.asyncio
async def test_update_organization_settings_voice():
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="City Health",
        voice_settings={"ai_voice_name": "flux-anjali-hi"},
        timezone="Asia/Kolkata",
        currency_code="INR",
        country_code="IN",
    )
    db = AsyncMock()
    db.get.return_value = org

    updated = await update_organization_settings(
        db,
        org_id,
        {
            "name": "Updated Health",
            "voice_settings": {"ai_voice_name": "flux-sravani-te", "ai_language_mode": "te"},
            "consultation_fee": 600.0,
        },
    )

    assert updated.name == "Updated Health"
    assert updated.voice_settings["ai_voice_name"] == "flux-sravani-te"
    assert updated.consultation_fee == 600.0
    assert db.commit.called
