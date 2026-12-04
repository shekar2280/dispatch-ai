import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import httpx
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.provider_statement import ProviderStatement
from app.models.usage_cost import UsageCost
from app.services.costs.call_status import is_simulator_call, recompute_call_cost_status

logger = logging.getLogger(__name__)

BACKOFF_MINUTES = (2, 5, 15, 60)
UNAVAILABLE_AFTER = timedelta(hours=48)


def _backoff_for_attempts(attempts: int) -> timedelta:
    idx = min(max(attempts, 0), len(BACKOFF_MINUTES) - 1)
    return timedelta(minutes=BACKOFF_MINUTES[idx])


def _parse_fx_rate(note: str | None, currency: str) -> Decimal | None:
    if not note:
        return None
    m = re.search(rf"FX:{re.escape(currency.upper())}=([0-9]+(?:\.[0-9]+)?)", note, re.IGNORECASE)
    if not m:
        return None
    try:
        return Decimal(m.group(1))
    except Exception:
        return None


async def _fx_rate_for_month(db: AsyncSession, currency: str, occurred_at: datetime) -> Decimal | None:
    month_start = occurred_at.date().replace(day=1)
    rows = (
        await db.scalars(
            select(ProviderStatement).where(
                ProviderStatement.provider == "twilio",
                ProviderStatement.period_month == month_start,
            )
        )
    ).all()
    for r in rows:
        rate = _parse_fx_rate(r.note, currency)
        if rate is not None and rate > 0:
            return rate
    return None


async def _fetch_twilio_call(client: httpx.AsyncClient, sid: str) -> dict | None:
    if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN):
        return None
    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Calls/{sid}.json"
    res = await client.get(url, auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN))
    if res.status_code != 200:
        return None
    return res.json()


async def _sync_one_sid(
    db: AsyncSession,
    client: httpx.AsyncClient,
    *,
    call: Call,
    sid: str,
    component: str,
    now: datetime,
) -> bool:
    existing = await db.scalar(
        select(UsageCost).where(
            UsageCost.provider == "twilio",
            UsageCost.component == component,
            UsageCost.provider_ref == sid,
        )
    )
    if existing and existing.status in ("final", "unavailable"):
        return False
    if existing and existing.updated_at is not None:
        updated = existing.updated_at.replace(tzinfo=UTC) if existing.updated_at.tzinfo is None else existing.updated_at
        if now - updated < _backoff_for_attempts(existing.attempts):
            return False

    ended = call.ended_at or call.started_at or now
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=UTC)

    payload = await _fetch_twilio_call(client, sid)
    raw_price = payload.get("price") if isinstance(payload, dict) else None
    price_unit = (payload.get("price_unit") or "usd") if isinstance(payload, dict) else "usd"
    duration_val = (
        Decimal(str(payload.get("duration") or call.duration_seconds or 0))
        if isinstance(payload, dict)
        else Decimal(str(call.duration_seconds or 0))
    )
    minutes = (duration_val / Decimal(60)).quantize(Decimal("0.0001"))

    if existing is None:
        existing = UsageCost(
            call_id=call.id,
            org_id=call.org_id,
            occurred_at=ended,
            provider="twilio",
            component=component,
            sku="voice_call" if component == "telephony" else "sip_leg",
            unit="minute",
            quantity=minutes,
            source="provider_reported",
            status="pending",
            provider_ref=sid,
            attempts=0,
        )
        db.add(existing)

    if raw_price is None or str(raw_price).strip() == "":
        existing.attempts = (existing.attempts or 0) + 1
        existing.updated_at = now
        existing.raw = payload
        if now - ended >= UNAVAILABLE_AFTER:
            existing.status = "unavailable"
        return True

    amt = abs(Decimal(str(raw_price)))
    currency = str(price_unit).upper()
    fx_missing = False
    if currency == "USD":
        amt_usd: Decimal | None = amt
    else:
        rate = await _fx_rate_for_month(db, currency, ended)
        if rate is not None:
            amt_usd = (amt * rate).quantize(Decimal("0.000001"))
        else:
            amt_usd = None
            fx_missing = True

    existing.quantity = minutes
    existing.amount = amt
    existing.currency = currency
    existing.amount_usd = amt_usd
    existing.source = "provider_reported"
    existing.status = "final"
    existing.updated_at = now
    raw_doc = dict(payload) if isinstance(payload, dict) else {}
    if fx_missing:
        raw_doc["fx_missing"] = True
    existing.raw = raw_doc
    return True


async def sync_twilio_costs(
    db: AsyncSession,
    *,
    call_id: UUID | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> int:
    if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN):
        return 0
    now = datetime.now(UTC)
    cutoff = now - timedelta(minutes=2)
    if call_id is not None:
        stmt = select(Call).where(Call.id == call_id)
    else:
        settled = ("final", "unavailable")
        parent_settled = exists().where(
            UsageCost.provider == "twilio",
            UsageCost.component == "telephony",
            UsageCost.provider_ref == Call.twilio_call_sid,
            UsageCost.status.in_(settled),
        )
        child_settled = exists().where(
            UsageCost.provider == "twilio",
            UsageCost.component == "sip",
            UsageCost.provider_ref == Call.twilio_child_sid,
            UsageCost.status.in_(settled),
        )
        stmt = (
            select(Call)
            .where(
                Call.twilio_call_sid.isnot(None),
                Call.ended_at.isnot(None),
                Call.ended_at <= cutoff,
                or_(~parent_settled, and_(Call.twilio_child_sid.isnot(None), ~child_settled)),
            )
            .order_by(Call.ended_at.asc())
            .limit(100)
        )

    calls = (await db.scalars(stmt)).all()
    if not calls:
        return 0

    touched: list[Call] = []
    processed = 0
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0)
    try:
        for call in calls:
            if is_simulator_call(call) or not call.twilio_call_sid:
                continue
            changed = False
            if await _sync_one_sid(db, client, call=call, sid=call.twilio_call_sid, component="telephony", now=now):
                processed += 1
                changed = True
            if call.twilio_child_sid and await _sync_one_sid(
                db, client, call=call, sid=call.twilio_child_sid, component="sip", now=now
            ):
                processed += 1
                changed = True
            if changed:
                touched.append(call)
        await db.flush()
        for call in touched:
            await recompute_call_cost_status(db, call)
        await db.commit()
    finally:
        if owns_client:
            await client.aclose()
    return processed
