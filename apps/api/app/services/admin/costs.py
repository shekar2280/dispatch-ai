from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.organization import Organization
from app.models.provider_price import ProviderPrice
from app.models.provider_statement import ProviderStatement
from app.models.subscription import Subscription
from app.models.usage_cost import UsageCost
from app.models.user import User
from app.schemas.admin import (
    ClinicCost,
    CostBucket,
    CostBySource,
    CostCoverage,
    Costs,
    Headroom,
    PriceBookResponse,
    ProviderCostRow,
    ProviderPriceRow,
    RangeKey,
    StatementComparisonRow,
    StatementCreateRequest,
    UnitEconomics,
    UnpricedSku,
)
from app.services.admin.audit import record_admin_action
from app.services.admin.common import aware, bucket_floor, window
from app.services.voice.providers.budget import coordinator, llm_limit_config


async def read_headroom() -> list[Headroom]:
    from app.services.admin.health import circuit_keys

    out: list[Headroom] = []
    for key in circuit_keys():
        provider, _, model = key.partition(":")
        if provider not in ("gemini", "groq") or not model:
            continue
        scope, rpm, tpm, rpd, _ = llm_limit_config(provider, model)
        usage = await coordinator.usage(scope)
        out.append(
            Headroom(
                key=f"{key}:rpd", label=f"{model} requests today", used=usage["day_requests"], limit=rpd, window="day"
            )
        )
        out.append(
            Headroom(
                key=f"{key}:rpm",
                label=f"{model} requests this minute",
                used=usage["minute_requests"],
                limit=rpm,
                window="minute",
            )
        )
        out.append(
            Headroom(
                key=f"{key}:tpm",
                label=f"{model} tokens this minute",
                used=usage["minute_units"],
                limit=tpm,
                window="minute",
            )
        )
        if provider == "groq":
            out.append(
                Headroom(
                    key=f"{key}:tpd",
                    label=f"{model} tokens today",
                    used=usage["day_units"],
                    limit=settings.VOICE_GROQ_TPD,
                    window="day",
                )
            )
    tts = await coordinator.usage("voice-tts-characters")
    out.append(
        Headroom(
            key="tts:chars",
            label="Speech characters today",
            used=tts["day_units"],
            limit=settings.VOICE_TTS_DAILY_CHARACTERS,
            window="day",
        )
    )
    return out


async def get_costs(db: AsyncSession, range_key: RangeKey) -> Costs:
    w = window(range_key)
    now = datetime.now(UTC)

    rows = (
        await db.scalars(select(UsageCost).where(UsageCost.occurred_at >= w.start, UsageCost.occurred_at < w.end))
    ).all()
    prev_actual = float(
        await db.scalar(
            select(func.coalesce(func.sum(UsageCost.amount_usd), 0)).where(
                UsageCost.occurred_at >= w.prev_start, UsageCost.occurred_at < w.start
            )
        )
        or 0
    )

    call_rows = (
        await db.execute(
            select(
                Call.id, Call.org_id, Call.duration_seconds, Call.billed_seconds, Call.outcome, Call.cost_status
            ).where(Call.started_at >= w.start, Call.started_at < w.end)
        )
    ).all()

    org_names = dict((await db.execute(select(Organization.id, Organization.name))).all())
    plans = dict((await db.execute(select(Subscription.org_id, Subscription.plan))).all())

    buckets = {at: CostBucket(at=at) for at in w.buckets()}
    actual_usd = 0.0
    list_value_usd = 0.0
    non_call_usd = 0.0
    provider_reported_usd = 0.0
    metered_usd = 0.0
    unpriced_rows = 0
    pending_oldest: datetime | None = None
    by_provider_map: dict[tuple[str, str, str, str], dict] = {}
    clinic_usd: dict = {}

    for r in rows:
        amt = float(r.amount_usd) if r.amount_usd is not None else 0.0
        actual_usd += amt
        if isinstance(r.raw, dict) and r.raw.get("list_value_usd") is not None:
            list_value_usd += float(r.raw["list_value_usd"])
        else:
            list_value_usd += amt
        if r.call_id is None:
            non_call_usd += amt
        if r.source == "provider_reported":
            provider_reported_usd += amt
        elif r.source == "metered":
            metered_usd += amt
        elif r.source == "unpriced":
            unpriced_rows += 1
        if r.status == "pending":
            occ = aware(r.occurred_at)
            if pending_oldest is None or occ < pending_oldest:
                pending_oldest = occ

        b = buckets.get(bucket_floor(r.occurred_at, w.bucket))
        if b is not None and r.component in ("telephony", "sip", "stt", "tts", "llm", "agent"):
            setattr(b, r.component, round(getattr(b, r.component) + amt, 6))

        pkey = (r.provider, r.component, r.sku, r.unit)
        pentry = by_provider_map.setdefault(
            pkey,
            {
                "provider": r.provider,
                "component": r.component,
                "sku": r.sku,
                "unit": r.unit,
                "quantity": 0.0,
                "actual_usd": 0.0,
                "source_mix": {"provider_reported": 0.0, "metered": 0.0, "unpriced": 0.0},
            },
        )
        pentry["quantity"] += float(r.quantity or 0)
        pentry["actual_usd"] += amt
        pentry["source_mix"][r.source] = pentry["source_mix"].get(r.source, 0.0) + amt

        if r.org_id is not None:
            clinic_usd[r.org_id] = clinic_usd.get(r.org_id, 0.0) + amt

    cov = {"calls": len(call_rows), "final": 0, "partial": 0, "pending": 0, "not_applicable": 0}
    billed_seconds = 0
    bookings = 0
    active_orgs = set()
    clinic_calls: dict = {}
    for _cid, oid, dur, billed, outcome, cstatus in call_rows:
        active_orgs.add(oid)
        clinic_calls[oid] = clinic_calls.get(oid, 0) + 1
        billed_seconds += billed if billed is not None else (dur or 0)
        if outcome == "booking":
            bookings += 1
        if cstatus in cov:
            cov[cstatus] += 1
        else:
            cov["pending"] += 1

    billed_minutes = billed_seconds / 60.0
    total_calls = len(call_rows)
    active_count = len(active_orgs)
    all_clinic_ids = set(clinic_calls.keys()) | set(clinic_usd.keys())
    top_clinics = sorted(
        [
            ClinicCost(
                org_id=oid,
                org_name=org_names.get(oid, "Unknown"),
                plan=plans.get(oid, "none"),
                calls=clinic_calls.get(oid, 0),
                actual_usd=round(clinic_usd.get(oid, 0.0), 4),
            )
            for oid in all_clinic_ids
        ],
        key=lambda c: c.actual_usd,
        reverse=True,
    )[:10]

    by_provider = sorted(
        [
            ProviderCostRow(
                provider=v["provider"],
                component=v["component"],
                sku=v["sku"],
                quantity=round(v["quantity"], 4),
                unit=v["unit"],
                actual_usd=round(v["actual_usd"], 4),
                source_mix={k: round(val, 4) for k, val in v["source_mix"].items() if val > 0},
            )
            for v in by_provider_map.values()
        ],
        key=lambda r: r.actual_usd,
        reverse=True,
    )

    oldest_minutes = int((now - pending_oldest).total_seconds() // 60) if pending_oldest else None

    return Costs(
        range=range_key,
        bucket=w.bucket,
        actual_usd=round(actual_usd, 4),
        list_value_usd=round(list_value_usd, 4),
        previous_actual_usd=round(prev_actual, 4),
        by_source=CostBySource(
            provider_reported=round(provider_reported_usd, 4),
            metered=round(metered_usd, 4),
            unpriced_quantity_rows=unpriced_rows,
        ),
        by_provider=by_provider,
        series=list(buckets.values()),
        unit_economics=UnitEconomics(
            per_call=round(actual_usd / total_calls, 4) if total_calls else None,
            per_billed_minute=round(actual_usd / billed_minutes, 4) if billed_minutes > 0 else None,
            per_voice_booking=round(actual_usd / bookings, 4) if bookings else None,
            per_active_clinic=round(actual_usd / active_count, 4) if active_count else None,
        ),
        coverage=CostCoverage(**cov),
        pending_oldest_minutes=oldest_minutes,
        top_clinics=top_clinics,
        non_call_usd=round(non_call_usd, 4),
        headroom=await read_headroom(),
    )


async def get_price_book(db: AsyncSession) -> PriceBookResponse:
    prices = (
        await db.scalars(
            select(ProviderPrice).order_by(
                ProviderPrice.provider.asc(), ProviderPrice.sku.asc(), ProviderPrice.effective_from.desc()
            )
        )
    ).all()
    cutoff = datetime.now(UTC) - timedelta(days=30)
    unpriced_rows = (
        await db.execute(
            select(UsageCost.provider, UsageCost.sku, UsageCost.unit, func.count(UsageCost.id))
            .where(UsageCost.source == "unpriced", UsageCost.occurred_at >= cutoff)
            .group_by(UsageCost.provider, UsageCost.sku, UsageCost.unit)
        )
    ).all()
    return PriceBookResponse(
        prices=[
            ProviderPriceRow(
                id=p.id,
                provider=p.provider,
                sku=p.sku,
                unit=p.unit,
                unit_price_usd=float(p.unit_price_usd),
                included_per_month=float(p.included_per_month or 0),
                tier=p.tier,
                effective_from=p.effective_from,
                effective_to=p.effective_to,
                source_url=p.source_url,
                note=p.note,
                created_at=p.created_at,
            )
            for p in prices
        ],
        unpriced_skus=[
            UnpricedSku(provider=prov, sku=sku, unit=unit, rows=int(cnt)) for prov, sku, unit, cnt in unpriced_rows
        ],
    )


def _month_range(months: int) -> list[date]:
    cur = datetime.now(UTC).date().replace(day=1)
    out = [cur]
    for _ in range(max(0, months - 1)):
        prev = cur - timedelta(days=1)
        cur = prev.replace(day=1)
        out.append(cur)
    return out


async def get_statements_comparison(db: AsyncSession, months: int = 6) -> list[StatementComparisonRow]:
    month_list = _month_range(months)
    earliest = month_list[-1]
    earliest_dt = datetime(earliest.year, earliest.month, 1, tzinfo=UTC)

    statements = (await db.scalars(select(ProviderStatement).where(ProviderStatement.period_month >= earliest))).all()
    usage_rows = (await db.scalars(select(UsageCost).where(UsageCost.occurred_at >= earliest_dt))).all()

    ledger: dict[tuple[str, date], float] = {}
    for u in usage_rows:
        m = aware(u.occurred_at).date().replace(day=1)
        key = (u.provider, m)
        ledger[key] = ledger.get(key, 0.0) + float(u.amount_usd or 0)

    stmt_map: dict[tuple[str, date], dict[str, float]] = {}
    for s in statements:
        key = (s.provider, s.period_month)
        stmt_map.setdefault(key, {})[s.source] = float(s.amount_usd)

    all_keys = sorted(set(ledger.keys()) | set(stmt_map.keys()), key=lambda k: (k[1], k[0]), reverse=True)
    out: list[StatementComparisonRow] = []
    for prov, m in all_keys:
        led = round(ledger.get((prov, m), 0.0), 4)
        st = stmt_map.get((prov, m), {})
        api_usd = round(st["api"], 4) if "api" in st else None
        manual_usd = round(st["manual"], 4) if "manual" in st else None
        chosen = manual_usd if manual_usd is not None else api_usd
        chosen_src = "manual" if manual_usd is not None else ("api" if api_usd is not None else None)
        var_usd = round(led - chosen, 4) if chosen is not None else None
        var_pct = round((led - chosen) / chosen * 100, 2) if (chosen is not None and chosen != 0) else None
        out.append(
            StatementComparisonRow(
                provider=prov,
                period_month=m,
                ledger_usd=led,
                api_usd=api_usd,
                manual_usd=manual_usd,
                statement_usd=chosen,
                statement_source=chosen_src,
                variance_usd=var_usd,
                variance_pct=var_pct,
            )
        )
    return out


async def create_manual_statement(db: AsyncSession, req: StatementCreateRequest, actor: User) -> ProviderStatement:
    month_start = req.period_month.replace(day=1)
    existing = await db.scalar(
        select(ProviderStatement).where(
            ProviderStatement.provider == req.provider,
            ProviderStatement.period_month == month_start,
            ProviderStatement.source == "manual",
        )
    )
    before = {"amount": str(existing.amount), "amount_usd": str(existing.amount_usd)} if existing is not None else {}
    if existing is not None:
        existing.amount = Decimal(str(req.amount))
        existing.currency = req.currency.upper()
        existing.amount_usd = Decimal(str(req.amount_usd))
        existing.note = req.note
        existing.created_by = actor.id
        row = existing
    else:
        row = ProviderStatement(
            provider=req.provider,
            period_month=month_start,
            amount=Decimal(str(req.amount)),
            currency=req.currency.upper(),
            amount_usd=Decimal(str(req.amount_usd)),
            source="manual",
            note=req.note,
            created_by=actor.id,
        )
        db.add(row)
    await db.flush()
    record_admin_action(
        db,
        actor,
        "upsert_provider_statement",
        "provider_statement",
        row.id,
        req.reason,
        before=before,
        after={
            "provider": row.provider,
            "period_month": month_start.isoformat(),
            "amount_usd": str(row.amount_usd),
        },
    )
    await db.commit()
    await db.refresh(row)
    return row
