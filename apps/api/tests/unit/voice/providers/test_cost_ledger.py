import pytest

from app.services.voice.providers.cost_ledger import (
    CallUsageRecord,
    ProviderSubsidyLedger,
    calculate_call_cost,
    can_admit_call,
    check_budget_threshold,
    select_stt_provider_with_cost_policy,
)


def test_deepgram_preferred_while_subsidy_available():
    ledger = ProviderSubsidyLedger(initial_deepgram_subsidy_usd=50.0)
    assert ledger.is_deepgram_subsidy_available() is True

    provider, reason = select_stt_provider_with_cost_policy(
        language="hi",
        subsidy_available=ledger.is_deepgram_subsidy_available(),
        deepgram_available=True,
    )
    assert provider == "deepgram"
    assert reason == "preferred_deepgram_subsidy_active"


def test_deepgram_remains_the_provider_after_subsidy_is_exhausted():
    ledger = ProviderSubsidyLedger(initial_deepgram_subsidy_usd=1.0)
    consumed = ledger.consume_subsidy(1.0)
    assert consumed == 1.0
    assert ledger.is_deepgram_subsidy_available() is False

    provider, reason = select_stt_provider_with_cost_policy(
        language="hi",
        subsidy_available=ledger.is_deepgram_subsidy_available(),
        deepgram_available=True,
    )
    assert provider == "deepgram"
    assert reason == "deepgram_subsidy_exhausted"


def test_languages_without_a_voice_do_not_select_another_provider():
    ledger = ProviderSubsidyLedger(initial_deepgram_subsidy_usd=100.0)
    for lang in ["pa", "ml", "od"]:
        provider, reason = select_stt_provider_with_cost_policy(
            language=lang,
            subsidy_available=ledger.is_deepgram_subsidy_available(),
            deepgram_available=True,
        )
        assert provider == "deepgram"
        assert reason == "preferred_deepgram_subsidy_active"


def test_no_speech_provider_fallback_is_selected_when_deepgram_is_unavailable():
    provider, reason = select_stt_provider_with_cost_policy(
        language="en",
        subsidy_available=True,
        deepgram_available=False,
    )
    assert provider == "deepgram"
    assert reason == "deepgram_service_unavailable"


def test_cost_calculation_and_subsidy_application():
    ledger = ProviderSubsidyLedger(initial_deepgram_subsidy_usd=10.0)
    usage = CallUsageRecord(
        stt_seconds=60.0,
        stt_provider="deepgram",
        tts_characters=500,
        tts_provider="deepgram",
        prompt_tokens=1000,
        completion_tokens=200,
        telephony_seconds=60.0,
    )
    estimate = calculate_call_cost(usage, ledger=ledger, route_reason="deepgram_active")
    assert estimate.deepgram_cost_usd > 0.0
    assert estimate.total_estimated_usd > 0.0
    assert estimate.deepgram_subsidy_applied_usd == estimate.deepgram_cost_usd
    assert estimate.cash_due_usd == pytest.approx(estimate.llm_cost_usd + estimate.telephony_cost_usd, rel=1e-3)

    data = estimate.to_dict()
    assert "deepgram_cost_usd" in data
    assert "total_estimated_usd" in data
    assert data["route_reason"] == "deepgram_active"


def test_non_deepgram_speech_usage_is_not_counted_as_deepgram():
    usage = CallUsageRecord(
        stt_seconds=120.0,
        stt_provider="unavailable",
        tts_characters=1000,
        tts_provider="unavailable",
        prompt_tokens=500,
        completion_tokens=100,
        telephony_seconds=120.0,
    )
    estimate = calculate_call_cost(usage, ledger=None, route_reason="provider_unavailable")
    assert estimate.deepgram_cost_usd == 0.0
    assert estimate.deepgram_subsidy_applied_usd == 0.0
    assert estimate.cash_due_usd == estimate.total_estimated_usd


def test_threshold_alerts_are_deterministic():
    budget = 100.0
    assert check_budget_threshold(45.0, budget) is None
    assert check_budget_threshold(50.0, budget) == 50
    assert check_budget_threshold(65.0, budget) == 50
    assert check_budget_threshold(70.0, budget) == 70
    assert check_budget_threshold(85.0, budget) == 70
    assert check_budget_threshold(90.0, budget) == 90
    assert check_budget_threshold(99.0, budget) == 90
    assert check_budget_threshold(110.0, budget) == 90


def test_budget_admission_and_emergency_bypass():
    admitted, reason = can_admit_call(current_spent_usd=99.60, daily_budget_usd=100.0, reservation_usd=0.50)
    assert admitted is False
    assert reason == "daily_budget_exceeded"

    admitted_emerg, reason_emerg = can_admit_call(current_spent_usd=150.0, daily_budget_usd=100.0, is_emergency=True)
    assert admitted_emerg is True
    assert reason_emerg == "emergency_bypass"

    admitted_ok, reason_ok = can_admit_call(current_spent_usd=50.0, daily_budget_usd=100.0, reservation_usd=0.50)
    assert admitted_ok is True
    assert reason_ok == "admitted"
