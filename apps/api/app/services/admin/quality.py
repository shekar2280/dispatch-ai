from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.usage_cost import UsageCost
from app.schemas.admin import LatencyPoint, ModelBreakdown, Percentiles, RangeKey, VoiceQuality
from app.services.admin.common import (
    bucket_floor,
    calls_between,
    outcome_key,
    percentile,
    ratio,
    reason_kind,
    telemetry_turns,
    to_row,
    window,
    worst_turn_ms,
)
from app.services.voice.observability.telemetry import LATENCY_TARGETS_MS

STAGES = ("stt_latency_ms", "eou_delay_ms", "llm_latency_ms", "tts_latency_ms", "total_latency_ms")
EARLY_HANGUP_SECONDS = 20


def stage_percentiles(values: list[float], target: int | None) -> Percentiles:
    ordered = sorted(values)
    within = round(sum(1 for v in ordered if v < target) / len(ordered) * 100, 1) if ordered and target else None
    return Percentiles(
        samples=len(ordered),
        p50=percentile(ordered, 0.5),
        p95=percentile(ordered, 0.95),
        p99=percentile(ordered, 0.99),
        target_ms=target,
        within_target_pct=within,
    )


async def get_voice_quality(db: AsyncSession, range_key: RangeKey) -> VoiceQuality:
    w = window(range_key)
    rows = await calls_between(db, w.start, w.end)
    ended = [(c, n) for c, n in rows if c.ended_at is not None]

    stage_values: dict[str, list[float]] = {stage: [] for stage in STAGES}
    series_values: dict = {at: [] for at in w.buckets()}
    models: dict[tuple[str, str], dict] = {}
    languages: dict[str, int] = {}
    quality_events: dict[str, int] = {}
    prompt_tokens = completion_tokens = 0
    with_telemetry = 0

    model_usd_rows = (
        await db.execute(
            select(UsageCost.provider, UsageCost.sku, func.coalesce(func.sum(UsageCost.amount_usd), 0))
            .where(UsageCost.component == "llm", UsageCost.occurred_at >= w.start, UsageCost.occurred_at < w.end)
            .group_by(UsageCost.provider, UsageCost.sku)
        )
    ).all()
    model_usd_map = {(prov, sku): float(amt or 0) for prov, sku, amt in model_usd_rows}

    for call, _ in ended:
        if call.language:
            languages[call.language] = languages.get(call.language, 0) + 1
        telemetry = call.telemetry if isinstance(call.telemetry, dict) else None
        if not telemetry:
            continue
        with_telemetry += 1
        prompt_tokens += int(telemetry.get("prompt_tokens") or 0)
        completion_tokens += int(telemetry.get("completion_tokens") or 0)
        for qe in telemetry.get("quality_events") or []:
            if isinstance(qe, dict) and qe.get("type"):
                qtype = str(qe["type"])
                quality_events[qtype] = quality_events.get(qtype, 0) + 1
        at = bucket_floor(call.started_at, w.bucket)
        for turn in telemetry_turns(telemetry):
            for stage in STAGES:
                value = turn.get(stage)
                if isinstance(value, (int, float)) and value >= 0:
                    stage_values[stage].append(float(value))
                    if stage == "total_latency_ms" and at in series_values:
                        series_values[at].append(float(value))
        for req in telemetry.get("llm_requests") or []:
            if not isinstance(req, dict):
                continue
            key = (str(req.get("provider") or "unknown"), str(req.get("model") or "unknown"))
            entry = models.setdefault(
                key,
                {
                    "latencies": [],
                    "requests": 0,
                    "prompt": 0,
                    "cached": 0,
                    "completion": 0,
                    "thinking": 0,
                    "retries": 0,
                    "cancelled": 0,
                },
            )
            entry["requests"] += 1
            entry["prompt"] += int(req.get("prompt_tokens") or 0)
            entry["cached"] += int(req.get("cached_tokens") or 0)
            entry["completion"] += int(req.get("completion_tokens") or 0)
            rt = req.get("thinking_tokens")
            if rt is None and isinstance(req.get("reasoning_tokens"), int):
                rt = req.get("reasoning_tokens")
            entry["thinking"] += int(rt or 0)
            entry["retries"] += 1 if req.get("is_retry") else 0
            entry["cancelled"] += 1 if req.get("status") == "cancelled" else 0
            if isinstance(req.get("latency_ms"), (int, float)):
                entry["latencies"].append(float(req["latency_ms"]))

    outcomes: dict[str, int] = {}
    reasons: dict[str, int] = {}
    early_hangups = 0
    for call, _ in ended:
        key = outcome_key(call)
        outcomes[key] = outcomes.get(key, 0) + 1
        reason = call.end_reason or "unknown"
        reasons[reason] = reasons.get(reason, 0) + 1
        if (call.duration_seconds or 0) < EARLY_HANGUP_SECONDS and call.outcome is None:
            early_hangups += 1

    total = len(ended)
    worst = sorted(
        [(c, n) for c, n in ended if worst_turn_ms(c.telemetry) is not None],
        key=lambda pair: worst_turn_ms(pair[0].telemetry) or 0,
        reverse=True,
    )[:10]

    return VoiceQuality(
        range=range_key,
        bucket=w.bucket,
        calls=total,
        calls_with_telemetry=with_telemetry,
        stages={stage: stage_percentiles(stage_values[stage], LATENCY_TARGETS_MS.get(stage)) for stage in STAGES},
        total_series=[
            LatencyPoint(
                at=at,
                p50=percentile(sorted(values), 0.5),
                p95=percentile(sorted(values), 0.95),
                samples=len(values),
            )
            for at, values in series_values.items()
        ],
        outcomes=outcomes,
        rates={
            "booking": ratio(outcomes.get("booking", 0), total),
            "transfer": ratio(outcomes.get("transferred", 0), total),
            "failed": ratio(outcomes.get("failed", 0), total),
            "early_hangup": ratio(early_hangups, total),
            "emergency": ratio(outcomes.get("emergency", 0), total),
        },
        end_reasons=[
            {"reason": reason, "count": count, "kind": reason_kind(reason) or "unknown"}
            for reason, count in sorted(reasons.items(), key=lambda kv: kv[1], reverse=True)
        ],
        languages=languages,
        quality_events=quality_events,
        models=[
            ModelBreakdown(
                provider=provider,
                model=model,
                requests=entry["requests"],
                p50_ms=percentile(sorted(entry["latencies"]), 0.5),
                p95_ms=percentile(sorted(entry["latencies"]), 0.95),
                prompt_tokens=entry["prompt"],
                cached_tokens=entry["cached"],
                completion_tokens=entry["completion"],
                thinking_tokens=entry["thinking"],
                actual_usd=round(model_usd_map.get((provider, model), 0.0), 4),
                retries=entry["retries"],
                cancelled=entry["cancelled"],
            )
            for (provider, model), entry in sorted(models.items(), key=lambda kv: kv[1]["requests"], reverse=True)
        ],
        worst_calls=[to_row(c, n) for c, n in worst],
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )
