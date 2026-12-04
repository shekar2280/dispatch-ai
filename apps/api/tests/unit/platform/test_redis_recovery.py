from unittest.mock import AsyncMock, MagicMock, patch

from app.core.config import settings
from app.services.infra import redis_cache
from app.services.infra.redis_cache import DistributedRedisService


async def test_redis_is_retried_after_the_cooldown_instead_of_disabled_forever(monkeypatch):
    monkeypatch.setattr(settings, "REDIS_URL", "redis://cache.internal:6379/0")
    clock = {"now": 1000.0}
    monkeypatch.setattr(redis_cache.time, "monotonic", lambda: clock["now"])
    service = DistributedRedisService()

    broken = MagicMock(ping=AsyncMock(side_effect=ConnectionError("down")))
    healthy = MagicMock(ping=AsyncMock(return_value=True))
    with patch.object(redis_cache, "from_url", side_effect=[broken, healthy]) as connect:
        assert await service.get_client() is None
        clock["now"] += 5
        assert await service.get_client() is None
        assert connect.call_count == 1

        clock["now"] += redis_cache.REDIS_RETRY_SECONDS
        assert await service.get_client() is healthy
        assert connect.call_count == 2
        assert await service.get_client() is healthy
        assert connect.call_count == 2


async def test_no_redis_url_means_in_memory_mode(monkeypatch):
    monkeypatch.setattr(settings, "REDIS_URL", "")
    with patch.object(redis_cache, "from_url") as connect:
        assert await DistributedRedisService().get_client() is None
        connect.assert_not_called()
