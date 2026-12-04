import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

GREETING_TEMPLATE_VERSION = 3

LANGUAGES = {
    "en": {
        "name": "English",
        "native_name": "English",
        "stt_provider": "deepgram",
        "stt_language": "en-IN",
        "tts_language": "en-IN",
        "greeting": "Hello! Welcome to {clinic_name}. How can I help you today?",
        "greeting_presets": [
            {"label": "Friendly", "text": "Hello! Welcome to {clinic_name}. How can I help you today?"},
            {"label": "Professional", "text": "Thank you for calling {clinic_name}. How may I assist you today?"},
            {"label": "Brief", "text": "Hello, you have reached {clinic_name}. How can I help?"},
        ],
    },
    "hi": {
        "name": "Hindi",
        "native_name": "हिन्दी",
        "stt_provider": "deepgram",
        "stt_language": "hi",
        "tts_language": "hi-IN",
        "greeting": "नमस्ते! {clinic_name} में आपका स्वागत है। मैं आपकी क्या सहायता करूँ?",
        "greeting_presets": [
            {"label": "दोस्ताना", "text": "नमस्ते! {clinic_name} में आपका स्वागत है। मैं आपकी क्या सहायता करूँ?"},
            {"label": "पेशेवर", "text": "{clinic_name} में कॉल करने के लिए धन्यवाद। मैं आपकी कैसे सहायता करूँ?"},
            {"label": "संक्षिप्त", "text": "नमस्ते, आपने {clinic_name} में कॉल किया है। बताइए, मैं कैसे मदद करूँ?"},
        ],
    },
    "mr": {
        "name": "Marathi",
        "native_name": "मराठी",
        "stt_provider": "deepgram",
        "stt_language": "mr",
        "tts_language": "mr-IN",
        "greeting": "नमस्कार! {clinic_name} मध्ये आपले स्वागत आहे. मी आपली कशी मदत करू?",
        "greeting_presets": [
            {"label": "आपुलकीचे", "text": "नमस्कार! {clinic_name} मध्ये आपले स्वागत आहे. मी आपली कशी मदत करू?"},
            {"label": "व्यावसायिक", "text": "{clinic_name} येथे फोन केल्याबद्दल धन्यवाद. मी आपल्याला कशी मदत करू?"},
            {"label": "संक्षिप्त", "text": "नमस्कार, आपण {clinic_name} येथे फोन केला आहे. मी काय मदत करू?"},
        ],
    },
    "bn": {
        "name": "Bengali",
        "native_name": "বাংলা",
        "stt_provider": "deepgram",
        "stt_language": "bn",
        "tts_language": "bn-IN",
        "greeting": "নমস্কার! {clinic_name}-এ আপনাকে স্বাগতম। আমি কীভাবে সাহায্য করতে পারি?",
        "greeting_presets": [
            {"label": "বন্ধুত্বপূর্ণ", "text": "নমস্কার! {clinic_name}-এ আপনাকে স্বাগতম। আমি কীভাবে সাহায্য করতে পারি?"},
            {"label": "পেশাদার", "text": "{clinic_name}-এ ফোন করার জন্য ধন্যবাদ। আমি কীভাবে আপনাকে সহায়তা করতে পারি?"},
            {"label": "সংক্ষিপ্ত", "text": "নমস্কার, আপনি {clinic_name}-এ ফোন করেছেন। কীভাবে সাহায্য করব?"},
        ],
    },
    "ta": {
        "name": "Tamil",
        "native_name": "தமிழ்",
        "stt_provider": "deepgram",
        "stt_language": "ta",
        "tts_language": "ta-IN",
        "greeting": "வணக்கம்! {clinic_name}-க்கு உங்களை வரவேற்கிறோம். நான் உங்களுக்கு எப்படி உதவலாம்?",
        "greeting_presets": [
            {"label": "நட்பான", "text": "வணக்கம்! {clinic_name}-க்கு உங்களை வரவேற்கிறோம். நான் உங்களுக்கு எப்படி உதவலாம்?"},
            {"label": "தொழில்முறை", "text": "{clinic_name}-ஐ அழைத்ததற்கு நன்றி. நான் எவ்வாறு உதவலாம்?"},
            {"label": "சுருக்கமான", "text": "வணக்கம், இது {clinic_name}. உங்களுக்கு எப்படி உதவலாம்?"},
        ],
    },
    "te": {
        "name": "Telugu",
        "native_name": "తెలుగు",
        "stt_provider": "deepgram",
        "stt_language": "te",
        "tts_language": "te-IN",
        "greeting": "నమస్కారం! {clinic_name}కు స్వాగతం. నేను మీకు ఎలా సహాయం చేయగలను?",
        "greeting_presets": [
            {"label": "స్నేహపూర్వక", "text": "నమస్కారం! {clinic_name}కు స్వాగతం. నేను మీకు ఎలా సహాయం చేయగలను?"},
            {"label": "వృత్తిపరమైన", "text": "{clinic_name}కు కాల్ చేసినందుకు ధన్యవాదాలు. నేను మీకు ఎలా సహాయం చేయగలను?"},
            {"label": "సంక్షిప్తం", "text": "నమస్కారం, ఇది {clinic_name}. మీకు ఎలా సహాయం చేయగలను?"},
        ],
    },
    "kn": {
        "name": "Kannada",
        "native_name": "ಕನ್ನಡ",
        "stt_provider": "deepgram",
        "stt_language": "kn",
        "tts_language": "kn-IN",
        "greeting": "ನಮಸ್ಕಾರ! {clinic_name}ಗೆ ಸ್ವಾಗತ. ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?",
        "greeting_presets": [
            {"label": "ಸ್ನೇಹಪರ", "text": "ನಮಸ್ಕಾರ! {clinic_name}ಗೆ ಸ್ವಾಗತ. ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?"},
            {"label": "ವೃತ್ತಿಪರ", "text": "{clinic_name}ಗೆ ಕರೆ ಮಾಡಿದ್ದಕ್ಕಾಗಿ ಧನ್ಯವಾದಗಳು. ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?"},
            {"label": "ಸಂಕ್ಷಿಪ್ತ", "text": "ನಮಸ್ಕಾರ, ಇದು {clinic_name}. ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?"},
        ],
    },
    "gu": {
        "name": "Gujarati",
        "native_name": "ગુજરાતી",
        "stt_provider": "deepgram",
        "stt_language": "gu",
        "tts_language": "gu-IN",
        "greeting": "નમસ્તે! {clinic_name}માં આપનું સ્વાગત છે. હું આપને કેવી રીતે મદદ કરી શકું?",
        "greeting_presets": [
            {"label": "મૈત્રીપૂર્ણ", "text": "નમસ્તે! {clinic_name}માં આપનું સ્વાગત છે. હું આપને કેવી રીતે મદદ કરી શકું?"},
            {"label": "વ્યાવસાયિક", "text": "{clinic_name}માં ફોન કરવા બદલ આભાર. હું આપને કેવી રીતે મદદ કરી શકું?"},
            {"label": "ટૂંકું", "text": "નમસ્તે, તમે {clinic_name}માં ફોન કર્યો છે. હું કેવી રીતે મદદ કરું?"},
        ],
    },
}

PRIMARY_LANGUAGE_OPTIONS = ("en", "hi", "bn", "gu", "kn", "mr", "ta", "te")
DEEPGRAM_VOICE_LANGUAGES = frozenset(PRIMARY_LANGUAGE_OPTIONS)
FALLBACK_LANGUAGES = ("en", "hi")
EARLY_ACCESS_SPOKEN_LANGUAGES = frozenset({"bn", "gu", "kn", "mr", "ta", "te"})
ROUTING_MODE = "primary_fallback"


def normalize_fallback_languages(
    primary_language: str,
    fallback_languages: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    source = list(fallback_languages) if fallback_languages else list(FALLBACK_LANGUAGES)
    normalized: list[str] = []
    for item in source:
        code = (item or "").strip().lower().split("-")[0]
        if code in FALLBACK_LANGUAGES and code != primary_language and code not in normalized:
            normalized.append(code)
    for default_code in FALLBACK_LANGUAGES:
        if default_code != primary_language and default_code not in normalized:
            normalized.append(default_code)
    return normalized[:2]


class VoiceConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = "en"
    fallback_languages: list[str] = Field(default_factory=lambda: list(FALLBACK_LANGUAGES))
    routing_mode: Literal["primary_fallback", "monolingual", "en_hi_bilingual"] = ROUTING_MODE
    greeting_template_version: int = GREETING_TEMPLATE_VERSION
    greetings: dict[str, str] = Field(default_factory=dict)
    fallback_voice_id: str | None = None

    @field_validator("routing_mode", mode="before")
    @classmethod
    def _map_legacy_routing_mode(cls, value):
        return ROUTING_MODE if value == "region_primary_fallback" else value


@dataclass(frozen=True)
class SpeechRoute:
    voice_id: str
    provider: str
    model: str
    speaker: str
    language: str
    provider_language: str

    def cache_key(self, text: str) -> str:
        return hashlib.sha256(
            json.dumps(
                [self.provider, self.model, self.speaker, self.language, self.provider_language, text.strip()],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()


@dataclass(frozen=True)
class VoiceProfileRoute:
    """The concrete voice used for one language by a selected receptionist profile."""

    profile_id: str
    selected_voice_id: str
    language: str
    speech_route: SpeechRoute
    is_selected_voice: bool


VOICE_PROFILE_LANGUAGE_VOICES = {
    "female": {
        "en": "flux-priya-en",
        "hi": "flux-anjali-hi",
        "bn": "flux-afsana-bn",
        "gu": "flux-bhavna-gu",
        "kn": "flux-manjunath-kn",
        "mr": "flux-pooja-mr",
        "ta": "flux-kavya-ta",
        "te": "flux-sravani-te",
    },
    "male": {
        "en": "flux-priya-en",
        "hi": "flux-ajay-hi",
        "bn": "flux-afsana-bn",
        "gu": "flux-bhavna-gu",
        "kn": "flux-manjunath-kn",
        "mr": "flux-pooja-mr",
        "ta": "flux-kavya-ta",
        "te": "flux-sravani-te",
    },
}


def resolve_speech_route(voice_id: str | None, language: str | None = None) -> SpeechRoute:
    from app.services.audio.tts import SUPPORTED_VOICE_CATALOG, resolve_voice

    voice = resolve_voice(voice_id, strict=True)
    entry = next(item for item in SUPPORTED_VOICE_CATALOG if item["id"] == voice)
    language = language or entry["languages"][0]
    if language not in LANGUAGES or language not in entry["languages"]:
        raise ValueError(f"{entry['name']} does not support the selected conversation language")
    return SpeechRoute(voice, entry["provider"], entry["synthesis_model"], entry["speaker"], language, language)


def voice_profile_for(voice_id: str | None) -> str:
    from app.services.audio.tts import SUPPORTED_VOICE_CATALOG, resolve_voice

    voice = resolve_voice(voice_id)
    entry = next((item for item in SUPPORTED_VOICE_CATALOG if item["id"] == voice), None)
    if entry:
        return "female" if entry.get("gender") == "female" else "male"
    return "female"


def resolve_profile_speech_route(voice_id: str | None, language: str) -> VoiceProfileRoute:
    from app.services.audio.tts import resolve_voice

    if language not in DEEPGRAM_VOICE_LANGUAGES:
        raise ValueError(f"Language '{language}' does not have a supported voice route")
    selected_voice = resolve_voice(voice_id)
    try:
        selected_route = resolve_speech_route(selected_voice, language)
        return VoiceProfileRoute(
            profile_id=voice_profile_for(selected_voice),
            selected_voice_id=selected_voice,
            language=language,
            speech_route=selected_route,
            is_selected_voice=True,
        )
    except ValueError:
        profile_id = voice_profile_for(selected_voice)
        fallback_voice = VOICE_PROFILE_LANGUAGE_VOICES[profile_id].get(language)
        if not fallback_voice:
            fallback_voice = VOICE_PROFILE_LANGUAGE_VOICES[profile_id].get("en", "flux-priya-en")
        target_lang = fallback_voice.split("-")[-1] if fallback_voice.startswith("flux-") else "en"
        return VoiceProfileRoute(
            profile_id=profile_id,
            selected_voice_id=selected_voice,
            language=language,
            speech_route=resolve_speech_route(fallback_voice, target_lang),
            is_selected_voice=False,
        )


def validate_voice_configuration(voice_id: str, config: VoiceConfiguration, clinic_name: str = "") -> SpeechRoute:
    route = resolve_profile_speech_route(voice_id, config.language).speech_route
    config.fallback_languages = normalize_fallback_languages(config.language, config.fallback_languages)
    if config.fallback_voice_id:
        backup = resolve_speech_route(config.fallback_voice_id, config.language)
        if backup.voice_id == route.voice_id:
            raise ValueError("Choose a different backup voice")
    for language, text in config.greetings.items():
        if language not in LANGUAGES:
            raise ValueError("Unsupported greeting language")
        if len(render_greeting(text, clinic_name)) > 400:
            raise ValueError("Greetings must be at most 400 characters after inserting the clinic name")
    return route


def render_greeting(text: str, clinic_name: str) -> str:
    return text.replace("{{clinic_name}}", clinic_name).replace("{clinic_name}", clinic_name).strip()


def configuration_for_org(org) -> VoiceConfiguration:
    stored = (org.voice_settings or {}).get("voice_configuration")
    if stored:
        payload = dict(stored)
        language = (payload.get("language") or "en").strip().lower()
        if language not in PRIMARY_LANGUAGE_OPTIONS:
            language = "en"
        mode = (org.voice_settings or {}).get("ai_language_mode") or (org.voice_settings or {}).get("language_mode")
        payload.setdefault("routing_mode", "monolingual" if mode == "monolingual" else ROUTING_MODE)
        payload["language"] = language
        payload["fallback_languages"] = normalize_fallback_languages(language, payload.get("fallback_languages"))
        config = VoiceConfiguration.model_validate(payload)
        if config.fallback_voice_id:
            from app.services.audio.tts import resolve_voice

            try:
                resolve_voice(config.fallback_voice_id, strict=True)
            except ValueError:
                config = config.model_copy(update={"fallback_voice_id": None})
        return config
    from app.services.audio.tts import resolve_voice

    voice = resolve_voice((org.voice_settings or {}).get("voice") or (org.voice_settings or {}).get("ai_voice_name"))
    mode = (org.voice_settings or {}).get("ai_language_mode") or (org.voice_settings or {}).get("language_mode")
    language = "hi" if (mode == "hi" or voice.endswith("-hi")) else "en"
    text = (org.voice_settings or {}).get("greeting") or LANGUAGES[language]["greeting"]
    return VoiceConfiguration(
        language=language,
        fallback_languages=normalize_fallback_languages(language),
        routing_mode="monolingual" if mode == "monolingual" else ROUTING_MODE,
        greetings={language: text},
    )


def greeting_for_org(org, config: VoiceConfiguration) -> str:
    text = config.greetings.get(config.language) or LANGUAGES[config.language]["greeting"]
    return render_greeting(text, org.name)


def build_live_tts(route: SpeechRoute):
    from livekit.plugins import deepgram

    from app.core.config import settings

    if route.model.startswith("flux-"):
        return deepgram.TTSv2(model=route.model, api_key=settings.DEEPGRAM_API_KEY)
    return deepgram.TTS(model=route.model, api_key=settings.DEEPGRAM_API_KEY)


def provider_available(provider: str) -> bool:
    from app.core.config import settings

    return provider == "deepgram" and bool(settings.DEEPGRAM_API_KEY)
