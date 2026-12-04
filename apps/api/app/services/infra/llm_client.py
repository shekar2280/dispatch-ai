import json
import logging
import re
from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
REQUEST_TIMEOUT_SECONDS = 4.0


def background_routes() -> list[tuple[str, str]]:
    routes: list[tuple[str, str]] = []
    if settings.GROQ_API_KEY:
        routes.append(("groq", settings.GROQ_MODEL))
    if settings.GEMINI_API_KEY:
        routes += [("gemini", model) for model in settings.voice_gemini_models]
    return routes


def _gemini_payload(model: str, system_prompt: str, messages: list[dict], temperature: float, max_tokens: int) -> dict:
    from app.services.voice.providers.llm_factory import gemini_thinking_level

    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages
    ]
    config: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
        "response_mime_type": "application/json",
    }
    level = gemini_thinking_level(model)
    if level:
        config["thinkingConfig"] = {"thinkingLevel": level}
    return {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": config,
    }


def _gemini_text(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", []) or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def _groq_payload(model: str, system_prompt: str, messages: list[dict], temperature: float, max_tokens: int) -> dict:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    if "gpt-oss" in model:
        payload["reasoning_effort"] = settings.VOICE_GROQ_REASONING_EFFORT
    return payload


async def _call_route(
    client: httpx.AsyncClient,
    provider: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
    temperature: float,
    max_tokens: int,
) -> str | None:
    from app.services.voice.providers.budget import reserve_llm, settle_llm
    from app.services.voice.providers.circuit_breaker import circuit_breaker
    from app.services.voice.providers.router import route_key

    key = route_key(provider, model)
    if not circuit_breaker.is_available(key):
        return None
    if provider == "groq":
        payload = _groq_payload(model, system_prompt, messages, temperature, max_tokens)
        url, headers = GROQ_URL, {"Authorization": f"Bearer {settings.GROQ_API_KEY}"}
    else:
        payload = _gemini_payload(model, system_prompt, messages, temperature, max_tokens)
        url, headers = GEMINI_URL.format(model=model), {"x-goog-api-key": settings.GEMINI_API_KEY}
    try:
        reservation = await reserve_llm(
            json.dumps(payload, ensure_ascii=False), provider=provider, model=model, max_completion_tokens=max_tokens
        )
    except HTTPException:
        logger.info("[LLM SERVICE] %s budget exhausted, skipping", key)
        return None
    try:
        res = await client.post(url, json=payload, headers=headers)
    except Exception as exc:
        circuit_breaker.record_failure(key)
        logger.warning("[LLM SERVICE] %s request failed (%s)", key, type(exc).__name__)
        return None
    if res.status_code != 200:
        retry_after = res.headers.get("retry-after")
        circuit_breaker.record_failure(
            key, status_code=res.status_code, retry_after=float(retry_after) if retry_after else None
        )
        logger.warning("[LLM SERVICE] %s returned HTTP %s", key, res.status_code)
        return None
    data = res.json()
    if provider == "groq":
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        usage = data.get("usage") or {}
        used = usage.get("total_tokens", 0)
        prompt_t = int(usage.get("prompt_tokens") or 0)
        cached_t = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        output_t = int(usage.get("completion_tokens") or 0)
        thinking_t = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
        req_id = data.get("id") or res.headers.get("x-request-id") or f"groq-bg-{hash(text) & 0xFFFFFFFF:x}"
    else:
        text = _gemini_text(data)
        usage = data.get("usageMetadata") or {}
        used = usage.get("totalTokenCount", 0)
        prompt_t = int(usage.get("promptTokenCount") or 0)
        cached_t = int(usage.get("cachedContentTokenCount") or 0)
        output_t = int(usage.get("candidatesTokenCount") or 0)
        thinking_t = int(usage.get("thoughtsTokenCount") or 0)
        req_id = (
            data.get("responseId") or res.headers.get("x-goog-request-id") or f"gemini-bg-{hash(text) & 0xFFFFFFFF:x}"
        )
    if used:
        try:
            await settle_llm(reservation, int(used))
        except Exception:
            logger.debug("[LLM SERVICE] %s settlement skipped", key, exc_info=True)
        try:
            from app.core.database import AsyncSessionLocal
            from app.services.costs.metered import record_standalone_llm_usage

            async with AsyncSessionLocal() as db:
                await record_standalone_llm_usage(
                    db,
                    provider=provider,
                    model=model,
                    request_id=str(req_id),
                    prompt_tokens=prompt_t,
                    cached_tokens=cached_t,
                    output_tokens=output_t,
                    thinking_tokens=thinking_t,
                )
        except Exception:
            logger.debug("[LLM SERVICE] %s usage cost recording skipped", key, exc_info=True)
    circuit_breaker.record_success(key)
    return text.strip() or None


async def _generate(
    system_prompt: str, messages: list[dict], temperature: float, max_tokens: int
) -> dict[str, Any] | None:
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        for provider, model in background_routes():
            text = await _call_route(client, provider, model, system_prompt, messages, temperature, max_tokens)
            if not text:
                continue
            try:
                return _clean_and_parse_json(text)
            except ValueError:
                logger.warning("[LLM SERVICE] %s:%s returned unparseable JSON", provider, model)
    return None


async def generate_llm_json(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.0,
    max_tokens: int = 200,
) -> dict[str, Any] | None:
    return await _generate(system_prompt, [{"role": "user", "content": user_prompt}], temperature, max_tokens)


async def generate_llm_json_with_history(
    system_prompt: str,
    conversation_history: list,
    temperature: float = 0.0,
    max_tokens: int = 1000,
) -> dict[str, Any] | None:
    messages = []
    for h in conversation_history:
        role = "assistant" if h.get("role") in ["model", "assistant"] else "user"
        text_val = h.get("content") or h.get("text") or ""
        if text_val:
            messages.append({"role": role, "content": text_val})
    if not messages:
        return None
    return await _generate(system_prompt, messages, temperature, max_tokens)


def _clean_and_parse_json(raw: str) -> dict:
    if not raw:
        raise ValueError("Empty response string")
    text = raw.strip()

    try:
        return json.loads(text)
    except Exception:
        pass

    codeblock = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    if codeblock:
        try:
            return json.loads(codeblock.group(1))
        except Exception:
            pass

    json_match = re.search(r"(\{[\s\S]*\})", text)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except Exception:
            pass

    raise ValueError(f"Could not parse JSON: {text[:100]}")
