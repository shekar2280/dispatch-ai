from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.feedback import Feedback
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.schemas.admin import AttentionItem, CommandCenter, PulseMetric, RangeKey, SwitchboardTick
from app.services.admin.clinics import list_clinics
from app.services.admin.common import (
    aware,
    call_duration,
    calls_between,
    flag_reasons,
    is_failed,
    outcome_series,
    ratio,
    reason_kind,
    window,
)
from app.services.admin.costs import get_price_book, get_statements_comparison, read_headroom
from app.services.admin.health import get_system_health

SWITCHBOARD_CAP = 1500
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


def pulse(current: list[Call], previous: list[Call]) -> list[PulseMetric]:
    def stats(calls: list[Call]) -> dict[str, float]:
        ended = [c for c in calls if c.ended_at is not None]
        seconds = sum((c.billed_seconds if c.billed_seconds is not None else c.duration_seconds or 0) for c in ended)
        bookings = sum(1 for c in ended if c.outcome == "booking")
        failures = sum(1 for c in ended if is_failed(c))
        return {
            "calls": len(calls),
            "minutes": round(seconds / 60, 1),
            "bookings": bookings,
            "booking_rate": ratio(bookings, len(ended)),
            "failure_rate": ratio(failures, len(ended)),
            "active_clinics": len({c.org_id for c in calls}),
        }

    now_stats, prev_stats = stats(current), stats(previous)
    units = {"minutes": "minutes", "booking_rate": "percent", "failure_rate": "percent"}
    return [
        PulseMetric(key=key, value=now_stats[key], previous=prev_stats[key], unit=units.get(key, "count"))
        for key in ("calls", "minutes", "bookings", "booking_rate", "failure_rate", "active_clinics")
    ]


async def attention_items(
    db: AsyncSession, rows: list[tuple[Call, str]], range_key: RangeKey, health
) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for reason in health.reasons:
        items.append(
            AttentionItem(
                kind="platform",
                severity="critical" if health.status == "down" else "warning",
                title=reason,
                detail="Platform health check",
                href="/admin/health",
            )
        )

    flagged = [(c, n) for c, n in rows if c.ended_at is not None and reason_kind(c.end_reason) == "system"]
    for call, org_name in flagged[:6]:
        items.append(
            AttentionItem(
                kind="call",
                severity="critical",
                title=f"Call failed: {call.end_reason}",
                detail=f"{org_name}, {call.caller_phone}",
                href=f"/admin/calls?call={call.id}",
                at=aware(call.started_at),
            )
        )
    if len(flagged) > 6:
        items.append(
            AttentionItem(
                kind="call",
                severity="warning",
                title=f"{len(flagged) - 6} more failed calls",
                detail="System failures in this window",
                href=f"/admin/calls?flagged=1&range={range_key}",
            )
        )

    clinics = await list_clinics(db, range_key=range_key, limit=10_000)
    for clinic in clinics.items:
        if clinic.state == "deleting":
            continue
        allowance = clinic.voice_minutes * 60
        if allowance and clinic.voice_seconds_used >= allowance * 0.8 and clinic.plan != "none":
            exhausted = clinic.voice_seconds_used >= allowance
            items.append(
                AttentionItem(
                    kind="quota",
                    severity="critical" if exhausted else "warning",
                    title="Out of voice minutes" if exhausted else "Voice minutes above 80%",
                    detail=f"{clinic.name}, {clinic.voice_seconds_used // 60} of {clinic.voice_minutes} min used",
                    href=f"/admin/clinics/{clinic.id}",
                )
            )
        if clinic.status == "past_due":
            items.append(
                AttentionItem(
                    kind="billing",
                    severity="warning",
                    title="Subscription past due",
                    detail=clinic.name,
                    href=f"/admin/clinics/{clinic.id}",
                )
            )
        if clinic.failing_checks and clinic.state in ("active", "quiet", "setting_up"):
            items.append(
                AttentionItem(
                    kind="setup",
                    severity="warning" if clinic.state == "active" else "info",
                    title=f"{clinic.failing_checks} setup check{'s' if clinic.failing_checks != 1 else ''} failing",
                    detail=clinic.name,
                    href=f"/admin/clinics/{clinic.id}",
                )
            )

    for gauge in await read_headroom():
        if gauge.limit and gauge.window == "day" and gauge.used >= gauge.limit * 0.8:
            items.append(
                AttentionItem(
                    kind="limits",
                    severity="critical" if gauge.used >= gauge.limit else "warning",
                    title=f"{gauge.label}: {round(gauge.used / gauge.limit * 100)}% used",
                    detail="Free-tier provider limit",
                    href="/admin/costs",
                )
            )

    reports = (
        await db.execute(
            select(Feedback, Organization.name)
            .outerjoin(Organization, Feedback.org_id == Organization.id)
            .where(Feedback.status == "new", Feedback.category.in_(("bug", "help")))
            .order_by(Feedback.created_at.desc())
            .limit(5)
        )
    ).all()
    for fb, org_name in reports:
        items.append(
            AttentionItem(
                kind="inbox",
                severity="warning" if fb.category == "bug" else "info",
                title=f"{'Bug report' if fb.category == 'bug' else 'Help request'}: {fb.subject or fb.message[:60]}",
                detail=org_name or "Unknown clinic",
                href=f"/admin/inbox?item={fb.id}",
                at=aware(fb.created_at) if fb.created_at else None,
            )
        )

    pb = await get_price_book(db)
    for sku_item in pb.unpriced_skus:
        items.append(
            AttentionItem(
                kind="costs",
                severity="warning",
                title=f"New model with no price: {sku_item.sku}",
                detail=f"{sku_item.provider} ({sku_item.unit}, {sku_item.rows} rows)",
                href="/admin/costs",
            )
        )

    stale_cutoff = datetime.now(UTC) - timedelta(hours=48)
    stale_pending = int(
        await db.scalar(
            select(func.count(UsageCost.id)).where(UsageCost.status == "pending", UsageCost.occurred_at <= stale_cutoff)
        )
        or 0
    )
    if stale_pending:
        items.append(
            AttentionItem(
                kind="costs",
                severity="warning",
                title=f"{stale_pending} pending cost rows older than 48h",
                detail="Check provider sync or mark unavailable",
                href="/admin/costs",
            )
        )

    for st in await get_statements_comparison(db, months=6):
        if st.variance_pct is not None and abs(st.variance_pct) > 5.0:
            items.append(
                AttentionItem(
                    kind="costs",
                    severity="critical" if abs(st.variance_pct) > 15.0 else "warning",
                    title=f"Statement variance {st.variance_pct:+.1f}% ({st.provider})",
                    detail=f"{st.period_month.isoformat()} ledger vs statement",
                    href="/admin/costs",
                )
            )

    epoch = datetime.min.replace(tzinfo=UTC)
    items.sort(key=lambda i: (SEVERITY_ORDER[i.severity], -(i.at or epoch).timestamp()))
    return items[:30]


async def get_command_center(db: AsyncSession, range_key: RangeKey) -> CommandCenter:
    w = window(range_key)
    now = w.end
    current = await calls_between(db, w.start, w.end)
    previous = await calls_between(db, w.prev_start, w.start)
    live_extra = (
        await db.execute(
            select(Call, Organization.name)
            .join(Organization, Call.org_id == Organization.id)
            .where(Call.ended_at.is_(None), Call.started_at < w.start)
        )
    ).all()
    health = await get_system_health(db)

    ticks_source = list(live_extra) + current
    ticks = [
        SwitchboardTick(
            id=call.id,
            org_name=org_name,
            started_at=max(aware(call.started_at), w.start),
            duration_seconds=call_duration(call, now),
            outcome="failed" if is_failed(call) else call.outcome,
            live=call.ended_at is None,
            flagged=bool(flag_reasons(call)),
        )
        for call, org_name in ticks_source[:SWITCHBOARD_CAP]
    ]
    calls_only = [c for c, _ in current]
    return CommandCenter(
        range=range_key,
        window_start=w.start,
        window_end=w.end,
        bucket=w.bucket,
        status=health.status,
        status_reasons=health.reasons,
        capacity=health.capacity,
        pulse=pulse(calls_only, [c for c, _ in previous]),
        switchboard=ticks,
        switchboard_truncated=len(ticks_source) > SWITCHBOARD_CAP,
        outcomes=outcome_series(calls_only, w),
        attention=await attention_items(db, current, range_key, health),
    )
