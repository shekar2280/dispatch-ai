import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.organization import Organization
from app.schemas.admin import CallRow, OutcomeBucket, RangeKey
from app.services.voice.observability.telemetry import LATENCY_TARGETS_MS

RANGE_SPANS: dict[str, timedelta] = {
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}

WINDOW_ROW_CAP = 20_000

SYSTEM_FAILURE_REASONS = frozenset(
    {
        "stt_failure",
        "tts_failure",
        "tts_budget_exhausted",
        "provider_limit",
        "provider_unavailable",
        "service_unavailable",
        "allowance_window_closed",
        "twilio_failed",
    }
)

CONVERSATION_ISSUE_REASONS = frozenset(
    {
        "idle_timeout",
        "time_limit",
        "unintelligible_first_turn",
        "silence_timeout",
        "unsupported_language",
        "disambig_give_up",
        "language_limit",
        "twilio_no_answer",
        "twilio_busy",
        "twilio_canceled",
    }
)

SLOW_TURN_MS = 2 * LATENCY_TARGETS_MS["total_latency_ms"]

OUTCOME_FIELDS = ("booking", "inquiry", "transferred", "emergency", "cancel")


@dataclass(frozen=True)
class Window:
    key: RangeKey
    start: datetime
    end: datetime
    prev_start: datetime
    bucket: str

    def buckets(self) -> list[datetime]:
        step = timedelta(hours=1) if self.bucket == "hour" else timedelta(days=1)
        first = bucket_floor(self.start, self.bucket)
        out = []
        cursor = first
        while cursor < self.end:
            out.append(cursor)
            cursor += step
        return out


def bucket_floor(value: datetime, bucket: str) -> datetime:
    value = aware(value)
    if bucket == "hour":
        return value.replace(minute=0, second=0, microsecond=0)
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def window(key: RangeKey, now: datetime | None = None) -> Window:
    end = aware(now or datetime.now(UTC))
    span = RANGE_SPANS[key]
    start = end - span
    return Window(key=key, start=start, end=end, prev_start=start - span, bucket="hour" if key == "24h" else "day")


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def channel(caller_phone: str | None) -> str:
    return "phone" if (caller_phone or "").startswith("+") else "web"


def reason_kind(reason: str | None) -> str | None:
    if not reason:
        return None
    if reason in SYSTEM_FAILURE_REASONS:
        return "system"
    if reason in CONVERSATION_ISSUE_REASONS:
        return "conversation"
    return "normal"


def telemetry_turns(telemetry: Any) -> list[dict]:
    if not isinstance(telemetry, dict):
        return []
    turns = telemetry.get("turns")
    return [t for t in turns if isinstance(t, dict)] if isinstance(turns, list) else []


def worst_turn_ms(telemetry: Any) -> int | None:
    values = [t.get("total_latency_ms") for t in telemetry_turns(telemetry)]
    values = [int(v) for v in values if isinstance(v, (int, float))]
    return max(values) if values else None


def call_duration(call: Call, now: datetime | None = None) -> int:
    if call.duration_seconds:
        return int(call.duration_seconds)
    if call.ended_at is None and call.started_at:
        return max(0, int(((now or datetime.now(UTC)) - aware(call.started_at)).total_seconds()))
    return 0


def is_failed(call: Call) -> bool:
    return reason_kind(call.end_reason) == "system" or call.outcome == "other"


def flag_reasons(call: Call) -> list[str]:
    flags: list[str] = []
    kind = reason_kind(call.end_reason)
    if kind == "system":
        flags.append("system_failure")
    elif kind == "conversation":
        flags.append("conversation_issue")
    if call.outcome == "other":
        flags.append("task_failed")
    worst = worst_turn_ms(call.telemetry)
    if worst is not None and worst > SLOW_TURN_MS:
        flags.append("slow_turns")
    telemetry = call.telemetry if isinstance(call.telemetry, dict) else {}
    if telemetry.get("provider_errors"):
        flags.append("provider_errors")
    if telemetry.get("quality_events"):
        flags.append("quality_events")
    return flags


def to_row(call: Call, org_name: str, now: datetime | None = None) -> CallRow:
    return CallRow(
        id=call.id,
        org_id=call.org_id,
        org_name=org_name,
        caller_phone=call.caller_phone,
        channel=channel(call.caller_phone),
        started_at=aware(call.started_at),
        ended_at=aware(call.ended_at) if call.ended_at else None,
        live=call.ended_at is None,
        duration_seconds=call_duration(call, now),
        billed_seconds=call.billed_seconds,
        outcome=call.outcome,
        end_reason=call.end_reason,
        worst_turn_ms=worst_turn_ms(call.telemetry),
        flags=flag_reasons(call),
        has_recording=bool(call.recording_path) and call.audio_purged_at is None,
    )


def percentile(sorted_values: list[float], p: float) -> float | None:
    if not sorted_values:
        return None
    index = max(0, math.ceil(len(sorted_values) * p) - 1)
    return float(sorted_values[min(index, len(sorted_values) - 1)])


def outcome_key(call: Call) -> str:
    if is_failed(call):
        return "failed"
    if call.outcome in OUTCOME_FIELDS:
        return call.outcome
    return "no_outcome"


def outcome_series(calls: list[Call], w: Window) -> list[OutcomeBucket]:
    buckets = {at: OutcomeBucket(at=at) for at in w.buckets()}
    for call in calls:
        at = bucket_floor(call.started_at, w.bucket)
        bucket = buckets.get(at)
        if bucket is None:
            continue
        key = outcome_key(call)
        setattr(bucket, key, getattr(bucket, key) + 1)
    return list(buckets.values())


async def calls_between(db: AsyncSession, start: datetime, end: datetime, org_id=None) -> list[tuple[Call, str]]:
    query = (
        select(Call, Organization.name)
        .join(Organization, Call.org_id == Organization.id)
        .where(Call.started_at >= start, Call.started_at < end)
        .order_by(Call.started_at.desc())
        .limit(WINDOW_ROW_CAP)
    )
    if org_id is not None:
        query = query.where(Call.org_id == org_id)
    return [(call, name) for call, name in (await db.execute(query)).all()]


def ratio(numerator: float, denominator: float) -> float:
    return round(numerator / denominator * 100, 1) if denominator else 0.0
