import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.provider_statement import ProviderStatement

logger = logging.getLogger(__name__)


async def _upsert_api_statement(
    db: AsyncSession,
    *,
    provider: str,
    period_month: date,
    amount: Decimal,
    currency: str,
    amount_usd: Decimal,
    note: str | None = None,
) -> ProviderStatement:
    existing = await db.scalar(
        select(ProviderStatement).where(
            ProviderStatement.provider == provider,
            ProviderStatement.period_month == period_month,
            ProviderStatement.source == "api",
        )
    )
    if existing is not None:
        existing.amount = Decimal(str(existing.amount)) + amount
        existing.amount_usd = Decimal(str(existing.amount_usd)) + amount_usd
        if note:
            existing.note = note
        return existing
    row = ProviderStatement(
        provider=provider,
        period_month=period_month,
        amount=amount,
        currency=currency,
        amount_usd=amount_usd,
        source="api",
        note=note,
    )
    db.add(row)
    return row


async def sync_provider_statements(
    db: AsyncSession,
    *,
    target_date: date | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> int:
    day = target_date or (datetime.now(UTC).date() - timedelta(days=1))
    month_start = day.replace(day=1)
    updated = 0
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=20.0)
    try:
        if settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Usage/Records/Daily.json"
            res = await client.get(
                url,
                auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
                params={"Category": "calls", "StartDate": day.isoformat(), "EndDate": day.isoformat()},
            )
            if res.status_code == 200:
                records = res.json().get("usage_records") or []
                total_usd = sum(abs(Decimal(str(r.get("price") or 0))) for r in records)
                if total_usd > 0:
                    await _upsert_api_statement(
                        db,
                        provider="twilio",
                        period_month=month_start,
                        amount=total_usd,
                        currency="USD",
                        amount_usd=total_usd,
                        note=f"Twilio daily sync through {day.isoformat()}",
                    )
                    updated += 1

        dg_key = settings.DEEPGRAM_USAGE_API_KEY or settings.DEEPGRAM_API_KEY
        if settings.DEEPGRAM_PROJECT_ID and dg_key:
            url = f"https://api.deepgram.com/v1/projects/{settings.DEEPGRAM_PROJECT_ID}/usage/breakdown"
            res = await client.get(
                url,
                headers={"Authorization": f"Token {dg_key}"},
                params={"start": day.isoformat(), "end": (day + timedelta(days=1)).isoformat()},
            )
            if res.status_code == 200:
                results = res.json().get("results") or []
                total_usd = sum(Decimal(str(r.get("total_cost") or r.get("cost") or 0)) for r in results)
                if total_usd > 0:
                    await _upsert_api_statement(
                        db,
                        provider="deepgram",
                        period_month=month_start,
                        amount=total_usd,
                        currency="USD",
                        amount_usd=total_usd,
                        note=f"Deepgram daily sync through {day.isoformat()}",
                    )
                    updated += 1

        if updated:
            await db.commit()
    finally:
        if owns_client:
            await client.aclose()
    return updated
