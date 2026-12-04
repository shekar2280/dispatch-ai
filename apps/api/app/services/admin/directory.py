from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.organization import Organization
from app.models.user import User
from app.schemas.admin import (
    DataOverview,
    DeletionQueueItem,
    PlatformAdmin,
    RangeKey,
    SearchHit,
    SearchResult,
)
from app.services.admin.clinics import last_sign_ins
from app.services.admin.common import aware, window
from app.services.admin.health import read_jobs


async def search(db: AsyncSession, q: str) -> SearchResult:
    term = q.strip()
    if len(term) < 2:
        return SearchResult(hits=[])
    like = f"%{term}%"
    hits: list[SearchHit] = []

    orgs = (
        await db.scalars(
            select(Organization)
            .where(
                or_(
                    Organization.name.ilike(like),
                    Organization.city.ilike(like),
                    Organization.phone.ilike(like),
                    Organization.inbound_voice_number.ilike(like),
                )
            )
            .limit(6)
        )
    ).all()
    hits += [
        SearchHit(
            kind="clinic",
            id=str(o.id),
            title=o.name,
            subtitle=", ".join(p for p in (o.city, o.inbound_voice_number) if p) or "Clinic",
            href=f"/admin/clinics/{o.id}",
        )
        for o in orgs
    ]

    users = (
        await db.execute(
            select(User, Organization.name)
            .outerjoin(Organization, User.org_id == Organization.id)
            .where(or_(User.email.ilike(like), User.full_name.ilike(like)))
            .limit(6)
        )
    ).all()
    hits += [
        SearchHit(
            kind="user",
            id=str(u.id),
            title=u.full_name,
            subtitle=f"{u.email}, {org_name or 'Platform admin'}",
            href=f"/admin/clinics/{u.org_id}" if u.org_id else "/admin/audit",
        )
        for u, org_name in users
    ]

    call_filter = [Call.caller_phone.ilike(like)]
    if len(term) >= 6:
        call_filter.append(cast(Call.id, String).ilike(f"{term.lower()}%"))
    calls = (
        await db.execute(
            select(Call, Organization.name)
            .join(Organization, Call.org_id == Organization.id)
            .where(or_(*call_filter))
            .order_by(Call.started_at.desc())
            .limit(6)
        )
    ).all()
    hits += [
        SearchHit(
            kind="call",
            id=str(c.id),
            title=c.caller_phone,
            subtitle=f"{org_name}, {aware(c.started_at).strftime('%d %b %H:%M UTC')}",
            href=f"/admin/calls?call={c.id}",
        )
        for c, org_name in calls
    ]
    return SearchResult(hits=hits)


async def get_data_overview(db: AsyncSession, range_key: RangeKey) -> DataOverview:
    w = window(range_key)
    admins = (await db.scalars(select(User).where(User.is_platform_admin.is_(True)).order_by(User.email))).all()
    sign_ins = await last_sign_ins(db, [a.id for a in admins])
    queue = (
        await db.scalars(
            select(Organization).where(Organization.purge_after.is_not(None)).order_by(Organization.purge_after.asc())
        )
    ).all()
    purged = await db.scalar(
        select(func.count(Call.id)).where(Call.audio_purged_at.is_not(None), Call.audio_purged_at >= w.start)
    )
    jobs = await read_jobs(datetime.now(UTC))
    return DataOverview(
        admins=[
            PlatformAdmin(id=a.id, email=a.email, full_name=a.full_name, last_sign_in_at=sign_ins.get(UUID(str(a.id))))
            for a in admins
        ],
        deletion_queue=[
            DeletionQueueItem(org_id=o.id, org_name=o.name, deleted_at=o.deleted_at, purge_after=o.purge_after)
            for o in queue
        ],
        recordings_purged_in_window=int(purged or 0),
        transcripts_retention_days=settings.VOICE_TRANSCRIPT_RETENTION_DAYS,
        audio_retention_days=settings.VOICE_AUDIO_RETENTION_DAYS,
        retention_job=next((j for j in jobs if j.name == "retention_sweep"), None),
    )
