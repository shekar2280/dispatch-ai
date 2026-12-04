from app.core.config import settings
from app.services.voice.providers.router import ProviderRoute


def gemini_thinking_level(model: str) -> str:
    level = (settings.VOICE_GEMINI_THINKING_LEVEL or "").strip().lower()
    if not level or model.lower().startswith(("gemini-1", "gemini-2")):
        return ""
    return level


def build_gemini_llm(model: str | None = None, api_key: str | None = None):
    from livekit.plugins import google

    model_name = model or settings.GEMINI_MODEL
    kwargs = {
        "model": model_name,
        "api_key": api_key or settings.GEMINI_API_KEY,
        "temperature": 0.3,
        "max_output_tokens": settings.VOICE_LLM_MAX_OUTPUT_TOKENS,
    }
    level = gemini_thinking_level(model_name)
    if level:
        kwargs["thinking_config"] = {"thinking_level": level}
    return google.LLM(**kwargs)


def build_groq_llm(model: str | None = None, api_key: str | None = None):
    from livekit.plugins import groq

    model_name = model or settings.GROQ_MODEL
    kwargs = {
        "model": model_name,
        "api_key": api_key or settings.GROQ_API_KEY,
        "temperature": 0.3,
        "max_completion_tokens": settings.VOICE_GROQ_MAX_COMPLETION_TOKENS,
        "parallel_tool_calls": False,
        "max_retries": 0,
    }
    if "gpt-oss" in model_name or "o1" in model_name:
        kwargs["reasoning_effort"] = settings.VOICE_GROQ_REASONING_EFFORT
    return groq.LLM(**kwargs)


def build_llm_for_route(route: ProviderRoute):
    if route.provider == "groq":
        return build_groq_llm(route.model, route.api_key)
    return build_gemini_llm(route.model, route.api_key)
