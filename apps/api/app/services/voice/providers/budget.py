import asyncio
import hashlib
import logging
import math
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger(__name__)

RESERVE_LUA_SCRIPT = """
local now = tonumber(ARGV[1])
local units = tonumber(ARGV[2])
local rpm = tonumber(ARGV[3])
local tpm = tonumber(ARGV[4])
local rpd = tonumber(ARGV[5])
local daily_units = tonumber(ARGV[6])
local res_id = ARGV[7]
local cutoff = now - 60.0
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', cutoff)
local entries = redis.call('ZRANGE', KEYS[1], 0, -1)
local minute_reqs = #entries
local minute_tokens = 0
for i = 1, #entries do
    local entry = entries[i]
    local sep = string.find(entry, ":")
    if sep then
        local tok = tonumber(string.sub(entry, sep + 1))
        if tok then
            minute_tokens = minute_tokens + tok
        end
    end
end
local day_reqs = tonumber(redis.call('HGET', KEYS[2], 'reqs') or '0')
local day_tokens = tonumber(redis.call('HGET', KEYS[2], 'tokens') or '0')
if (rpm > 0 and minute_reqs + 1 > rpm) or
   (tpm > 0 and minute_tokens + units > tpm) or
   (rpd > 0 and day_reqs + 1 > rpd) or
   (daily_units > 0 and day_tokens + units > daily_units) then
    return {0, minute_reqs, minute_tokens, day_reqs, day_tokens}
end
local val = res_id .. ":" .. tostring(units)
redis.call('ZADD', KEYS[1], now, val)
redis.call('EXPIRE', KEYS[1], 120)
redis.call('HINCRBY', KEYS[2], 'reqs', 1)
redis.call('HINCRBY', KEYS[2], 'tokens', units)
redis.call('EXPIRE', KEYS[2], 90000)
return {1, minute_reqs + 1, minute_tokens + units, day_reqs + 1, day_tokens + units}
"""

SETTLE_LUA_SCRIPT = """
local res_id = ARGV[1]
local old_units = tonumber(ARGV[2])
local actual_tokens = tonumber(ARGV[3])
local delta = actual_tokens - old_units
if delta ~= 0 then
    local cur_day = tonumber(redis.call('HGET', KEYS[2], 'tokens') or '0')
    local next_day = cur_day + delta
    if next_day < 0 then next_day = 0 end
    redis.call('HSET', KEYS[2], 'tokens', next_day)
end
local old_val = res_id .. ":" .. tostring(old_units)
local score = redis.call('ZSCORE', KEYS[1], old_val)
if score then
    redis.call('ZREM', KEYS[1], old_val)
    local new_val = res_id .. ":" .. tostring(actual_tokens)
    redis.call('ZADD', KEYS[1], score, new_val)
end
return 1
"""


@dataclass
class BudgetReservation:
    key: str
    window_start: datetime
    units: int
    settled: bool = False
    reservation_id: str = ""
    lock_wait_ms: float = 0.0
    sql_execution_ms: float = 0.0
    pool_wait_ms: float = 0.0
    total_duration_ms: float = 0.0


@dataclass
class RateLimiterContentionRecord:
    scope: str
    lock_wait_ms: float = 0.0
    sql_execution_ms: float = 0.0
    pool_wait_ms: float = 0.0
    total_duration_ms: float = 0.0
    rate_limited: bool = False
    pool_refusal: bool = False


_BUDGET_METRICS: list[RateLimiterContentionRecord] = []


def get_budget_metrics() -> list[RateLimiterContentionRecord]:
    return list(_BUDGET_METRICS)


def clear_budget_metrics() -> None:
    _BUDGET_METRICS.clear()


def record_budget_metric(
    scope: str,
    lock_wait_ms: float = 0.0,
    sql_execution_ms: float = 0.0,
    pool_wait_ms: float = 0.0,
    total_duration_ms: float = 0.0,
    rate_limited: bool = False,
    pool_refusal: bool = False,
) -> None:
    _BUDGET_METRICS.append(
        RateLimiterContentionRecord(
            scope=scope,
            lock_wait_ms=lock_wait_ms,
            sql_execution_ms=sql_execution_ms,
            pool_wait_ms=pool_wait_ms,
            total_duration_ms=total_duration_ms,
            rate_limited=rate_limited,
            pool_refusal=pool_refusal,
        )
    )


def budget_key(scope):
    return hashlib.sha256(("provider:" + scope).encode()).hexdigest()


def daily_start(now):
    return (
        now.astimezone(ZoneInfo("America/Los_Angeles"))
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .astimezone(UTC)
    )


def check_limits(recent_requests, recent_units, daily_requests, day_units, units, rpm, tpm, rpd, daily_units):
    return not (
        (rpm and recent_requests + 1 > rpm)
        or (tpm and recent_units + units > tpm)
        or (rpd and daily_requests + 1 > rpd)
        or (daily_units and day_units + units > daily_units)
    )


class InMemoryRateLimiter:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._minute_windows: dict[str, deque] = {}
        self._day_windows: dict[str, dict[str, dict[str, int]]] = {}

    def _prune(self, key: str, cutoff: float):
        if key in self._minute_windows:
            q = self._minute_windows[key]
            while q and q[0][0] <= cutoff:
                q.popleft()

    async def reserve(
        self,
        key: str,
        units: int,
        rpm: int,
        tpm: int,
        rpd: int,
        daily_units: int,
        now_ts: float | None = None,
        day_key: str | None = None,
    ):
        ts = time.time() if now_ts is None else now_ts
        cutoff = ts - 60.0
        d_key = day_key or str(datetime.now(UTC).date())
        async with self._lock:
            if key not in self._minute_windows:
                self._minute_windows[key] = deque()
            if key not in self._day_windows:
                self._day_windows[key] = {}
            if d_key not in self._day_windows[key]:
                self._day_windows[key][d_key] = {"reqs": 0, "tokens": 0}

            self._prune(key, cutoff)
            minute_queue = self._minute_windows[key]
            minute_reqs = len(minute_queue)
            minute_tokens = sum(item[1] for item in minute_queue)

            day_data = self._day_windows[key][d_key]
            day_reqs = day_data["reqs"]
            day_tokens = day_data["tokens"]

            allowed = check_limits(minute_reqs, minute_tokens, day_reqs, day_tokens, units, rpm, tpm, rpd, daily_units)
            if not allowed:
                return False, minute_reqs, minute_tokens, day_reqs, day_tokens, None

            res_id = str(uuid4())
            minute_queue.append((ts, units, res_id))
            day_data["reqs"] += 1
            day_data["tokens"] += units
            return True, minute_reqs + 1, minute_tokens + units, day_data["reqs"], day_data["tokens"], res_id

    async def settle(self, key: str, res_id: str, old_units: int, actual_tokens: int, day_key: str | None = None):
        d_key = day_key or str(datetime.now(UTC).date())
        delta = actual_tokens - old_units
        async with self._lock:
            if key in self._day_windows:
                target_key = (
                    d_key
                    if d_key in self._day_windows[key]
                    else (next(iter(self._day_windows[key])) if len(self._day_windows[key]) == 1 else None)
                )
                if target_key and target_key in self._day_windows[key]:
                    day_data = self._day_windows[key][target_key]
                    day_data["tokens"] = max(0, day_data["tokens"] + delta)
            if key in self._minute_windows:
                q = self._minute_windows[key]
                for idx, (ts, _tokens, r_id) in enumerate(q):
                    if r_id == res_id:
                        q[idx] = (ts, max(0, actual_tokens), r_id)
                        break

    def clear(self):
        self._minute_windows.clear()
        self._day_windows.clear()


class RedisRateLimiterCoordinator:
    def __init__(self):
        self.in_memory = InMemoryRateLimiter()
        self._redis = None
        self._redis_failed = False
        self._redis_retry_at = 0.0
        self._client_override = None

    def set_redis_client_override(self, client):
        self._client_override = client
        self._redis_failed = False

    def clear_overrides(self):
        self._client_override = None
        self._redis_failed = False
        self._redis = None
        self.in_memory.clear()

    async def get_redis_client(self):
        if self._client_override is not None:
            return self._client_override
        if not settings.REDIS_URL:
            return None
        if self._redis_failed and time.monotonic() < self._redis_retry_at:
            return None
        if self._redis is None:
            try:
                import redis.asyncio as aioredis

                client = aioredis.from_url(
                    settings.REDIS_URL,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_connect_timeout=0.1,
                    socket_timeout=0.1,
                )
                await client.ping()
                self._redis = client
                self._redis_failed = False
            except Exception:
                self._redis_failed = True
                self._redis_retry_at = time.monotonic() + 30.0
                self._redis = None
        return self._redis

    async def reserve(
        self, scope: str, units: int, rpm: int, tpm: int, rpd: int, daily_units: int
    ) -> BudgetReservation:
        start_time = time.perf_counter()
        now_dt = datetime.now(UTC)
        now_ts = now_dt.timestamp()
        key = budget_key(scope)
        d_start = daily_start(now_dt)
        day_str = d_start.strftime("%Y%m%d")
        minute_key = f"voice:ratelimit:minute:{key}"
        day_key = f"voice:ratelimit:day:{key}:{day_str}"

        client = await self.get_redis_client()
        used_redis = False
        allowed = False
        res_id = None
        m_req, m_tok, d_req, d_tok = 0, 0, 0, 0

        if client is not None:
            try:
                eval_res_id = str(uuid4())
                res = await client.eval(
                    RESERVE_LUA_SCRIPT,
                    2,
                    minute_key,
                    day_key,
                    str(now_ts),
                    str(max(0, int(units))),
                    str(max(0, int(rpm))),
                    str(max(0, int(tpm))),
                    str(max(0, int(rpd))),
                    str(max(0, int(daily_units))),
                    eval_res_id,
                )
                if isinstance(res, (list, tuple)) and len(res) >= 5:
                    allowed = bool(res[0] == 1)
                    m_req, m_tok, d_req, d_tok = res[1], res[2], res[3], res[4]
                    res_id = eval_res_id if allowed else None
                    used_redis = True
            except Exception as exc:
                logger.warning("Redis rate limiter error, falling back to in-memory: %s", exc)
                self._redis_failed = True
                client = None

        if not used_redis:
            allowed, m_req, m_tok, d_req, d_tok, res_id = await self.in_memory.reserve(
                key=key,
                units=max(0, int(units)),
                rpm=rpm,
                tpm=tpm,
                rpd=rpd,
                daily_units=daily_units,
                now_ts=now_ts,
                day_key=day_str,
            )

        duration_ms = (time.perf_counter() - start_time) * 1000.0

        if not allowed:
            logger.warning(
                "Provider budget refused scope=%s minute_requests=%s minute_units=%s requested_units=%s rpm=%s tpm=%s daily_requests=%s rpd=%s",
                scope,
                m_req,
                m_tok,
                units,
                rpm,
                tpm,
                d_req,
                rpd,
            )
            record_budget_metric(
                scope=scope,
                lock_wait_ms=0.0,
                sql_execution_ms=0.0,
                pool_wait_ms=0.0,
                total_duration_ms=duration_ms,
                rate_limited=True,
            )
            raise HTTPException(
                429,
                "Voice provider allowance is busy or exhausted. Please try again later.",
                headers={"Retry-After": "60"},
            )

        record_budget_metric(
            scope=scope,
            lock_wait_ms=0.0,
            sql_execution_ms=0.0,
            pool_wait_ms=0.0,
            total_duration_ms=duration_ms,
        )

        return BudgetReservation(
            key=key,
            window_start=now_dt.replace(microsecond=0),
            units=max(0, int(units)),
            settled=False,
            reservation_id=res_id or str(uuid4()),
            lock_wait_ms=0.0,
            sql_execution_ms=0.0,
            pool_wait_ms=0.0,
            total_duration_ms=duration_ms,
        )

    async def settle(self, reservation: BudgetReservation, actual_tokens: int):
        if not isinstance(reservation, BudgetReservation) or reservation.settled or actual_tokens <= 0:
            return
        start_time = time.perf_counter()
        now_dt = datetime.now(UTC)
        d_start = daily_start(now_dt)
        day_str = d_start.strftime("%Y%m%d")
        minute_key = f"voice:ratelimit:minute:{reservation.key}"
        day_key = f"voice:ratelimit:day:{reservation.key}:{day_str}"

        client = await self.get_redis_client()
        settled_redis = False

        if client is not None:
            try:
                await client.eval(
                    SETTLE_LUA_SCRIPT,
                    2,
                    minute_key,
                    day_key,
                    reservation.reservation_id,
                    str(reservation.units),
                    str(int(actual_tokens)),
                )
                settled_redis = True
            except Exception as exc:
                logger.warning("Redis settlement error, falling back to in-memory: %s", exc)
                self._redis_failed = True
                client = None

        if not settled_redis:
            day_target = day_str
            windows = self.in_memory._day_windows.get(reservation.key)
            if windows is not None and day_str not in windows:
                if reservation.window_start:
                    alt_key = reservation.window_start.strftime("%Y%m%d")
                    if alt_key in windows:
                        day_target = alt_key
                if day_target not in windows and len(windows) == 1:
                    day_target = next(iter(windows))
            await self.in_memory.settle(
                key=reservation.key,
                res_id=reservation.reservation_id,
                old_units=reservation.units,
                actual_tokens=int(actual_tokens),
                day_key=day_target,
            )

        reservation.settled = True
        duration_ms = (time.perf_counter() - start_time) * 1000.0
        record_budget_metric(
            scope=f"settle:{reservation.key}",
            lock_wait_ms=0.0,
            sql_execution_ms=0.0,
            pool_wait_ms=0.0,
            total_duration_ms=duration_ms,
        )

    async def usage(self, scope: str) -> dict[str, int]:
        now_dt = datetime.now(UTC)
        key = budget_key(scope)
        day_str = daily_start(now_dt).strftime("%Y%m%d")
        client = await self.get_redis_client()
        if client is not None:
            try:
                cutoff = now_dt.timestamp() - 60.0
                entries = await client.zrangebyscore(f"voice:ratelimit:minute:{key}", cutoff, "+inf")
                day = await client.hgetall(f"voice:ratelimit:day:{key}:{day_str}") or {}
                minute_units = 0
                for entry in entries:
                    _, _, units = str(entry).partition(":")
                    minute_units += int(units) if units.isdigit() else 0
                return {
                    "minute_requests": len(entries),
                    "minute_units": minute_units,
                    "day_requests": int(day.get("reqs") or 0),
                    "day_units": int(day.get("tokens") or 0),
                }
            except Exception:
                logger.debug("Budget usage read failed for %s", scope, exc_info=True)
        cutoff = time.time() - 60.0
        minute = [item for item in self.in_memory._minute_windows.get(key, ()) if item[0] > cutoff]
        day = self.in_memory._day_windows.get(key, {}).get(day_str) or self.in_memory._day_windows.get(key, {}).get(
            str(now_dt.date()), {}
        )
        return {
            "minute_requests": len(minute),
            "minute_units": sum(item[1] for item in minute),
            "day_requests": int(day.get("reqs", 0)),
            "day_units": int(day.get("tokens", 0)),
        }


coordinator = RedisRateLimiterCoordinator()


async def reserve_budget(scope, units=0, *, rpm=0, tpm=0, rpd=0, daily_units=0, db=None):
    return await coordinator.reserve(
        scope=scope,
        units=units,
        rpm=rpm,
        tpm=tpm,
        rpd=rpd,
        daily_units=daily_units,
    )


async def settle_llm(reservation, actual_tokens):
    await coordinator.settle(reservation, actual_tokens)


def estimate_llm_tokens(input_characters: int, max_completion_tokens: int) -> int:
    return max(1, int(input_characters)) + 512 + max(0, int(max_completion_tokens))


class OfflineTokenizer:
    def encode(self, text: str, disallowed_special: tuple = ()) -> list[int]:
        return [0] * max(1, math.ceil(len(text) / 3.75))


@lru_cache(maxsize=1)
def voice_tokenizer():
    try:
        import tiktoken

        return tiktoken.get_encoding("o200k_harmony")
    except Exception:
        return OfflineTokenizer()


def reserve_token_count(text: str, provider: str, model: str, output_tokens: int) -> int:
    tokens = len(voice_tokenizer().encode(text, disallowed_special=()))
    return math.ceil(tokens * 1.2) + 512 + output_tokens


GEMINI_FREE_TIER_LIMITS: dict[str, tuple[int, int, int]] = {
    "gemini-3.5-flash-lite": (15, 250000, 500),
    "gemini-3.1-flash-lite": (15, 250000, 500),
}


def gemini_model_limits(model: str) -> tuple[int, int, int]:
    known = GEMINI_FREE_TIER_LIMITS.get((model or "").strip().lower())
    if known is None:
        return settings.VOICE_GEMINI_RPM, settings.VOICE_GEMINI_TPM, settings.VOICE_GEMINI_RPD
    return known


def llm_limit_config(provider: str, model: str) -> tuple[str, int, int, int, int]:
    normalized = (provider or "").strip().lower()
    if normalized == "groq":
        return (
            f"groq:{model}",
            min(settings.VOICE_GROQ_RPM, 30),
            min(settings.VOICE_GROQ_TPM, 8000),
            min(settings.VOICE_GROQ_RPD, 1000),
            settings.VOICE_GROQ_MAX_COMPLETION_TOKENS,
        )
    if normalized == "gemini":
        rpm, tpm, rpd = gemini_model_limits(model)
        return (f"gemini:{model}", rpm, tpm, rpd, settings.VOICE_LLM_MAX_OUTPUT_TOKENS)
    raise HTTPException(503, "Voice LLM provider is not configured")


async def reserve_llm(
    input_characters: int | str,
    *,
    provider: str | None = None,
    model: str | None = None,
    max_completion_tokens: int | None = None,
):
    selected_provider = (provider or settings.PRIMARY_LLM_PROVIDER).strip().lower()
    selected_model = model or (settings.GROQ_MODEL if selected_provider == "groq" else settings.GEMINI_MODEL)
    scope, rpm, tpm, rpd, default_output = llm_limit_config(selected_provider, selected_model)
    if min(rpm, tpm, rpd) <= 0:
        raise HTTPException(503, f"{selected_provider.title()} voice limits are not configured")
    output = max_completion_tokens or default_output
    units = (
        reserve_token_count(input_characters, selected_provider, selected_model, output)
        if isinstance(input_characters, str)
        else estimate_llm_tokens(input_characters, output)
    )
    return await reserve_budget(
        scope,
        units,
        rpm=rpm,
        tpm=tpm,
        rpd=rpd,
        daily_units=settings.VOICE_GROQ_TPD if selected_provider == "groq" else 0,
    )
