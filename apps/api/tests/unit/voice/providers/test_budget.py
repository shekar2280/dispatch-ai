import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import settings
from app.services.voice.providers.budget import (
    BudgetReservation,
    check_limits,
    coordinator,
    estimate_llm_tokens,
    llm_limit_config,
    reserve_budget,
    reserve_token_count,
    settle_llm,
    voice_tokenizer,
)


def test_groq_limits_cap_oversized_environment_settings(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_GROQ_TPM", 30000)
    monkeypatch.setattr(settings, "VOICE_GROQ_RPM", 30)
    monkeypatch.setattr(settings, "VOICE_GROQ_RPD", 1000)
    _, rpm, tpm, rpd, _ = llm_limit_config("groq", "llama-3.3-70b-versatile")
    assert (rpm, tpm, rpd) == (30, 8000, 1000)


def test_each_gemini_model_has_its_own_scope_and_free_tier_limits(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_GEMINI_RPM", 7)
    primary = llm_limit_config("gemini", "gemini-3.5-flash-lite")
    fallback = llm_limit_config("gemini", "gemini-3.1-flash-lite")
    unknown = llm_limit_config("gemini", "gemini-unlisted")
    assert primary[0] != fallback[0]
    assert primary[1:4] == (15, 250000, 500)
    assert fallback[1:4] == (15, 250000, 500)
    assert unknown[1] == 7


def test_multilingual_reservation_includes_bytes_output_and_framing():
    text = "मुझे अपॉइंटमेंट चाहिए"
    assert estimate_llm_tokens(len(text.encode("utf-8")), 128) >= len(text.encode("utf-8")) + 128


def test_minute_and_daily_budget_fail_closed():
    assert not check_limits(1, 5900, 1, 5900, 128, 30, 6000, 1000, 100000)
    assert not check_limits(1, 100, 1, 99900, 128, 30, 6000, 1000, 100000)


def test_real_token_count_does_not_treat_normal_request_bytes_as_tokens():
    text = "You are a clinic receptionist. Ask one question at a time. " * 200
    count = reserve_token_count(text, "groq", "openai/gpt-oss-120b", 512)
    assert count < 8000 < len(text.encode("utf-8"))
    assert count >= len(voice_tokenizer().encode(text)) + 512


def test_concurrent_reserve_atomic_enforcement():
    async def _run():
        coordinator.clear_overrides()
        scope = "atomic-test-" + str(uuid4())

        async def attempt():
            try:
                await reserve_budget(scope, 100, rpm=12, tpm=200000, rpd=400)
                return 1
            except HTTPException as exc:
                if exc.status_code == 429:
                    return 0
                raise

        results = await asyncio.gather(*(attempt() for _ in range(20)))
        assert sum(results) == 12
        assert results.count(0) == 8

    asyncio.run(_run())


def test_sliding_window_rollover():
    async def _run():
        coordinator.clear_overrides()
        scope = "rollover-test-" + str(uuid4())
        base_now = 1700000000.0

        for _ in range(3):
            allowed, _, _, _, _, _ = await coordinator.in_memory.reserve(
                key=scope,
                units=50,
                rpm=3,
                tpm=1000,
                rpd=100,
                daily_units=10000,
                now_ts=base_now,
            )
            assert allowed is True

        allowed_refused, _, _, _, _, _ = await coordinator.in_memory.reserve(
            key=scope,
            units=50,
            rpm=3,
            tpm=1000,
            rpd=100,
            daily_units=10000,
            now_ts=base_now + 10.0,
        )
        assert allowed_refused is False

        allowed_after_rollover, _, _, _, _, _ = await coordinator.in_memory.reserve(
            key=scope,
            units=50,
            rpm=3,
            tpm=1000,
            rpd=100,
            daily_units=10000,
            now_ts=base_now + 61.0,
        )
        assert allowed_after_rollover is True

    asyncio.run(_run())


def test_redis_fallback_when_redis_unavailable():
    async def _run():
        coordinator.clear_overrides()
        scope = "fallback-test-" + str(uuid4())

        failing_redis = AsyncMock()
        failing_redis.eval = AsyncMock(side_effect=ConnectionError("Redis cluster unreachable"))
        coordinator.set_redis_client_override(failing_redis)

        reservation = await reserve_budget(scope, 250, rpm=10, tpm=5000, rpd=100)
        assert isinstance(reservation, BudgetReservation)
        assert reservation.units == 250
        assert reservation.settled is False

        await settle_llm(reservation, 180)
        assert reservation.settled is True

    asyncio.run(_run())


def test_redis_atomic_execution_when_online():
    async def _run():
        coordinator.clear_overrides()
        scope = "redis-online-test-" + str(uuid4())

        mock_redis = AsyncMock()
        mock_redis.eval = AsyncMock(
            side_effect=[
                [1, 1, 300, 1, 300],
                1,
            ]
        )
        coordinator.set_redis_client_override(mock_redis)

        reservation = await reserve_budget(scope, 300, rpm=20, tpm=10000, rpd=500)
        assert isinstance(reservation, BudgetReservation)
        assert reservation.units == 300
        assert mock_redis.eval.await_count == 1

        await settle_llm(reservation, 240)
        assert reservation.settled is True
        assert mock_redis.eval.await_count == 2

    asyncio.run(_run())


def test_reserve_and_settle_without_database_checkout():
    async def _run():
        coordinator.clear_overrides()
        scope = "nodb-test-" + str(uuid4())

        forbidden_db = MagicMock(side_effect=RuntimeError("Database session was forbidden"))

        with patch("app.core.database.AsyncSessionLocal", forbidden_db):
            reservation = await reserve_budget(scope, 150, rpm=10, tpm=5000, rpd=100, db=None)
            assert isinstance(reservation, BudgetReservation)
            assert reservation.units == 150
            assert reservation.pool_wait_ms == 0.0
            assert reservation.lock_wait_ms == 0.0

            await settle_llm(reservation, 120)
            assert reservation.settled is True
            forbidden_db.assert_not_called()

    asyncio.run(_run())


def test_latency_under_twenty_concurrent_turns():
    async def _run():
        coordinator.clear_overrides()
        scope = "latency-test-" + str(uuid4())
        await coordinator.get_redis_client()

        async def turn():
            t0 = time.perf_counter()
            reservation = await reserve_budget(scope, 100, rpm=50, tpm=100000, rpd=1000)
            await settle_llm(reservation, 85)
            return (time.perf_counter() - t0) * 1000.0

        durations = await asyncio.gather(*(turn() for _ in range(20)))
        durations.sort()
        median_lat = durations[len(durations) // 2]
        p95_lat = durations[int(len(durations) * 0.95) - 1]

        assert p95_lat < 5.0
        assert median_lat < 5.0

    asyncio.run(_run())


def test_settle_llm_is_decoupled_from_database():
    from datetime import datetime

    from app.services.voice.providers.budget import (
        BudgetReservation,
        clear_budget_metrics,
        coordinator,
        get_budget_metrics,
        settle_llm,
    )

    async def run():
        coordinator.clear_overrides()
        clear_budget_metrics()
        reservation = BudgetReservation(
            key="test-settle-decoupled",
            window_start=datetime.now(),
            units=5000,
            settled=False,
            reservation_id="res-decoupled-1",
        )
        await coordinator.in_memory.reserve("test-settle-decoupled", 5000, 10, 100000, 100, 100000)
        await settle_llm(reservation, 4200)
        assert reservation.settled is True
        assert any("settle:" in metric.scope for metric in get_budget_metrics())

    asyncio.run(run())
