from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin_action import AdminAction
from app.models.organization import Organization
from app.models.user import User
from app.schemas.admin import AdminActionItem, AuditPage


def record_admin_action(
    db: AsyncSession,
    actor: User,
    action: str,
    target_type: str,
    target_id: str | UUID | None,
    reason: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    org_id: UUID | None = None,
) -> AdminAction:
    entry = AdminAction(
        actor_user_id=actor.id,
        actor_email=actor.email,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        org_id=org_id,
        reason=reason.strip(),
        before=before or {},
        after=after or {},
    )
    db.add(entry)
    return entry


def _item(entry: AdminAction, org_name: str | None) -> AdminActionItem:
    return AdminActionItem(
        id=entry.id,
        actor_email=entry.actor_email,
        action=entry.action,
        target_type=entry.target_type,
        target_id=entry.target_id,
        org_id=entry.org_id,
        org_name=org_name,
        reason=entry.reason,
        before=entry.before or {},
        after=entry.after or {},
        created_at=entry.created_at,
    )


async def list_admin_actions(
    db: AsyncSession,
    *,
    org_id: UUID | None = None,
    action: str | None = None,
    actor: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditPage:
    filters = []
    if org_id:
        filters.append(AdminAction.org_id == org_id)
    if action:
        filters.append(AdminAction.action == action)
    if actor:
        filters.append(AdminAction.actor_email.ilike(f"%{actor.strip()}%"))
    total = await db.scalar(select(func.count(AdminAction.id)).where(*filters))
    rows = (
        await db.execute(
            select(AdminAction, Organization.name)
            .outerjoin(Organization, AdminAction.org_id == Organization.id)
            .where(*filters)
            .order_by(AdminAction.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return AuditPage(items=[_item(entry, name) for entry, name in rows], total=int(total or 0))
