from datetime import UTC, datetime

import pytest

from app.core.voice_admission import (
    AdmissionRejectionReason,
    get_admission_rejections_for_range,
    persist_rejection_to_redis,
)


class _FakeRedis:
    def __init__(self):
        self.hashes: dict[str, dict[str, str]] = {}

    async def hincrby(self, key: str, field: str, amount: int = 1):
        h = self.hashes.setdefault(key, {})
        h[field] = str(int(h.get(field, "0")) + amount)
        return int(h[field])

    async def expire(self, key: str, ttl: int):
        return True

    async def hgetall(self, key: str):
        return dict(self.hashes.get(key, {}))


@pytest.mark.asyncio
async def test_rejections_survive_restart_via_redis_day_hash(monkeypatch):
    fake = _FakeRedis()

    async def fake_get_client():
        return fake

    monkeypatch.setattr("app.services.infra.redis_cache.distributed_redis.get_client", fake_get_client)

    now = datetime.now(UTC)
    await persist_rejection_to_redis(AdmissionRejectionReason.PLATFORM_DAILY_LIMIT, day=now)
    await persist_rejection_to_redis(AdmissionRejectionReason.PLATFORM_DAILY_LIMIT, day=now)

    totals = await get_admission_rejections_for_range(now, now)
    assert totals[AdmissionRejectionReason.PLATFORM_DAILY_LIMIT] == 2
