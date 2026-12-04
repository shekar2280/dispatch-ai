import pytest

from app.core.config import settings
from app.services.infra import llm_client


def _configure(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "g")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "q")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")


def test_background_chain_uses_groq_then_gemini_models(monkeypatch):
    _configure(monkeypatch)
    assert llm_client.background_routes() == [
        ("groq", "openai/gpt-oss-120b"),
        ("gemini", "gemini-3.5-flash-lite"),
        ("gemini", "gemini-3.1-flash-lite"),
    ]


def test_gemini_payload_uses_system_instruction_json_and_thinking(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_GEMINI_THINKING_LEVEL", "minimal")
    payload = llm_client._gemini_payload(
        "gemini-3.1-flash-lite", "SYSTEM", [{"role": "user", "content": "hi"}], temperature=0.0, max_tokens=50
    )
    assert payload["system_instruction"]["parts"][0]["text"] == "SYSTEM"
    assert payload["generationConfig"]["response_mime_type"] == "application/json"
    assert payload["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}


def test_gemini_text_ignores_thought_parts():
    data = {"candidates": [{"content": {"parts": [{"text": "plan", "thought": True}, {"text": '{"a": 1}'}]}}]}
    assert llm_client._gemini_text(data) == '{"a": 1}'


@pytest.mark.asyncio
async def test_generate_falls_through_failed_and_unparseable_routes(monkeypatch):
    _configure(monkeypatch)
    calls = []
    replies = {
        "openai/gpt-oss-120b": None,
        "gemini-3.5-flash-lite": "not json",
        "gemini-3.1-flash-lite": '{"ok": true}',
    }

    async def fake_call(client, provider, model, *args):
        calls.append(model)
        return replies.get(model)

    monkeypatch.setattr(llm_client, "_call_route", fake_call)
    result = await llm_client.generate_llm_json("sys", "user")
    assert result == {"ok": True}
    assert calls == ["openai/gpt-oss-120b", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
