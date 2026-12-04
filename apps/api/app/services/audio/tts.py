import logging
import re
from collections.abc import AsyncGenerator

import httpx

from app.services.audio.voice_configuration import LANGUAGES

logger = logging.getLogger(__name__)


def clean_speech_text_for_tts(text: str) -> str:
    cleaned = re.sub(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):\d{2}", r"\4:\5", text)
    cleaned = re.sub(r"(\d{2}):(\d{2}):\d{2}", r"\1:\2", cleaned)
    cleaned = cleaned.replace("Done!", "Great!").replace("done!", "great!")
    return cleaned.strip()


async def _synthesize_deepgram_audio(
    clean_text: str,
    model_id: str,
    api_key: str,
    *,
    tags: list[str] | None = None,
    telemetry=None,
) -> bytes | None:
    base = (
        f"https://api.deepgram.com/v2/speak?model={model_id}"
        if model_id.startswith("flux-")
        else f"https://api.deepgram.com/v1/speak?model={model_id}"
    )
    resolved_tags = tags if tags is not None else ["call:none", "feature:tts_preview"]
    tag_qs = "".join(f"&tag={t}" for t in resolved_tags if t)
    url = f"{base}{tag_qs}"
    headers = {
        "Authorization": f"Token {api_key.strip()}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(url, headers=headers, json={"text": clean_text})
            dg_req_id = res.headers.get("dg-request-id")
            if telemetry is not None and dg_req_id:
                telemetry.record_deepgram_request(dg_req_id, "tts", model_id)
            if res.status_code == 200 and len(res.content) > 100:
                return res.content
            if res.status_code == 429:
                logger.warning("Deepgram TTS rate limited model=%s", model_id)
            elif res.status_code != 200:
                logger.warning("Deepgram TTS non-200 status=%s model=%s", res.status_code, model_id)
    except Exception as exc:
        logger.warning("Deepgram TTS request failed model=%s error=%s", model_id, exc)
    return None


_tts_cache: dict[str, bytes] = {}
_TTS_CACHE_LIMIT = 256


def _cache_speech(cache_key: str, audio_bytes: bytes) -> None:
    _tts_cache.pop(cache_key, None)
    _tts_cache[cache_key] = audio_bytes
    while len(_tts_cache) > _TTS_CACHE_LIMIT:
        _tts_cache.pop(next(iter(_tts_cache)))


SUPPORTED_VOICE_CATALOG = [
    {
        "id": "aura-asteria-en",
        "name": "Asteria",
        "provider": "deepgram",
        "model": "aura",
        "gender": "female",
        "accent": "US English",
        "description": "Clear, professional, and conversational tone ideal for healthcare reception.",
        "sample_phrase": "Hello! Welcome to {clinic_name}. How can I help you today?",
    },
]

VOICE_ALIASES = {
    "sarvam-aditya-hi": "flux-ajay-hi",
    "sarvam_aditya": "flux-ajay-hi",
    "sarvam-aditya": "flux-ajay-hi",
    "aditya": "flux-ajay-hi",
    "sarvam-shreya-hi": "flux-anjali-hi",
    "sarvam_shreya": "flux-anjali-hi",
    "sarvam-shreya": "flux-anjali-hi",
    "shreya": "flux-anjali-hi",
    "sarvam-aparna-flash": "flux-anjali-hi",
    "sarvam-shreya-flash": "flux-anjali-hi",
    "flux-arjun-hi": "flux-anjali-hi",
    "flux-divya-hi": "flux-anjali-hi",
    "flux-jyoti-hi": "flux-anjali-hi",
    "flux-nikhil-hi": "flux-anjali-hi",
    "flux-pallavi-hi": "flux-anjali-hi",
    "flux-prachi-hi": "flux-anjali-hi",
    "flux-rahul-hi": "flux-anjali-hi",
    "flux-rajesh-hi": "flux-anjali-hi",
    "flux-ritu-hi": "flux-anjali-hi",
    "flux-shreya-hi": "flux-anjali-hi",
    "flux-sunita-hi": "flux-anjali-hi",
    "flux-vikram-hi": "flux-anjali-hi",
    "flux-pavan-te": "flux-sravani-te",
    "flux-ravi-te": "flux-sravani-te",
    "flux-gokul-ta": "flux-kavya-ta",
    "flux-sowmya-ta": "flux-kavya-ta",
    "flux-vinoth-ta": "flux-kavya-ta",
    "flux-ishrat-bn": "flux-afsana-bn",
    "flux-mamun-bn": "flux-afsana-bn",
    "flux-sabbir-bn": "flux-afsana-bn",
    "flux-shuvo-bn": "flux-afsana-bn",
    "flux-sumaiya-bn": "flux-afsana-bn",
    "flux-hetal-gu": "flux-bhavna-gu",
    "flux-jignesh-gu": "flux-bhavna-gu",
    "flux-pratik-mr": "flux-pooja-mr",
    "flux-sneha-mr": "flux-pooja-mr",
    "flux-naveen-en": "flux-priya-en",
    "flux-meena-en": "flux-priya-en",
    "aura-luna-en": "aura-asteria-en",
    "aura-athena-en": "aura-asteria-en",
    "aura-arcas-en": "aura-asteria-en",
    "aura-zeus-en": "aura-asteria-en",
    "aura-stella-en": "aura-asteria-en",
    "aura-helios-en": "aura-asteria-en",
    "elevenlabs-sarah": "aura-asteria-en",
    "deepgram-asteria": "aura-asteria-en",
    "deepgram-luna": "aura-asteria-en",
    "deepgram-orion": "aura-asteria-en",
    "deepgram-arcas": "aura-asteria-en",
    "priya": "aura-asteria-en",
    "aria": "aura-asteria-en",
    "gemini-aoede": "aura-asteria-en",
    "meena": "aura-asteria-en",
    "kavya": "aura-asteria-en",
    "gemini-kore": "aura-asteria-en",
    "rohan": "aura-asteria-en",
    "naveen": "aura-asteria-en",
    "gemini-puck": "aura-asteria-en",
    "zeus": "aura-asteria-en",
    "stella": "aura-asteria-en",
    "helios": "aura-asteria-en",
}

SUPPORTED_VOICE_IDS = {item["id"] for item in SUPPORTED_VOICE_CATALOG}
for _voice in SUPPORTED_VOICE_CATALOG:
    _voice["languages"] = ["en"]
    _voice["synthesis_model"] = _voice["id"]
    _voice["speaker"] = _voice["id"]

_DEEPGRAM_FLUX_VOICES = [
    ("Priya", "flux-priya-en", "female", "Indian English", "en", False),
    ("Anjali", "flux-anjali-hi", "female", "Hindi", "hi", False),
    ("Ajay", "flux-ajay-hi", "male", "Hindi", "hi", False),
    ("Sravani", "flux-sravani-te", "female", "Telugu", "te", True),
    ("Kavya", "flux-kavya-ta", "female", "Tamil", "ta", True),
    ("Manjunath", "flux-manjunath-kn", "male", "Kannada", "kn", True),
    ("Pooja", "flux-pooja-mr", "female", "Marathi", "mr", True),
    ("Afsana", "flux-afsana-bn", "female", "Bengali", "bn", True),
    ("Bhavna", "flux-bhavna-gu", "female", "Gujarati", "gu", True),
]


SUPPORTED_VOICE_CATALOG.extend(
    [
        {
            "id": model,
            "name": name,
            "provider": "deepgram",
            "model": "flux",
            "synthesis_model": model,
            "speaker": model,
            "languages": [language],
            "gender": gender,
            "accent": accent,
            "sample_phrase": LANGUAGES.get(language, LANGUAGES["en"])["greeting"],
            "description": (
                f"Native {accent} Flux voice · Early Access"
                if early_access
                else f"Native {accent} Flux conversational voice"
            ),
        }
        for name, model, gender, accent, language, early_access in _DEEPGRAM_FLUX_VOICES
    ]
)
SUPPORTED_VOICE_IDS.update(item["id"] for item in SUPPORTED_VOICE_CATALOG)


def resolve_voice(voice_id, strict: bool = False):
    value = (voice_id or "aura-asteria-en").lower().strip()
    resolved = VOICE_ALIASES.get(value, value)
    if resolved in SUPPORTED_VOICE_IDS:
        return resolved
    if strict:
        raise ValueError(f"Unsupported voice ID: {voice_id}")
    return "aura-asteria-en"


async def generate_voice_speech(
    text: str,
    voice_id=None,
    output_format="mp3_44100_128",
    language: str | None = None,
    reserve_preview: bool = True,
) -> bytes:
    from app.core.config import settings
    from app.services.infra.redis_cache import distributed_redis
    from app.services.voice.providers.budget import reserve_budget

    clean_text = clean_speech_text_for_tts(text)
    if not 1 <= len(clean_text) <= 400:
        raise ValueError("Voice previews must contain 1 to 400 characters")
    from app.services.audio.voice_configuration import resolve_speech_route

    route = resolve_speech_route(voice_id, language)
    voice = route.voice_id
    cache_key = route.cache_key(clean_text)
    if cache_key in _tts_cache:
        return _tts_cache[cache_key]
    cached_redis = await distributed_redis.get_tts_preview(route.language, voice, clean_text)
    if cached_redis:
        _cache_speech(cache_key, cached_redis)
        return cached_redis
    await reserve_budget("voice-tts-characters", len(clean_text), daily_units=settings.VOICE_TTS_DAILY_CHARACTERS)
    if reserve_preview:
        await reserve_budget("deepgram-preview", len(clean_text), rpm=settings.VOICE_PREVIEW_RPM)
    audio = await _synthesize_deepgram_audio(clean_text, route.model, settings.DEEPGRAM_API_KEY)
    if not audio:
        raise RuntimeError("Voice preview unavailable")
    _cache_speech(cache_key, audio)
    await distributed_redis.set_tts_preview(route.language, voice, clean_text, audio)
    return audio


async def generate_voice_speech_stream(
    sentence_generator: AsyncGenerator[str, None], voice_id: str | None = None
) -> AsyncGenerator[bytes, None]:
    async for sentence in sentence_generator:
        if sentence and sentence.strip():
            audio_bytes = await generate_voice_speech(sentence, voice_id=voice_id)
            if audio_bytes:
                yield audio_bytes


async def semantic_text_chunker(
    text_token_generator: AsyncGenerator[str, None], max_words: int = 12
) -> AsyncGenerator[str, None]:
    buffer = ""
    delimiters = {".", ",", ";", "?", "!", "\n", "-"}

    async for token in text_token_generator:
        buffer += token
        words = buffer.strip().split()

        has_delimiter = any(d in token for d in delimiters)
        if (has_delimiter and len(words) >= 3) or len(words) >= max_words:
            yield buffer.strip()
            buffer = ""

    if buffer.strip():
        yield buffer.strip()
