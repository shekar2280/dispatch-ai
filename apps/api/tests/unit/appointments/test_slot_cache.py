from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.services.appointments.schedule import is_open_now
from app.services.infra.redis_cache import DistributedRedisService
from app.services.voice.handlers.clinic_tool_handler import _search_slots


class FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None):
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    async def mget(self, keys: list[str]):
        return [self.store.get(k) for k in keys]

    async def delete(self, *keys: str):
        for k in keys:
            self.store.pop(k, None)


def _slots_payload(day_iso: str):
    return {
        "is_open": True,
        "available": True,
        "slots": [
            {"time": "09:00 AM", "scheduled_at": f"{day_iso}T09:00:00+05:30", "available": True},
            {"time": "09:30 AM", "scheduled_at": f"{day_iso}T09:30:00+05:30", "available": True},
            {"time": "10:00 AM", "scheduled_at": f"{day_iso}T10:00:00+05:30", "available": True},
            {"time": "10:30 AM", "scheduled_at": f"{day_iso}T10:30:00+05:30", "available": True},
            {"time": "11:00 AM", "scheduled_at": f"{day_iso}T11:00:00+05:30", "available": True},
        ],
    }


@pytest.mark.asyncio
async def test_concurrent_call_filters_offered_slots():
    fake = FakeRedis()
    mgr = DistributedRedisService()
    mgr.get_client = AsyncMock(return_value=fake)

    org = SimpleNamespace(id=uuid4(), timezone="Asia/Kolkata")
    target_day = (date.today() + timedelta(days=1)).isoformat()
    payload = _slots_payload(target_day)
    get_slots_mock = AsyncMock(return_value=payload)
    db = AsyncMock()
    call_1 = uuid4()
    call_2 = uuid4()

    with (
        patch("app.services.infra.redis_cache.distributed_redis", mgr),
        patch("app.services.voice.handlers.clinic_tool_handler.get_slots", get_slots_mock),
    ):
        res1 = await _search_slots({"target_date": target_day}, db, org, call_session_id=call_1)
        assert res1["available"] is True
        assert [s["time"] for s in res1["slots"][:3]] == ["09:00 AM", "09:30 AM", "10:00 AM"]

        res2 = await _search_slots({"target_date": target_day}, db, org, call_session_id=call_2)
        assert res2["available"] is True
        returned_times_2 = [s["time"] for s in res2["slots"]]
        assert "09:00 AM" not in returned_times_2
        assert "09:30 AM" not in returned_times_2
        assert "10:00 AM" not in returned_times_2
        assert returned_times_2 == ["10:30 AM", "11:00 AM"]

        res1_again = await _search_slots({"target_date": target_day}, db, org, call_session_id=call_1)
        assert [s["time"] for s in res1_again["slots"][:3]] == ["09:00 AM", "09:30 AM", "10:00 AM"]


@pytest.mark.asyncio
async def test_invalidate_slots_for_day_and_release_offer():
    fake = FakeRedis()
    mgr = DistributedRedisService()
    mgr.get_client = AsyncMock(return_value=fake)

    org_id = str(uuid4())
    doc_id = str(uuid4())
    call_id = str(uuid4())
    slot_iso = "2026-11-27T09:00:00+05:30"

    await mgr.set_slots_cache(org_id, "2026-11-27", {"available": True}, None)
    await mgr.set_slots_cache(org_id, "2026-11-27", {"available": True}, doc_id)
    assert await mgr.acquire_slot_offer(org_id, slot_iso, call_id, doc_id) is True
    assert await mgr.acquire_slot_offer(org_id, slot_iso, "other-call", doc_id) is False

    await mgr.invalidate_slots_for_day(org_id, "2026-11-27", doc_id)
    assert await mgr.get_slots_cache(org_id, "2026-11-27", None) is None
    assert await mgr.get_slots_cache(org_id, "2026-11-27", doc_id) is None

    await mgr.release_slot_offer(org_id, slot_iso, "wrong-call", doc_id)
    assert await mgr.acquire_slot_offer(org_id, slot_iso, "other-call", doc_id) is False
    await mgr.release_slot_offer(org_id, slot_iso, call_id, doc_id)
    assert await mgr.acquire_slot_offer(org_id, slot_iso, "other-call", doc_id) is True


@pytest.mark.asyncio
async def test_is_open_now_uses_redis_cache():
    fake = FakeRedis()
    mgr = DistributedRedisService()
    mgr.get_client = AsyncMock(return_value=fake)

    org = SimpleNamespace(id=uuid4(), timezone="Asia/Kolkata")
    db = AsyncMock()
    windows_mock = AsyncMock(return_value=[])

    with (
        patch("app.services.infra.redis_cache.distributed_redis", mgr),
        patch("app.services.appointments.schedule.get_open_windows", windows_mock),
    ):
        first = await is_open_now(db, org)
        second = await is_open_now(db, org)

    assert first is False
    assert second is False
    assert windows_mock.await_count == 1


@pytest.mark.asyncio
async def test_fail_open_when_redis_is_unavailable():
    mgr = DistributedRedisService()
    mgr.get_client = AsyncMock(return_value=None)

    org = SimpleNamespace(id=uuid4(), timezone="Asia/Kolkata")
    target_day = (date.today() + timedelta(days=1)).isoformat()
    payload = _slots_payload(target_day)
    get_slots_mock = AsyncMock(return_value=payload)
    db = AsyncMock()

    with (
        patch("app.services.infra.redis_cache.distributed_redis", mgr),
        patch("app.services.voice.handlers.clinic_tool_handler.get_slots", get_slots_mock),
    ):
        res = await _search_slots({"target_date": target_day}, db, org, call_session_id=uuid4())

    assert res["available"] is True
    assert len(res["slots"]) == 5
    assert get_slots_mock.await_count == 1


@pytest.mark.asyncio
async def test_get_slots_serves_cache_hit_without_db_and_rehydrates_past_slots():
    from app.services.appointments.schedule import get_slots

    fake = FakeRedis()
    mgr = DistributedRedisService()
    mgr.get_client = AsyncMock(return_value=fake)
    org = SimpleNamespace(id=uuid4(), timezone="Asia/Kolkata")
    target_day = (date.today() + timedelta(days=1)).isoformat()
    cached = {
        "is_open": True,
        "_capacity": 1,
        "slots": [
            {"time": "9:00 AM", "scheduled_at": "2000-01-01T03:30:00+00:00", "booked_count": 0, "available": True},
            {"time": "9:30 AM", "scheduled_at": "2099-01-01T04:00:00+00:00", "booked_count": 0, "available": True},
        ],
    }
    await mgr.set_slots_cache(str(org.id), target_day, cached, None)
    db = AsyncMock()
    with patch("app.services.infra.redis_cache.distributed_redis", mgr):
        result = await get_slots(db, org, date.fromisoformat(target_day))
    db.execute.assert_not_awaited()
    assert [s["available"] for s in result["slots"]] == [False, True]
