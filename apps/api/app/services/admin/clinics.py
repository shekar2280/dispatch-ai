from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import bindparam, delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.invitation import Invitation
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.models.usage_cost import UsageCost
from app.models.user import User
from app.schemas.admin import (
    ClinicActionRequest,
    ClinicDetail,
    ClinicPage,
    ClinicRow,
    ClinicUsage,
    Funnel,
    FunnelStep,
    PendingInvite,
    RangeKey,
    SetupCheck,
    TeamMember,
)
from app.services.admin.audit import list_admin_actions, record_admin_action
from app.services.admin.common import (
    aware,
    calls_between,
    outcome_key,
    outcome_series,
    ratio,
    to_row,
    window,
)
from app.services.admin.inbox import feedback_items

PLANS = ("free", "starter", "pro")


def _role(user: User) -> str | None:
    return getattr(user.role, "value", user.role)


def has_weekly_hours(org: Organization) -> bool:
    hours = org.weekly_hours if isinstance(org.weekly_hours, dict) else {}
    return any(bool(windows) for windows in hours.values())


async def last_sign_ins(db: AsyncSession, user_ids: list[UUID]) -> dict[UUID, datetime]:
    if not user_ids:
        return {}
    stmt = text("select id, last_sign_in_at from auth.users where id in :ids").bindparams(
        bindparam("ids", expanding=True)
    )
    try:
        nested = db.begin_nested() if hasattr(db, "begin_nested") else None
        if nested is not None:
            async with nested:
                rows = (await db.execute(stmt, {"ids": list(user_ids)})).all()
        else:
            rows = (await db.execute(stmt, {"ids": list(user_ids)})).all()
    except Exception:
        return {}
    return {UUID(str(uid)): aware(at) for uid, at in rows if at is not None}


def setup_checks(
    org: Organization,
    sub: Subscription | None,
    active_doctors: int,
    invitations: list[Invitation],
    now: datetime,
) -> list[SetupCheck]:
    remaining = (sub.voice_minutes * 60 - sub.voice_seconds_used) if sub else 0
    expired = [i for i in invitations if aware(i.expires_at) < now]
    status = sub.status if sub else None
    return [
        SetupCheck(
            key="voice_number",
            ok=bool(org.inbound_voice_number),
            blocking=True,
            detail=f"Patients call {org.inbound_voice_number}"
            if org.inbound_voice_number
            else "No inbound number. Patients cannot reach the voice receptionist.",
        ),
        SetupCheck(
            key="weekly_hours",
            ok=has_weekly_hours(org),
            blocking=True,
            detail="Opening hours are set"
            if has_weekly_hours(org)
            else "No opening hours. The receptionist cannot offer any slot.",
        ),
        SetupCheck(
            key="doctor",
            ok=active_doctors > 0,
            blocking=True,
            detail=f"{active_doctors} active doctor{'s' if active_doctors != 1 else ''}"
            if active_doctors
            else "No active doctor. Nothing can be booked.",
        ),
        SetupCheck(
            key="subscription",
            ok=status in ("active", "trialing"),
            blocking=True,
            detail=f"Subscription is {status}" if status else "No subscription row. Voice admission will fail.",
        ),
        SetupCheck(
            key="minutes",
            ok=remaining >= settings.VOICE_MIN_CALL_SECONDS,
            blocking=True,
            detail=f"{max(0, remaining) // 60} voice minutes left"
            if remaining >= settings.VOICE_MIN_CALL_SECONDS
            else "Out of voice minutes. New calls are rejected until minutes are granted.",
        ),
        SetupCheck(
            key="invitations",
            ok=not expired,
            blocking=False,
            detail="No expired invitations"
            if not expired
            else f"{len(expired)} invitation{'s' if len(expired) != 1 else ''} expired before being accepted",
        ),
    ]


def clinic_state(
    org: Organization, last_call_at: datetime | None, last_sign_in_at: datetime | None, now: datetime
) -> str:
    if org.deleted_at is not None or org.purge_after is not None:
        return "deleting"
    if last_call_at and last_call_at >= now - timedelta(days=7):
        return "active"
    activity = max([d for d in (last_call_at, last_sign_in_at) if d is not None], default=None)
    created = aware(org.created_at) if org.created_at else now
    if not last_call_at and created >= now - timedelta(days=30):
        return "setting_up"
    if activity is None or activity < now - timedelta(days=30):
        return "dormant"
    if not last_call_at:
        return "setting_up"
    return "quiet"


async def _org_facts(db: AsyncSession, since: datetime, org_ids: list[UUID] | None = None):
    def scoped(query, column):
        return query.where(column.in_(org_ids)) if org_ids is not None else query

    last_calls = dict(
        (
            await db.execute(scoped(select(Call.org_id, func.max(Call.started_at)).group_by(Call.org_id), Call.org_id))
        ).all()
    )
    window_calls = dict(
        (
            await db.execute(
                scoped(
                    select(Call.org_id, func.count(Call.id)).where(Call.started_at >= since).group_by(Call.org_id),
                    Call.org_id,
                )
            )
        ).all()
    )
    doctors = dict(
        (
            await db.execute(
                scoped(
                    select(User.org_id, func.count(User.id))
                    .where(User.role == "doctor", User.is_active.is_(True), User.deleted_at.is_(None))
                    .group_by(User.org_id),
                    User.org_id,
                )
            )
        ).all()
    )
    users = (await db.execute(scoped(select(User.org_id, User.id).where(User.org_id.is_not(None)), User.org_id))).all()
    invites: dict[UUID, list[Invitation]] = {}
    for invite in (await db.scalars(scoped(select(Invitation), Invitation.org_id))).all():
        invites.setdefault(invite.org_id, []).append(invite)
    sign_ins = await last_sign_ins(db, [uid for _, uid in users])
    org_sign_in: dict[UUID, datetime] = {}
    for org_id, uid in users:
        at = sign_ins.get(uid)
        if at and (org_id not in org_sign_in or at > org_sign_in[org_id]):
            org_sign_in[org_id] = at
    return last_calls, window_calls, doctors, invites, org_sign_in


async def list_clinics(
    db: AsyncSession,
    *,
    range_key: RangeKey,
    search: str | None = None,
    plan: str | None = None,
    status: str | None = None,
    state: str | None = None,
    attention: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> ClinicPage:
    now = datetime.now(UTC)
    w = window(range_key, now)
    rows = (
        await db.execute(
            select(Organization, Subscription)
            .outerjoin(Subscription, Organization.id == Subscription.org_id)
            .order_by(Organization.created_at.desc())
        )
    ).all()
    last_calls, window_calls, doctors, invites, sign_ins = await _org_facts(db, w.start)

    items: list[ClinicRow] = []
    for org, sub in rows:
        last_call = aware(last_calls[org.id]) if last_calls.get(org.id) else None
        checks = setup_checks(org, sub, int(doctors.get(org.id, 0)), invites.get(org.id, []), now)
        items.append(
            ClinicRow(
                id=org.id,
                name=org.name,
                city=org.city,
                country_code=org.country_code,
                plan=sub.plan if sub else "none",
                status=sub.status if sub else "none",
                state=clinic_state(org, last_call, sign_ins.get(org.id), now),
                voice_minutes=sub.voice_minutes if sub else 0,
                voice_seconds_used=sub.voice_seconds_used if sub else 0,
                calls_in_window=int(window_calls.get(org.id, 0)),
                last_call_at=last_call,
                last_sign_in_at=sign_ins.get(org.id),
                created_at=org.created_at,
                failing_checks=sum(1 for c in checks if not c.ok and c.blocking),
            )
        )

    state_counts: dict[str, int] = {}
    plan_counts: dict[str, int] = dict.fromkeys(PLANS, 0)
    for item in items:
        state_counts[item.state] = state_counts.get(item.state, 0) + 1
        plan_counts[item.plan] = plan_counts.get(item.plan, 0) + 1

    term = (search or "").strip().lower()
    filtered = [
        item
        for item in items
        if (not term or term in item.name.lower() or term in (item.city or "").lower())
        and (not plan or item.plan == plan)
        and (not status or item.status == status)
        and (not state or item.state == state)
        and (not attention or item.failing_checks > 0)
    ]
    return ClinicPage(
        items=filtered[offset : offset + limit],
        total=len(filtered),
        state_counts=state_counts,
        plan_counts=plan_counts,
    )


async def get_funnel(db: AsyncSession, range_key: RangeKey) -> Funnel:
    w = window(range_key)
    orgs = (
        await db.scalars(
            select(Organization).where(Organization.created_at >= w.start).order_by(Organization.created_at.desc())
        )
    ).all()
    ids = [o.id for o in orgs]
    with_doctor = (
        set((await db.scalars(select(User.org_id).where(User.org_id.in_(ids), User.role == "doctor"))).all())
        if ids
        else set()
    )
    with_call = set((await db.scalars(select(Call.org_id).where(Call.org_id.in_(ids)))).all()) if ids else set()
    with_booking = (
        set((await db.scalars(select(Call.org_id).where(Call.org_id.in_(ids), Call.outcome == "booking"))).all())
        if ids
        else set()
    )
    tests = [
        ("signed_up", lambda o: True),
        ("hours_set", has_weekly_hours),
        ("doctor_added", lambda o: o.id in with_doctor),
        ("number_assigned", lambda o: bool(o.inbound_voice_number)),
        ("first_call", lambda o: o.id in with_call),
        ("first_booking", lambda o: o.id in with_booking),
    ]
    steps: list[FunnelStep] = []
    remaining = list(orgs)
    for key, test in tests:
        passed = [o for o in remaining if test(o)]
        stuck = [o for o in remaining if not test(o)]
        steps.append(
            FunnelStep(
                key=key,
                count=len(passed),
                stuck=[{"id": str(o.id), "name": o.name} for o in stuck[:12]],
            )
        )
        remaining = passed
    return Funnel(range=range_key, steps=steps)


async def get_clinic_detail(db: AsyncSession, org_id: UUID, range_key: RangeKey) -> ClinicDetail | None:
    org = await db.get(Organization, org_id)
    if not org:
        return None
    now = datetime.now(UTC)
    w = window(range_key, now)
    sub = await db.get(Subscription, org_id)
    users = (
        await db.scalars(select(User).where(User.org_id == org_id).order_by(User.role.asc(), User.full_name.asc()))
    ).all()
    invitations = (await db.scalars(select(Invitation).where(Invitation.org_id == org_id))).all()
    sign_ins = await last_sign_ins(db, [u.id for u in users])
    active_doctors = sum(1 for u in users if _role(u) == "doctor" and u.is_active and u.deleted_at is None)

    window_calls = await calls_between(db, w.start, now, org_id=org_id)
    calls_only = [c for c, _ in window_calls]
    outcomes: dict[str, int] = {}
    for call in calls_only:
        key = outcome_key(call)
        outcomes[key] = outcomes.get(key, 0) + 1
    answered = sum(1 for c in calls_only if c.ended_at is not None)
    last_call_at = await db.scalar(select(func.max(Call.started_at)).where(Call.org_id == org_id))
    recent = (
        await db.scalars(select(Call).where(Call.org_id == org_id).order_by(Call.started_at.desc()).limit(10))
    ).all()
    org_sign_in = max(sign_ins.values(), default=None)

    return ClinicDetail(
        id=org.id,
        name=org.name,
        phone=org.phone,
        city=org.city,
        country_code=org.country_code,
        timezone=org.timezone,
        currency_code=org.currency_code,
        inbound_voice_number=org.inbound_voice_number,
        specialty=org.specialty,
        created_at=org.created_at,
        deleted_at=org.deleted_at,
        purge_after=org.purge_after,
        plan=sub.plan if sub else "none",
        status=sub.status if sub else "none",
        state=clinic_state(org, aware(last_call_at) if last_call_at else None, org_sign_in, now),
        checks=setup_checks(org, sub, active_doctors, list(invitations), now),
        usage=ClinicUsage(
            voice_minutes=sub.voice_minutes if sub else 0,
            voice_seconds_used=sub.voice_seconds_used if sub else 0,
            calls_in_window=len(calls_only),
            outcomes=outcomes,
            booking_rate=ratio(outcomes.get("booking", 0), answered),
            cost_usd=round(
                float(
                    await db.scalar(
                        select(func.coalesce(func.sum(UsageCost.amount_usd), 0)).where(
                            UsageCost.org_id == org.id,
                            UsageCost.occurred_at >= w.start,
                            UsageCost.occurred_at < w.end,
                        )
                    )
                    or 0
                ),
                4,
            ),
            series=outcome_series(calls_only, w),
        ),
        team=[
            TeamMember(
                id=u.id,
                email=u.email,
                full_name=u.full_name,
                role=_role(u),
                is_active=bool(u.is_active) and u.deleted_at is None,
                is_platform_admin=bool(u.is_platform_admin),
                last_sign_in_at=sign_ins.get(u.id),
            )
            for u in users
        ],
        invitations=[
            PendingInvite(
                id=i.id,
                email=i.email,
                role=getattr(i.role, "value", i.role),
                expires_at=aware(i.expires_at),
                expired=aware(i.expires_at) < now,
            )
            for i in invitations
        ],
        recent_calls=[to_row(c, org.name, now) for c in recent],
        feedback=await feedback_items(db, org_id=org_id, limit=5),
        actions=(await list_admin_actions(db, org_id=org_id, limit=10)).items,
    )


def _require(value, message: str):
    if value is None:
        raise HTTPException(status_code=422, detail=message)
    return value


async def apply_clinic_action(db: AsyncSession, org_id: UUID, req: ClinicActionRequest, actor: User) -> None:
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Clinic not found")
    sub = await db.get(Subscription, org_id)

    if req.action in ("grant_minutes", "set_plan", "set_status") and not sub:
        raise HTTPException(status_code=409, detail="This clinic has no subscription row to change.")

    if req.action == "grant_minutes":
        minutes = _require(req.minutes, "Enter how many minutes to grant.")
        before = {"voice_minutes": sub.voice_minutes}
        sub.voice_minutes = (sub.voice_minutes or 0) + minutes
        record_admin_action(
            db,
            actor,
            "grant_minutes",
            "subscription",
            org_id,
            req.reason,
            before,
            {"voice_minutes": sub.voice_minutes, "granted": minutes},
            org_id,
        )
    elif req.action == "set_plan":
        plan = _require(req.plan, "Choose a plan.")
        before = {"plan": sub.plan}
        sub.plan = plan
        record_admin_action(db, actor, "set_plan", "subscription", org_id, req.reason, before, {"plan": plan}, org_id)
    elif req.action == "set_status":
        new_status = _require(req.status, "Choose a status.")
        before = {"status": sub.status}
        sub.status = new_status
        record_admin_action(
            db, actor, "set_status", "subscription", org_id, req.reason, before, {"status": new_status}, org_id
        )
    elif req.action == "set_user_active":
        user = await db.get(User, _require(req.user_id, "Choose a team member."))
        active = _require(req.active, "Choose active or inactive.")
        if not user or user.org_id != org_id:
            raise HTTPException(status_code=404, detail="That person is not on this clinic's team.")
        if user.id == actor.id:
            raise HTTPException(status_code=409, detail="You cannot deactivate your own account.")
        if _role(user) == "doctor" and active is False:
            raise HTTPException(
                status_code=409,
                detail="The clinic doctor cannot be deactivated. Change the subscription status to suspend the clinic.",
            )
        before = {"is_active": bool(user.is_active)}
        user.is_active = active
        record_admin_action(
            db,
            actor,
            "set_user_active",
            "user",
            user.id,
            req.reason,
            before,
            {"is_active": active, "email": user.email},
            org_id,
        )
    elif req.action == "revoke_invitation":
        invite = await db.get(Invitation, _require(req.invitation_id, "Choose an invitation."))
        if not invite or invite.org_id != org_id:
            raise HTTPException(status_code=404, detail="Invitation not found for this clinic.")
        before = {"email": invite.email, "role": getattr(invite.role, "value", invite.role)}
        await db.execute(delete(Invitation).where(Invitation.id == invite.id))
        record_admin_action(db, actor, "revoke_invitation", "invitation", invite.id, req.reason, before, {}, org_id)
    elif req.action == "cancel_deletion":
        if org.purge_after is None:
            raise HTTPException(status_code=409, detail="This clinic is not scheduled for deletion.")
        if aware(org.purge_after) <= datetime.now(UTC):
            raise HTTPException(status_code=410, detail="The deletion grace period has ended.")
        from app.services.account.deletion_sweep import restore_scheduled_org

        before = {"purge_after": aware(org.purge_after).isoformat()}
        await restore_scheduled_org(db, org)
        record_admin_action(db, actor, "cancel_deletion", "organization", org_id, req.reason, before, {}, org_id)

    await db.commit()
    if req.action == "set_user_active" and req.user_id:
        from app.core.security import restore_user_sessions, revoke_user_sessions

        if req.active:
            await restore_user_sessions(req.user_id)
        else:
            await revoke_user_sessions(req.user_id)
