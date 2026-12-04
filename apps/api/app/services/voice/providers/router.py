from dataclasses import dataclass

from app.core.config import settings
from app.services.voice.providers.circuit_breaker import circuit_breaker


def route_key(provider: str, model: str) -> str:
    return f"{provider}:{model}" if model else provider


@dataclass(frozen=True)
class ProviderRoute:
    provider: str
    model: str
    api_key: str
    is_fallback: bool
    degraded: bool

    @property
    def circuit_key(self) -> str:
        return route_key(self.provider, self.model)


DEGRADED_ROUTE = ProviderRoute(provider="degraded", model="", api_key="", is_fallback=True, degraded=True)


class ProviderRouter:
    def __init__(self, primary_provider: str | None = None):
        self.primary_provider = primary_provider or settings.PRIMARY_LLM_PROVIDER

    def chain(self) -> list[ProviderRoute]:
        gemini = (
            [("gemini", model, settings.GEMINI_API_KEY) for model in settings.voice_gemini_models]
            if settings.GEMINI_API_KEY
            else []
        )
        groq = [("groq", settings.GROQ_MODEL, settings.GROQ_API_KEY)] if settings.GROQ_API_KEY else []
        ordered = groq + gemini if self.primary_provider == "groq" else gemini + groq
        return [
            ProviderRoute(provider=provider, model=model, api_key=key, is_fallback=index > 0, degraded=False)
            for index, (provider, model, key) in enumerate(ordered)
        ]

    def select_route(self) -> ProviderRoute:
        for route in self.chain():
            if circuit_breaker.is_available(route.circuit_key):
                return route
        return DEGRADED_ROUTE

    async def select_route_async(self) -> ProviderRoute:
        for route in self.chain():
            if await circuit_breaker.is_available_async(route.circuit_key):
                return route
        return DEGRADED_ROUTE

    def next_route(self, current_key: str) -> ProviderRoute | None:
        routes = self.chain()
        keys = [route.circuit_key for route in routes]
        start = keys.index(current_key) + 1 if current_key in keys else 0
        for route in routes[start:]:
            if route.circuit_key != current_key and circuit_breaker.is_available(route.circuit_key):
                return route
        return None


provider_router = ProviderRouter()
