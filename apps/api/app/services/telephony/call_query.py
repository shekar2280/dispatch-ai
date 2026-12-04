from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.organization import Organization


def _missed_clause():
    return and_(
        or_(Call.duration_seconds.is_(None), Call.duration_seconds == 0),
        Call.outcome.is_(None),
        Call.appointment_id.is_(None),
    )


def _ai_clause():
    return and_(
        Call.duration_seconds.is_not(None),
        Call.duration_seconds > 0,
    )


def _emergency_clause():
    return or_(
        Call.outcome.ilike("%emergency%"),
        Call.summary.ilike("%emergency%"),
    )


def _apply_category(query, category: str):
    if category == "missed":
        return query.where(_missed_clause())
    if category == "ai":
        return query.where(_ai_clause())
    if category == "emergency":
        return query.where(_emergency_clause())
    if category == "booked":
        return query.where(Call.appointment_id.is_not(None))
    return query


async def load_call_page(
    db: AsyncSession,
    org_id,
    limit: int = 50,
    offset: int = 0,
    search: str = "",
    target_date: date | None = None,
    category: str = "all",
):
    org = await db.get(Organization, org_id)
    if not org or not org.timezone:
        raise HTTPException(status_code=422, detail="Clinic timezone is not configured")

    tz = ZoneInfo(org.timezone)
    today = datetime.now(UTC).astimezone(tz).date()
    day_start = datetime.combine(today, time.min, tzinfo=tz).astimezone(UTC)
    day_end = datetime.combine(today + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)

    base_filters = [Call.org_id == org_id]
    if target_date:
        t_start = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(UTC)
        t_end = datetime.combine(target_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
        base_filters.extend([Call.started_at >= t_start, Call.started_at < t_end])

    if search.strip():
        term = f"%{search.strip()}%"
        base_filters.append(or_(Call.caller_phone.ilike(term), Call.summary.ilike(term)))

    query = _apply_category(select(Call).where(*base_filters), category)

    counts_res = await db.execute(
        select(
            func.count(Call.id).label("historical"),
            func.count(Call.id).filter(_missed_clause()).label("missed"),
            func.count(Call.id).filter(_ai_clause()).label("ai"),
            func.count(Call.id).filter(_emergency_clause()).label("emergency"),
            func.count(Call.id).filter(Call.started_at >= day_start, Call.started_at < day_end).label("today"),
        ).where(*base_filters)
    )
    try:
        counts_map = counts_res.mappings().one()
        total_count = int(counts_map.get("historical", 0) or 0)
        today_count = int(counts_map.get("today", 0) or 0)
        missed_count = int(counts_map.get("missed", 0) or 0)
        ai_count = int(counts_map.get("ai", 0) or 0)
        emergency_count = int(counts_map.get("emergency", 0) or 0)
    except Exception:
        total_count = today_count = missed_count = ai_count = emergency_count = 0

    filtered_total_res = await db.execute(select(func.count()).select_from(query.subquery()))
    try:
        filtered_total = int(filtered_total_res.scalar() or 0)
    except Exception:
        filtered_total = total_count

    res = await db.execute(query.order_by(Call.started_at.desc()).limit(limit).offset(offset))
    calls = list(res.scalars().all())

    metrics = {
        "total_calls_today": today_count,
        "total_calls_historical": total_count,
        "filtered_total": filtered_total,
    }
    breakdown = {
        "all": total_count,
        "missed": missed_count,
        "ai": ai_count,
        "emergency": emergency_count,
    }

    return calls, set(), metrics, breakdown
