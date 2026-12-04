import logging
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.provider_price import ProviderPrice
from app.models.usage_cost import UsageCost
from app.models.user import User
from app.services.admin.audit import record_admin_action
from app.services.costs.call_status import is_simulator_call, recompute_call_cost_status
from app.services.costs.prices import price_for

logger = logging.getLogger(__name__)


async def _upsert_usage_cost(
    db: AsyncSession,
    *,
    call_id: UUID | None,
    org_id: UUID | None,
    occurred_at: datetime,
    provider: str,
    component: str,
    sku: str,
    unit: str,
    quantity: Decimal,
    unit_price_usd: Decimal | None,
    amount: Decimal | None,
    currency: str | None,
    amount_usd: Decimal | None,
    source: str,
    status: str,
    provider_ref: str,
    price_id: UUID | None,
    raw: dict | None = None,
) -> UsageCost:
    existing = await db.scalar(
        select(UsageCost).where(
            UsageCost.provider == provider,
            UsageCost.component == component,
            UsageCost.provider_ref == provider_ref,
        )
    )
    if existing is not None:
        return existing
    row = UsageCost(
        call_id=call_id,
        org_id=org_id,
        occurred_at=occurred_at,
        provider=provider,
        component=component,
        sku=sku,
        unit=unit,
        quantity=quantity,
        unit_price_usd=unit_price_usd,
        amount=amount,
        currency=currency,
        amount_usd=amount_usd,
        source=source,
        status=status,
        provider_ref=provider_ref,
        price_id=price_id,
        attempts=0,
        raw=raw,
    )
    db.add(row)
    return row


async def _price_usage_row(
    db: AsyncSession,
    *,
    provider: str,
    sku: str,
    unit: str,
    quantity: Decimal,
    occurred_at: datetime,
    existing_raw: dict | None = None,
) -> tuple[Decimal | None, Decimal | None, str, UUID | None, dict | None]:
    price = await price_for(db, provider, sku, unit, occurred_at)
    if price is None:
        return None, None, "unpriced", None, existing_raw
    raw = dict(existing_raw) if isinstance(existing_raw, dict) else {}
    if price.tier == "free":
        paid = await price_for(db, provider, sku, unit, occurred_at, tier="paid")
        list_rate = Decimal(str(paid.unit_price_usd)) if paid is not None else Decimal("0")
        raw["list_value_usd"] = float((quantity * list_rate).quantize(Decimal("0.000001")))
        return Decimal(str(price.unit_price_usd)), Decimal("0"), "metered", price.id, raw
    amount_usd = (quantity * Decimal(str(price.unit_price_usd))).quantize(Decimal("0.000001"))
    return Decimal(str(price.unit_price_usd)), amount_usd, "metered", price.id, (raw or None)


async def record_call_usage(db: AsyncSession, call: Call) -> int:
    created = 0
    try:
        occurred_at = call.ended_at or call.started_at or datetime.now(UTC)
        telemetry = call.telemetry if isinstance(call.telemetry, dict) else {}
        llm_requests = telemetry.get("llm_requests") or []
        for idx, req in enumerate(llm_requests):
            if not isinstance(req, dict):
                continue
            provider = str(req.get("provider") or "unknown")
            model = str(req.get("model") or "unknown")
            if not model or provider == "degraded":
                continue
            req_id = str(req.get("request_id") or f"{call.id}-llm-{idx + 1}")
            prompt_total = max(0, int(req.get("prompt_tokens") or 0))
            cached = max(0, int(req.get("cached_tokens") or 0))
            non_cached = max(0, prompt_total - cached)
            output = max(0, int(req.get("completion_tokens") or 0))
            raw_thinking = req.get("thinking_tokens")
            if raw_thinking is None:
                rt = req.get("reasoning_tokens")
                raw_thinking = rt if isinstance(rt, int) else 0
            thinking = max(0, int(raw_thinking or 0))
            token_parts = [
                ("input_token", non_cached),
                ("cached_input_token", cached),
                ("output_token", output),
                ("thinking_token", thinking),
            ]
            for unit, qty in token_parts:
                if qty <= 0:
                    continue
                q_dec = Decimal(qty)
                u_price, amt_usd, src, pid, raw = await _price_usage_row(
                    db,
                    provider=provider,
                    sku=model,
                    unit=unit,
                    quantity=q_dec,
                    occurred_at=occurred_at,
                )
                ref = f"{req_id}:{unit}"
                before = await db.scalar(
                    select(UsageCost.id).where(
                        UsageCost.provider == provider,
                        UsageCost.component == "llm",
                        UsageCost.provider_ref == ref,
                    )
                )
                await _upsert_usage_cost(
                    db,
                    call_id=call.id,
                    org_id=call.org_id,
                    occurred_at=occurred_at,
                    provider=provider,
                    component="llm",
                    sku=model,
                    unit=unit,
                    quantity=q_dec,
                    unit_price_usd=u_price,
                    amount=amt_usd,
                    currency="USD" if amt_usd is not None else None,
                    amount_usd=amt_usd,
                    source=src,
                    status="final",
                    provider_ref=ref,
                    price_id=pid,
                    raw=raw,
                )
                if before is None:
                    created += 1

        dur_sec = max(0, int(call.duration_seconds or call.billed_seconds or 0))
        if dur_sec > 0:
            minutes = (Decimal(dur_sec) / Decimal(60)).quantize(Decimal("0.0001"))
            components = [("agent", "agent_minute")]
            if not is_simulator_call(call):
                components.append(("sip", "sip_minute"))
            for component, sku in components:
                u_price, amt_usd, src, pid, raw = await _price_usage_row(
                    db,
                    provider="livekit",
                    sku=sku,
                    unit="minute",
                    quantity=minutes,
                    occurred_at=occurred_at,
                )
                ref = f"{call.id}:{component}"
                before = await db.scalar(
                    select(UsageCost.id).where(
                        UsageCost.provider == "livekit",
                        UsageCost.component == component,
                        UsageCost.provider_ref == ref,
                    )
                )
                await _upsert_usage_cost(
                    db,
                    call_id=call.id,
                    org_id=call.org_id,
                    occurred_at=occurred_at,
                    provider="livekit",
                    component=component,
                    sku=sku,
                    unit="minute",
                    quantity=minutes,
                    unit_price_usd=u_price,
                    amount=amt_usd,
                    currency="USD" if amt_usd is not None else None,
                    amount_usd=amt_usd,
                    source=src,
                    status="final",
                    provider_ref=ref,
                    price_id=pid,
                    raw=raw,
                )
                if before is None:
                    created += 1

        await db.flush()
        await recompute_call_cost_status(db, call)
        await db.commit()
    except Exception:
        logger.warning("record_call_usage failed for call %s", getattr(call, "id", None), exc_info=True)
        try:
            await db.rollback()
        except Exception:
            pass
    return created


async def record_standalone_llm_usage(
    db: AsyncSession,
    *,
    provider: str,
    model: str,
    request_id: str,
    prompt_tokens: int,
    cached_tokens: int,
    output_tokens: int,
    thinking_tokens: int,
    org_id: UUID | None = None,
    occurred_at: datetime | None = None,
) -> None:
    at = occurred_at or datetime.now(UTC)
    non_cached = max(0, prompt_tokens - cached_tokens)
    for unit, qty in (
        ("input_token", non_cached),
        ("cached_input_token", max(0, cached_tokens)),
        ("output_token", max(0, output_tokens)),
        ("thinking_token", max(0, thinking_tokens)),
    ):
        if qty <= 0:
            continue
        q_dec = Decimal(qty)
        u_price, amt_usd, src, pid, raw = await _price_usage_row(
            db, provider=provider, sku=model, unit=unit, quantity=q_dec, occurred_at=at
        )
        await _upsert_usage_cost(
            db,
            call_id=None,
            org_id=org_id,
            occurred_at=at,
            provider=provider,
            component="llm",
            sku=model,
            unit=unit,
            quantity=q_dec,
            unit_price_usd=u_price,
            amount=amt_usd,
            currency="USD" if amt_usd is not None else None,
            amount_usd=amt_usd,
            source=src,
            status="final",
            provider_ref=f"{request_id}:{unit}",
            price_id=pid,
            raw=raw,
        )
    await db.commit()


async def allocate_included_monthly_units(db: AsyncSession, month_start: datetime) -> int:
    next_month = (
        month_start.replace(year=month_start.year + 1, month=1)
        if month_start.month == 12
        else month_start.replace(month=month_start.month + 1)
    )
    rows = (
        await db.scalars(
            select(UsageCost)
            .where(
                UsageCost.source == "metered",
                UsageCost.occurred_at >= month_start,
                UsageCost.occurred_at < next_month,
            )
            .order_by(UsageCost.occurred_at.asc(), UsageCost.id.asc())
        )
    ).all()

    price_cache: dict[UUID, ProviderPrice | None] = {}
    used_by_bucket: dict[tuple[str, str, str], Decimal] = {}
    updated = 0
    for row in rows:
        if not row.price_id:
            continue
        if row.price_id not in price_cache:
            price_cache[row.price_id] = await db.get(ProviderPrice, row.price_id)
        price = price_cache[row.price_id]
        if not price or price.tier == "free":
            continue
        included = Decimal(str(price.included_per_month or 0))
        if included <= 0:
            continue
        bucket = (row.provider, row.sku, row.unit)
        already = used_by_bucket.get(bucket, Decimal("0"))
        qty = Decimal(str(row.quantity or 0))
        remaining_free = max(Decimal("0"), included - already)
        billable = max(Decimal("0"), qty - remaining_free)
        used_by_bucket[bucket] = already + qty
        new_amt = (billable * Decimal(str(price.unit_price_usd))).quantize(Decimal("0.000001"))
        if row.amount_usd != new_amt:
            row.amount_usd = new_amt
            row.amount = new_amt
            updated += 1
    if updated:
        await db.flush()
    return updated


async def reprice_usage_costs(
    db: AsyncSession,
    *,
    start_at: datetime,
    end_at: datetime,
    actor: User,
    reason: str,
) -> dict[str, int]:
    rows = (
        await db.scalars(
            select(UsageCost).where(
                and_(
                    UsageCost.source.in_(("metered", "unpriced")),
                    UsageCost.occurred_at >= start_at,
                    UsageCost.occurred_at <= end_at,
                )
            )
        )
    ).all()
    repriced = 0
    still_unpriced = 0
    for row in rows:
        qty = Decimal(str(row.quantity or 0))
        u_price, amt_usd, src, pid, raw = await _price_usage_row(
            db,
            provider=row.provider,
            sku=row.sku,
            unit=row.unit,
            quantity=qty,
            occurred_at=row.occurred_at,
            existing_raw=row.raw,
        )
        row.unit_price_usd = u_price
        row.amount_usd = amt_usd
        row.amount = amt_usd
        row.currency = "USD" if amt_usd is not None else None
        row.source = src
        row.price_id = pid
        row.raw = raw
        if src == "unpriced":
            still_unpriced += 1
        else:
            repriced += 1

    record_admin_action(
        db,
        actor,
        "reprice_usage_costs",
        "usage_costs",
        None,
        reason,
        before={"start_at": start_at.isoformat(), "end_at": end_at.isoformat()},
        after={"repriced": repriced, "still_unpriced": still_unpriced},
    )
    await db.commit()
    return {"repriced": repriced, "still_unpriced": still_unpriced}
