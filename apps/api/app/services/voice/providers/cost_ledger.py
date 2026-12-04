import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("dispatch.voice.cost_ledger")

DEEPGRAM_STT_PER_SECOND = 0.000072
DEEPGRAM_TTS_PER_CHAR = 0.000015
TELEPHONY_PER_SECOND = 0.000067
LLM_PROMPT_TOKEN_RATE = 0.0000005
LLM_COMPLETION_TOKEN_RATE = 0.0000015

ALERT_THRESHOLDS = (90, 70, 50)
DEFAULT_PER_CALL_RESERVATION_USD = 0.50


@dataclass
class CallUsageRecord:
    stt_seconds: float = 0.0
    stt_provider: str = "deepgram"
    tts_characters: int = 0
    tts_provider: str = "deepgram"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    telephony_seconds: float = 0.0


@dataclass(frozen=True)
class CallCostEstimate:
    deepgram_cost_usd: float
    llm_cost_usd: float
    telephony_cost_usd: float
    total_estimated_usd: float
    deepgram_subsidy_applied_usd: float
    cash_due_usd: float
    route_reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "deepgram_cost_usd": round(self.deepgram_cost_usd, 4),
            "llm_cost_usd": round(self.llm_cost_usd, 4),
            "telephony_cost_usd": round(self.telephony_cost_usd, 4),
            "total_estimated_usd": round(self.total_estimated_usd, 4),
            "deepgram_subsidy_applied_usd": round(self.deepgram_subsidy_applied_usd, 4),
            "cash_due_usd": round(self.cash_due_usd, 4),
            "route_reason": self.route_reason,
        }


class ProviderSubsidyLedger:
    def __init__(self, initial_deepgram_subsidy_usd: float = 100.0):
        self._subsidy_balance_usd = max(0.0, float(initial_deepgram_subsidy_usd))

    @property
    def deepgram_subsidy_balance_usd(self) -> float:
        return self._subsidy_balance_usd

    def is_deepgram_subsidy_available(self) -> bool:
        return self._subsidy_balance_usd > 0.001

    def set_subsidy_balance(self, amount_usd: float) -> None:
        self._subsidy_balance_usd = max(0.0, float(amount_usd))

    def consume_subsidy(self, amount_usd: float) -> float:
        amount = max(0.0, float(amount_usd))
        applied = min(self._subsidy_balance_usd, amount)
        self._subsidy_balance_usd = max(0.0, self._subsidy_balance_usd - applied)
        return applied


subsidy_ledger = ProviderSubsidyLedger()


def select_stt_provider_with_cost_policy(
    language: str,
    subsidy_available: bool,
    deepgram_available: bool = True,
) -> tuple[str, str]:
    if not deepgram_available:
        return "deepgram", "deepgram_service_unavailable"
    if subsidy_available:
        return "deepgram", "preferred_deepgram_subsidy_active"
    return "deepgram", "deepgram_subsidy_exhausted"


def calculate_call_cost(
    usage: CallUsageRecord,
    ledger: ProviderSubsidyLedger | None = None,
    route_reason: str = "standard_routing",
) -> CallCostEstimate:
    deepgram_stt = usage.stt_seconds * DEEPGRAM_STT_PER_SECOND if usage.stt_provider == "deepgram" else 0.0
    deepgram_tts = usage.tts_characters * DEEPGRAM_TTS_PER_CHAR if usage.tts_provider == "deepgram" else 0.0
    deepgram_total = deepgram_stt + deepgram_tts

    llm_total = (usage.prompt_tokens * LLM_PROMPT_TOKEN_RATE) + (usage.completion_tokens * LLM_COMPLETION_TOKEN_RATE)
    telephony_total = usage.telephony_seconds * TELEPHONY_PER_SECOND

    total_cost = deepgram_total + llm_total + telephony_total

    subsidy_applied = 0.0
    if ledger is not None:
        subsidy_applied = min(ledger.deepgram_subsidy_balance_usd, deepgram_total)

    cash_due = max(0.0, total_cost - subsidy_applied)

    return CallCostEstimate(
        deepgram_cost_usd=deepgram_total,
        llm_cost_usd=llm_total,
        telephony_cost_usd=telephony_total,
        total_estimated_usd=total_cost,
        deepgram_subsidy_applied_usd=subsidy_applied,
        cash_due_usd=cash_due,
        route_reason=route_reason,
    )


def check_budget_threshold(current_spent_usd: float, total_budget_usd: float) -> int | None:
    if total_budget_usd <= 0.0:
        return None
    ratio = current_spent_usd / total_budget_usd
    for threshold in ALERT_THRESHOLDS:
        if ratio >= (threshold / 100.0):
            return threshold
    return None


def can_admit_call(
    current_spent_usd: float,
    daily_budget_usd: float,
    reservation_usd: float = DEFAULT_PER_CALL_RESERVATION_USD,
    is_emergency: bool = False,
) -> tuple[bool, str]:
    if is_emergency:
        return True, "emergency_bypass"
    if daily_budget_usd <= 0.0:
        return True, "unlimited_budget"
    if (current_spent_usd + reservation_usd) > daily_budget_usd:
        return False, "daily_budget_exceeded"
    return True, "admitted"
