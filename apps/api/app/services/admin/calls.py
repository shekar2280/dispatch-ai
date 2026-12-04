from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.schemas.admin import (
    CallDetail,
    CallPage,
    LatencyTurn,
    LlmRequest,
    ProviderError,
    RangeKey,
    TranscriptTurn,
    UsageCostRow,
)
from app.services.admin.common import (
    CONVERSATION_ISSUE_REASONS,
    SYSTEM_FAILURE_REASONS,
    flag_reasons,
    telemetry_turns,
    to_row,
    window,
)
from app.services.infra.storage import sign_call_recording
from app.services.voice.observability.telemetry import LATENCY_TARGETS_MS

FLAG_SCAN_CAP = 2000


def _int(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


async def list_calls(
    db: AsyncSession,
    *,
    range_key: RangeKey,
    org_id: UUID | None = None,
    outcome: str | None = None,
    end_reason: str | None = None,
    flagged: bool = False,
    live: bool = False,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> CallPage:
    w = window(range_key)
    filters = [] if live else [Call.started_at >= w.start]
    if live:
        filters.append(Call.ended_at.is_(None))
    if org_id:
        filters.append(Call.org_id == org_id)
    if outcome == "none":
        filters.append(Call.outcome.is_(None))
    elif outcome:
        filters.append(Call.outcome == outcome)
    if end_reason:
        filters.append(Call.end_reason == end_reason)
    if q and q.strip():
        term = q.strip()
        filters.append(or_(Call.caller_phone.ilike(f"%{term}%"), cast(Call.id, String).ilike(f"{term.lower()}%")))

    base = (
        select(Call, Organization.name)
        .join(Organization, Call.org_id == Organization.id)
        .where(*filters)
        .order_by(Call.started_at.desc())
    )
    now = datetime.now(UTC)

    if flagged:
        candidates = (
            await db.execute(
                base.where(
                    or_(
                        Call.end_reason.in_(SYSTEM_FAILURE_REASONS | CONVERSATION_ISSUE_REASONS),
                        Call.outcome == "other",
                        Call.telemetry.is_not(None),
                    )
                ).limit(FLAG_SCAN_CAP)
            )
        ).all()
        matching = [(call, name) for call, name in candidates if flag_reasons(call)]
        page = matching[offset : offset + limit]
        return CallPage(
            items=[to_row(call, name, now) for call, name in page], total=len(matching), limit=limit, offset=offset
        )

    total = await db.scalar(
        select(func.count(Call.id)).select_from(Call).join(Organization, Call.org_id == Organization.id).where(*filters)
    )
    rows = (await db.execute(base.limit(limit).offset(offset))).all()
    return CallPage(
        items=[to_row(call, name, now) for call, name in rows], total=int(total or 0), limit=limit, offset=offset
    )


async def get_call_detail(db: AsyncSession, call_id: UUID) -> CallDetail | None:
    row = (
        await db.execute(
            select(Call, Organization.name).join(Organization, Call.org_id == Organization.id).where(Call.id == call_id)
        )
    ).first()
    if not row:
        return None
    call, org_name = row
    telemetry = call.telemetry if isinstance(call.telemetry, dict) else {}

    recording_url = None
    if call.recording_path and call.audio_purged_at is None:
        try:
            recording_url = await sign_call_recording(call.recording_path, call.org_id, call.id)
        except Exception:
            recording_url = None

    transcript = [
        TranscriptTurn(role=str(t.get("role") or "unknown"), text=str(t.get("text") or ""), at=t.get("at"))
        for t in (call.transcript if isinstance(call.transcript, list) else [])
        if isinstance(t, dict)
    ]
    latency_turns = [
        LatencyTurn(
            speech_id=str(t.get("speech_id") or index),
            stt_latency_ms=_int(t.get("stt_latency_ms")),
            eou_delay_ms=_int(t.get("eou_delay_ms")),
            llm_latency_ms=_int(t.get("llm_latency_ms")),
            tts_latency_ms=_int(t.get("tts_latency_ms")),
            total_latency_ms=_int(t.get("total_latency_ms")),
            prompt_tokens=_int(t.get("prompt_tokens")),
            completion_tokens=_int(t.get("completion_tokens")),
        )
        for index, t in enumerate(telemetry_turns(telemetry))
    ]
    llm_requests = [
        LlmRequest(
            request_id=r.get("request_id"),
            provider=r.get("provider"),
            model=r.get("model"),
            workflow_stage=r.get("workflow_stage"),
            prompt_tokens=_int(r.get("prompt_tokens")) or 0,
            completion_tokens=_int(r.get("completion_tokens")) or 0,
            latency_ms=_int(r.get("latency_ms")),
            status=r.get("status"),
            is_retry=bool(r.get("is_retry")),
            tool_names=[str(n) for n in (r.get("tool_names") or []) if n],
        )
        for r in (telemetry.get("llm_requests") or [])
        if isinstance(r, dict)
    ]
    provider_errors = [
        ProviderError(
            category=e.get("category"),
            recoverable=bool(e.get("recoverable")),
            status_code=_int(e.get("status_code")),
            sanitized_message=e.get("sanitized_message"),
        )
        for e in (telemetry.get("provider_errors") or [])
        if isinstance(e, dict)
    ]
    cost_rows = (
        await db.scalars(select(UsageCost).where(UsageCost.call_id == call.id).order_by(UsageCost.occurred_at.asc()))
    ).all()
    cost_lines = [
        UsageCostRow(
            id=r.id,
            call_id=r.call_id,
            org_id=r.org_id,
            occurred_at=r.occurred_at,
            provider=r.provider,
            component=r.component,
            sku=r.sku,
            unit=r.unit,
            quantity=float(r.quantity or 0),
            unit_price_usd=float(r.unit_price_usd) if r.unit_price_usd is not None else None,
            amount=float(r.amount) if r.amount is not None else None,
            currency=r.currency,
            amount_usd=float(r.amount_usd) if r.amount_usd is not None else None,
            source=r.source,
            status=r.status,
            provider_ref=r.provider_ref,
            attempts=int(r.attempts or 0),
            fx_missing=bool(isinstance(r.raw, dict) and r.raw.get("fx_missing")),
        )
        for r in cost_rows
    ]
    total_cost_usd = round(sum(float(r.amount_usd or 0) for r in cost_rows if r.amount_usd is not None), 6)
    base = to_row(call, org_name)
    return CallDetail(
        **base.model_dump(),
        reserved_seconds=call.reserved_seconds,
        summary=call.summary,
        appointment_id=call.appointment_id,
        transferred_at=call.transferred_at,
        transcript=transcript,
        recording_url=recording_url,
        audio_purged=call.audio_purged_at is not None,
        latency_turns=latency_turns,
        llm_requests=llm_requests,
        provider_errors=provider_errors,
        quality_events=[e for e in (telemetry.get("quality_events") or []) if isinstance(e, dict)],
        disconnect_reason=telemetry.get("disconnect_reason"),
        prompt_tokens=_int(telemetry.get("prompt_tokens")) or 0,
        completion_tokens=_int(telemetry.get("completion_tokens")) or 0,
        cost_lines=cost_lines,
        cost_status=call.cost_status or "pending",
        total_cost_usd=total_cost_usd,
        language=call.language,
        twilio_call_sid=call.twilio_call_sid,
        twilio_child_sid=call.twilio_child_sid,
        has_telemetry=bool(telemetry),
        latency_targets_ms=dict(LATENCY_TARGETS_MS),
    )
