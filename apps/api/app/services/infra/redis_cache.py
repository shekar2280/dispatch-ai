import asyncio
import base64
import hashlib
import json
import logging
import time
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from redis.asyncio import Redis, from_url

from app.core.config import settings
from app.schemas.patient import HotCacheEvaluationResult

logger = logging.getLogger(__name__)
REDIS_RETRY_SECONDS = 30.0

TTL_LIVE_REDIAL = 1800
TTL_FOLLOWUP_48H = 172800
TTL_CHRONIC_MEDS = 86400


class DistributedRedisService:
    def __init__(self):
        self._redis: Redis | None = None
        self._fallback_active = False
        self._retry_at = 0.0
        self._in_memory_locks: dict[str, tuple] = {}
        self._in_memory_channels: dict[str, set] = {}

    async def get_client(self) -> Redis | None:
        if not settings.REDIS_URL:
            self._fallback_active = True
            return None
        if self._redis is not None:
            return self._redis
        if self._fallback_active and time.monotonic() < self._retry_at:
            return None
        try:
            client = from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2.0,
            )
            await client.ping()
            self._redis = client
            self._fallback_active = False
        except Exception as e:
            logger.warning(f"Redis fallback active, retrying in {REDIS_RETRY_SECONDS}s: {e}")
            self._fallback_active = True
            self._retry_at = time.monotonic() + REDIS_RETRY_SECONDS
            self._redis = None
        return self._redis

    async def acquire_call_lock(self, room_name: str, staff_id: str, ttl_seconds: int = 300) -> bool:
        try:
            client = await self.get_client()
            if client is None:
                return False

            lock_key = f"lock:call_accept:{room_name}"
            acquired = await client.set(lock_key, staff_id, nx=True, ex=ttl_seconds)
            return bool(acquired)
        except Exception as exc:
            logger.warning(f"Failed acquiring call lock due to Redis error: {exc}")
            return False

    async def get_call_owner(self, room_name: str) -> str | None:
        client = await self.get_client()
        if client is None:
            return None

        lock_key = f"lock:call_accept:{room_name}"
        return await client.get(lock_key)

    async def release_call_lock(self, room_name: str) -> None:
        client = await self.get_client()
        if client is None:
            return

        lock_key = f"lock:call_accept:{room_name}"
        await client.delete(lock_key)

    async def invalidate_slot_cache(self, org_id: str, doctor_id: str | None = None) -> None:
        client = await self.get_client()
        if client is None:
            return
        pattern = f"slots:{org_id}:*" if not doctor_id else f"slots:{org_id}:{doctor_id}:*"
        try:
            cursor = 0
            while True:
                cursor, keys = await client.scan(cursor, match=pattern, count=100)
                if keys:
                    await client.delete(*keys)
                if cursor == 0:
                    break
        except Exception:
            pass

    @staticmethod
    def _slots_key(org_id: str, target_date: str, doctor_id: str | None) -> str:
        return f"slots:{org_id}:{doctor_id or 'ALL'}:{target_date}"

    async def get_slots_cache(
        self, org_id: str, target_date: str, doctor_id: str | None = None
    ) -> dict[str, Any] | None:
        try:
            client = await self.get_client()
            if client is None:
                return None
            raw = await client.get(self._slots_key(org_id, target_date, doctor_id))
            if not raw:
                return None
            return json.loads(raw)
        except Exception:
            return None

    async def set_slots_cache(
        self,
        org_id: str,
        target_date: str,
        data: dict[str, Any],
        doctor_id: str | None = None,
        ttl: int = 20,
    ) -> None:
        try:
            client = await self.get_client()
            if client is None:
                return
            await client.set(self._slots_key(org_id, target_date, doctor_id), json.dumps(data), ex=ttl)
        except Exception:
            pass

    async def invalidate_slots_for_day(self, org_id: str, target_date: str, doctor_id: str | None = None) -> None:
        try:
            client = await self.get_client()
            if client is None:
                return
            keys = [self._slots_key(org_id, target_date, None)]
            if doctor_id:
                keys.append(self._slots_key(org_id, target_date, doctor_id))
            await client.delete(*keys)
        except Exception:
            pass

    async def get_is_open(self, org_id: str) -> bool | None:
        try:
            client = await self.get_client()
            if client is None:
                return None
            raw = await client.get(f"clinic:open:{org_id}")
            if raw is None:
                return None
            return raw == "1"
        except Exception:
            return None

    async def set_is_open(self, org_id: str, value: bool, ttl: int = 30) -> None:
        try:
            client = await self.get_client()
            if client is None:
                return
            await client.set(f"clinic:open:{org_id}", "1" if value else "0", ex=ttl)
        except Exception:
            pass

    @staticmethod
    def _tts_preview_key(language: str, voice_id: str, text: str) -> str:
        digest = hashlib.sha256(f"{language}:{voice_id}:{text.strip()}".encode()).hexdigest()
        return f"tts_preview:{digest}"

    async def get_tts_preview(self, language: str, voice_id: str, text: str) -> bytes | None:
        try:
            client = await self.get_client()
            if client is None:
                return None
            raw = await client.get(self._tts_preview_key(language, voice_id, text))
            if not raw:
                return None
            return base64.b64decode(raw)
        except Exception:
            return None

    async def set_tts_preview(self, language: str, voice_id: str, text: str, audio: bytes, ttl: int = 1800) -> None:
        try:
            client = await self.get_client()
            if client is None or not audio:
                return
            encoded = base64.b64encode(audio).decode("ascii")
            await client.set(self._tts_preview_key(language, voice_id, text), encoded, ex=ttl)
        except Exception:
            pass

    async def consume_preview_quota(self, org_id: str, local_date: str, limit: int = 20) -> tuple[bool, int]:
        try:
            client = await self.get_client()
            if client is None:
                return True, limit
            key = f"tts_preview_quota:{org_id}:{local_date}"
            count = await client.incr(key)
            if count == 1:
                await client.expire(key, 90000)
            return count <= limit, max(0, limit - count)
        except Exception:
            return True, limit

    @staticmethod
    def _offer_key(org_id: str, slot_iso: str, doctor_id: str | None) -> str:
        return f"slot_offer:{org_id}:{doctor_id or 'ALL'}:{slot_iso}"

    async def acquire_slot_offer(
        self,
        org_id: str,
        slot_iso: str,
        call_id: str,
        doctor_id: str | None = None,
        ttl: int = 45,
    ) -> bool:
        try:
            client = await self.get_client()
            if client is None:
                return True
            got = await client.set(self._offer_key(org_id, slot_iso, doctor_id), call_id, nx=True, ex=ttl)
            if got:
                return True
            held = await client.get(self._offer_key(org_id, slot_iso, doctor_id))
            return held == call_id
        except Exception:
            return True

    async def release_slot_offer(
        self,
        org_id: str,
        slot_iso: str,
        call_id: str,
        doctor_id: str | None = None,
    ) -> None:
        try:
            client = await self.get_client()
            if client is None:
                return
            key = self._offer_key(org_id, slot_iso, doctor_id)
            held = await client.get(key)
            if held == call_id:
                await client.delete(key)
        except Exception:
            pass

    async def filter_offered_elsewhere(
        self,
        org_id: str,
        slot_isos: list[str],
        call_id: str | None,
        doctor_id: str | None = None,
    ) -> set:
        try:
            if not slot_isos:
                return set()
            client = await self.get_client()
            if client is None:
                return set()
            keys = [self._offer_key(org_id, s, doctor_id) for s in slot_isos]
            vals = await client.mget(keys)
            blocked = set()
            for slot_iso, v in zip(slot_isos, vals, strict=True):
                if v and v != call_id:
                    blocked.add(slot_iso)
            return blocked
        except Exception:
            return set()

    async def publish_org_event(self, org_id: str, message: dict) -> None:
        client = await self.get_client()
        if client is None:
            channel = f"org_channel:{org_id}"
            listeners = self._in_memory_channels.get(channel, set())
            for q in list(listeners):
                try:
                    q.put_nowait(message)
                except Exception:
                    pass
            return

        try:
            channel = f"org_channel:{org_id}"
            await client.publish(channel, json.dumps(message))
        except Exception as e:
            logger.warning(f"Redis publish fallback: {e}")

    async def subscribe_org_channel(self, org_id: str) -> AsyncGenerator[dict, None]:
        client = await self.get_client()
        if client is None:
            import asyncio

            channel = f"org_channel:{org_id}"
            q = asyncio.Queue()
            if channel not in self._in_memory_channels:
                self._in_memory_channels[channel] = set()
            self._in_memory_channels[channel].add(q)
            try:
                while True:
                    msg = await q.get()
                    yield msg
            finally:
                self._in_memory_channels[channel].discard(q)
            return

        pubsub = client.pubsub()
        channel = f"org_channel:{org_id}"
        await pubsub.subscribe(channel)
        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    try:
                        data = json.loads(message["data"])
                        yield data
                    except Exception:
                        pass
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.close()

    async def get_clinic_config(self, org_id: str) -> dict[str, Any] | None:
        client = await self.get_client()
        if client is None:
            return None
        raw = await client.get(f"clinic:config:{org_id}")
        if raw:
            try:
                return json.loads(raw)
            except Exception:
                return None
        return None

    async def set_clinic_config(self, org_id: str, config: dict[str, Any], ttl: int = 3600) -> None:
        client = await self.get_client()
        if client is None:
            return
        await client.set(f"clinic:config:{org_id}", json.dumps(config), ex=ttl)

    async def invalidate_clinic_config(self, org_id: str) -> None:
        client = await self.get_client()
        if client is None:
            return
        await client.delete(f"clinic:config:{org_id}")


class PhoneHotCacheService:
    def __init__(self):
        self._local_cache: dict[str, dict[str, Any]] = {}

    def _build_cache_key(self, org_id: UUID, e164_phone: str) -> str:
        clean_phone = e164_phone.strip().replace(" ", "")
        return f"org:{str(org_id)}:phone:{clean_phone}"

    async def _redis_client(self):
        return await redis_service.get_client()

    async def evaluate_hot_cache_promotion(
        self,
        org_id: UUID,
        e164_phone: str,
        recent_appointment_at: datetime | None = None,
        has_active_medication: bool = False,
        is_live_call: bool = True,
    ) -> HotCacheEvaluationResult:
        now = datetime.utcnow()

        if recent_appointment_at:
            delta = abs(now - recent_appointment_at)
            if delta <= timedelta(hours=48):
                return HotCacheEvaluationResult(
                    phone_number=e164_phone,
                    org_id=org_id,
                    should_cache=True,
                    cache_ttl_seconds=TTL_FOLLOWUP_48H,
                    promotion_reason="FOLLOWUP_48H",
                )

        if has_active_medication:
            return HotCacheEvaluationResult(
                phone_number=e164_phone,
                org_id=org_id,
                should_cache=True,
                cache_ttl_seconds=TTL_CHRONIC_MEDS,
                promotion_reason="CHRONIC_MEDICATION",
            )

        if is_live_call:
            return HotCacheEvaluationResult(
                phone_number=e164_phone,
                org_id=org_id,
                should_cache=True,
                cache_ttl_seconds=TTL_LIVE_REDIAL,
                promotion_reason="ACTIVE_REDIAL",
            )

        return HotCacheEvaluationResult(
            phone_number=e164_phone,
            org_id=org_id,
            should_cache=False,
            cache_ttl_seconds=0,
            promotion_reason="DORMANT_RECORD",
        )

    async def cache_patient_profile(
        self,
        org_id: UUID,
        e164_phone: str,
        patient_data: dict[str, Any],
        ttl_seconds: int = TTL_LIVE_REDIAL,
    ) -> bool:
        cache_key = self._build_cache_key(org_id, e164_phone)
        expire_at = datetime.utcnow() + timedelta(seconds=ttl_seconds)

        payload = {
            "org_id": str(org_id),
            "phone_number": e164_phone,
            "profile": patient_data,
            "expires_at": expire_at.isoformat(),
        }

        self._local_cache[cache_key] = payload
        try:
            client = await self._redis_client()
            if client:
                await client.setex(f"phc:{cache_key}", ttl_seconds, json.dumps(payload))
        except Exception:
            pass
        return True

    async def get_cached_patient_profile(
        self,
        org_id: UUID,
        e164_phone: str,
    ) -> dict[str, Any] | None:
        cache_key = self._build_cache_key(org_id, e164_phone)
        entry = self._local_cache.get(cache_key)

        if not entry:
            try:
                client = await self._redis_client()
                if client:
                    raw = await client.get(f"phc:{cache_key}")
                    if raw:
                        entry = json.loads(raw)
                        self._local_cache[cache_key] = entry
            except Exception:
                pass

        if not entry:
            return None

        expires_at = datetime.fromisoformat(entry["expires_at"])
        if datetime.utcnow() > expires_at:
            del self._local_cache[cache_key]
            return None

        return entry["profile"]


class EphemeralPresenceService:
    def __init__(self, timeout_sec: int = 20):
        self.timeout_sec = timeout_sec
        self._presence_scores: dict[str, dict[str, dict[str, Any]]] = {}

    def record_heartbeat(self, org_id: str, staff_id: str, role: str = "receptionist") -> None:
        if org_id not in self._presence_scores:
            self._presence_scores[org_id] = {}

        current = self._presence_scores[org_id].get(staff_id, {})
        status = current.get("status", "AVAILABLE")
        room_name = current.get("active_room", None)

        self._presence_scores[org_id][staff_id] = {
            "last_seen": time.time(),
            "status": status,
            "role": role,
            "active_room": room_name,
        }
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._sync_presence_to_redis(org_id, staff_id, self._presence_scores[org_id][staff_id]))
        except RuntimeError:
            pass

    async def _sync_presence_to_redis(self, org_id: str, staff_id: str, data: dict):
        try:
            client = await redis_service.get_client()
            if client:
                key = f"presence:staff:{org_id}:{staff_id}"
                await client.set(key, json.dumps(data), ex=self.timeout_sec)
                await client.zadd(f"presence:org:{org_id}:staff", {staff_id: time.time()})
        except Exception:
            pass

    def set_staff_busy(self, org_id: str, staff_id: str, room_name: str) -> None:
        if org_id not in self._presence_scores:
            self._presence_scores[org_id] = {}

        entry = self._presence_scores[org_id].get(staff_id, {"last_seen": time.time(), "role": "receptionist"})
        entry["status"] = "BUSY"
        entry["active_room"] = room_name
        entry["last_seen"] = time.time()
        self._presence_scores[org_id][staff_id] = entry
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._sync_presence_to_redis(org_id, staff_id, entry))
        except RuntimeError:
            pass

    def set_staff_available(self, org_id: str, staff_id: str, role: str = "receptionist") -> None:
        if org_id not in self._presence_scores:
            self._presence_scores[org_id] = {}
        if staff_id not in self._presence_scores[org_id]:
            self._presence_scores[org_id][staff_id] = {
                "last_seen": time.time(),
                "role": role,
            }
        self._presence_scores[org_id][staff_id]["status"] = "AVAILABLE"
        self._presence_scores[org_id][staff_id]["active_room"] = None
        self._presence_scores[org_id][staff_id]["last_seen"] = time.time()
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._sync_presence_to_redis(org_id, staff_id, self._presence_scores[org_id][staff_id]))
        except RuntimeError:
            pass

    async def get_available_dispatchers_async(self, org_id: str) -> list[str]:
        try:
            client = await redis_service.get_client()
            if client:
                now = time.time()
                zkey = f"presence:org:{org_id}:staff"
                await client.zremrangebyscore(zkey, 0, now - self.timeout_sec)
                staff_ids = await client.zrange(zkey, 0, -1)
                available = []
                for sid in staff_ids:
                    skey = f"presence:staff:{org_id}:{sid}"
                    raw = await client.get(skey)
                    if raw:
                        parsed = json.loads(raw)
                        if parsed.get("status") == "AVAILABLE":
                            available.append(sid)
                if available or staff_ids:
                    return available
        except Exception:
            pass
        return self.get_available_dispatchers(org_id)

    def get_staff_status(self, org_id: str, staff_id: str) -> str:
        if org_id in self._presence_scores and staff_id in self._presence_scores[org_id]:
            return self._presence_scores[org_id][staff_id].get("status", "OFFLINE")
        return "OFFLINE"

    def get_available_dispatchers(self, org_id: str) -> list[str]:
        if org_id not in self._presence_scores:
            return []

        now = time.time()
        alive_free_staff = []
        expired = []

        for staff_id, data in self._presence_scores[org_id].items():
            if now - data["last_seen"] <= self.timeout_sec:
                if data.get("status") == "AVAILABLE":
                    alive_free_staff.append(staff_id)
            else:
                expired.append(staff_id)

        for staff_id in expired:
            self._presence_scores[org_id].pop(staff_id, None)

        return alive_free_staff

    def get_available_staff(self, org_id: str) -> list[str]:
        return self.get_available_dispatchers(org_id)

    def get_first_available_staff(self, org_id: str) -> dict[str, Any] | None:
        free_ids = self.get_available_dispatchers(org_id)
        if not free_ids:
            return None
        staff_id = free_ids[0]
        data = self._presence_scores[org_id][staff_id]
        return {
            "staff_id": staff_id,
            "role": data.get("role", "receptionist"),
            "status": data.get("status", "AVAILABLE"),
        }

    def is_dispatcher_online(self, org_id: str) -> bool:
        return len(self.get_available_dispatchers(org_id)) > 0

    def is_staff_online(self, org_id: str) -> bool:
        return self.is_dispatcher_online(org_id)

    def remove_dispatcher(self, org_id: str, dispatcher_id: str) -> None:
        if org_id in self._presence_scores:
            self._presence_scores[org_id].pop(dispatcher_id, None)

    def remove_staff(self, org_id: str, staff_id: str) -> None:
        self.remove_dispatcher(org_id, staff_id)


PresenceService = EphemeralPresenceService
presence_service = EphemeralPresenceService()
distributed_redis = DistributedRedisService()
redis_service = distributed_redis
phone_hot_cache = PhoneHotCacheService()
hot_cache_service = phone_hot_cache

_slot_cache: dict[str, dict[str, Any]] = {}
CACHE_TTL_SECONDS = 30


def _build_slot_cache_key(org_id: str, target_date: str, specialty: str | None = None) -> str:
    spec_key = (specialty or "ALL").strip().lower()
    return f"org:{org_id}:date:{target_date}:spec:{spec_key}"


def get_cached_slots(org_id: str, target_date: str, specialty: str | None = None) -> dict[str, Any] | None:
    key = _build_slot_cache_key(org_id, target_date, specialty)
    entry = _slot_cache.get(key)
    if not entry:
        return None

    if time.time() - entry.get("created_at", 0) > CACHE_TTL_SECONDS:
        _slot_cache.pop(key, None)
        return None

    return entry.get("data")


def set_cached_slots(org_id: str, target_date: str, data: dict[str, Any], specialty: str | None = None) -> None:
    key = _build_slot_cache_key(org_id, target_date, specialty)
    _slot_cache[key] = {"data": data, "created_at": time.time()}


def invalidate_slot_cache(org_id: str, target_date: str) -> None:
    prefix = f"org:{org_id}:date:{target_date}:"
    keys_to_del = [k for k in _slot_cache if k.startswith(prefix)]
    for k in keys_to_del:
        _slot_cache.pop(k, None)
