from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.provider_price import ProviderPrice
from app.models.user import User
from app.services.admin.audit import record_admin_action


async def price_for(
    db: AsyncSession,
    provider: str,
    sku: str,
    unit: str,
    at: datetime,
    *,
    tier: str | None = None,
) -> ProviderPrice | None:
    stmt = (
        select(ProviderPrice)
        .where(
            ProviderPrice.provider == provider,
            ProviderPrice.sku == sku,
            ProviderPrice.unit == unit,
            ProviderPrice.effective_from <= at,
            or_(ProviderPrice.effective_to.is_(None), ProviderPrice.effective_to > at),
        )
        .order_by(ProviderPrice.effective_from.desc(), ProviderPrice.tier.asc())
    )
    if tier is not None:
        stmt = stmt.where(ProviderPrice.tier == tier)
    return await db.scalar(stmt)


async def upsert_price(
    db: AsyncSession,
    *,
    provider: str,
    sku: str,
    unit: str,
    unit_price_usd: Decimal | float,
    tier: str,
    included_per_month: Decimal | float,
    effective_from: datetime,
    source_url: str | None,
    note: str | None,
    actor: User,
    reason: str,
) -> ProviderPrice:
    prev_rows = (
        await db.scalars(
            select(ProviderPrice).where(
                ProviderPrice.provider == provider,
                ProviderPrice.sku == sku,
                ProviderPrice.unit == unit,
                or_(ProviderPrice.effective_to.is_(None), ProviderPrice.effective_to > effective_from),
            )
        )
    ).all()
    closed_ids: list[str] = []
    eff_aware = effective_from.replace(tzinfo=UTC) if effective_from.tzinfo is None else effective_from
    for prev in prev_rows:
        prev_eff = (
            prev.effective_from.replace(tzinfo=UTC) if prev.effective_from.tzinfo is None else prev.effective_from
        )
        if prev_eff < eff_aware:
            prev.effective_to = eff_aware
            closed_ids.append(str(prev.id))

    row = ProviderPrice(
        provider=provider,
        sku=sku,
        unit=unit,
        unit_price_usd=Decimal(str(unit_price_usd)),
        included_per_month=Decimal(str(included_per_month or 0)),
        tier=tier,
        effective_from=effective_from,
        effective_to=None,
        source_url=source_url,
        note=note,
        created_by=actor.id,
    )
    db.add(row)
    await db.flush()
    record_admin_action(
        db,
        actor,
        "upsert_provider_price",
        "provider_price",
        row.id,
        reason,
        before={"closed_price_ids": closed_ids},
        after={
            "provider": provider,
            "sku": sku,
            "unit": unit,
            "unit_price_usd": str(row.unit_price_usd),
            "tier": tier,
            "included_per_month": str(row.included_per_month),
            "effective_from": effective_from.isoformat(),
        },
    )
    await db.commit()
    await db.refresh(row)
    return row
