from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.call import Call
from app.models.feedback import Feedback
from app.models.feedback_message import FeedbackMessage
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.models.user import User
from app.schemas.admin import (
    FeedbackBulkRequest,
    FeedbackDetail,
    FeedbackItem,
    FeedbackMessageItem,
    FeedbackPage,
    FeedbackReplyRequest,
    FeedbackUpdateRequest,
)
from app.services.admin.audit import record_admin_action
from app.services.admin.common import to_row


def _query(filters):
    assignee = aliased(User)
    return (
        select(
            Feedback,
            Organization.name,
            User.email,
            User.full_name,
            assignee.full_name,
            assignee.email,
        )
        .outerjoin(Organization, Feedback.org_id == Organization.id)
        .outerjoin(User, Feedback.user_id == User.id)
        .outerjoin(assignee, Feedback.assignee_id == assignee.id)
        .where(*filters)
        .order_by(Feedback.last_activity_at.desc(), Feedback.created_at.desc())
    )


def _item(row) -> FeedbackItem:
    fb, org_name, email, name, assignee_name, assignee_email = row
    return FeedbackItem(
        id=fb.id,
        org_id=fb.org_id,
        org_name=org_name,
        user_email=email,
        user_name=name,
        category=fb.category,
        rating=fb.rating,
        subject=fb.subject,
        message=fb.message,
        page=fb.page,
        status=fb.status,
        priority=fb.priority,
        assignee_id=fb.assignee_id,
        assignee_name=assignee_name,
        assignee_email=assignee_email,
        call_id=fb.call_id,
        context=fb.context if isinstance(fb.context, dict) else {},
        last_activity_at=fb.last_activity_at,
        awaiting=fb.awaiting,
        clinic_unread=bool(fb.clinic_unread),
        resolved_at=fb.resolved_at,
        created_at=fb.created_at,
    )


async def feedback_items(db: AsyncSession, *, org_id: UUID | None = None, limit: int = 5) -> list[FeedbackItem]:
    filters = [Feedback.org_id == org_id] if org_id else []
    return [_item(row) for row in (await db.execute(_query(filters).limit(limit))).all()]


def _view_filter(view: str | None, actor_id: UUID | None):
    if view == "needs_reply":
        return [Feedback.awaiting == "admin", Feedback.status != "resolved"]
    if view == "new":
        return [Feedback.status == "new"]
    if view == "mine" and actor_id is not None:
        return [Feedback.assignee_id == actor_id, Feedback.status != "resolved"]
    if view == "unassigned":
        return [Feedback.assignee_id.is_(None), Feedback.status != "resolved"]
    if view == "waiting_on_clinic":
        return [Feedback.status == "waiting_on_clinic"]
    if view == "bugs":
        return [Feedback.category == "bug", Feedback.status != "resolved"]
    if view == "resolved":
        return [Feedback.status == "resolved"]
    return []


async def _view_counts(db: AsyncSession, actor_id: UUID | None) -> dict[str, int]:
    all_rows = (
        await db.execute(select(Feedback.status, Feedback.category, Feedback.awaiting, Feedback.assignee_id))
    ).all()
    counts = {
        "needs_reply": 0,
        "new": 0,
        "mine": 0,
        "unassigned": 0,
        "waiting_on_clinic": 0,
        "bugs": 0,
        "resolved": 0,
    }
    for status_val, category_val, awaiting_val, assignee_val in all_rows:
        if awaiting_val == "admin" and status_val != "resolved":
            counts["needs_reply"] += 1
        if status_val == "new":
            counts["new"] += 1
        if actor_id is not None and assignee_val == actor_id and status_val != "resolved":
            counts["mine"] += 1
        if assignee_val is None and status_val != "resolved":
            counts["unassigned"] += 1
        if status_val == "waiting_on_clinic":
            counts["waiting_on_clinic"] += 1
        if category_val == "bug" and status_val != "resolved":
            counts["bugs"] += 1
        if status_val == "resolved":
            counts["resolved"] += 1
    return counts


async def list_feedback(
    db: AsyncSession,
    *,
    view: str | None = None,
    status: str | None = None,
    category: str | None = None,
    org_id: UUID | None = None,
    q: str | None = None,
    actor_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> FeedbackPage:
    filters = list(_view_filter(view, actor_id))
    if status:
        filters.append(Feedback.status == status)
    if category:
        filters.append(Feedback.category == category)
    if org_id:
        filters.append(Feedback.org_id == org_id)
    if q and q.strip():
        term = f"%{q.strip()}%"
        filters.append(
            or_(
                Feedback.subject.ilike(term),
                Feedback.message.ilike(term),
                Organization.name.ilike(term),
            )
        )
    total = await db.scalar(
        select(func.count(Feedback.id))
        .select_from(Feedback)
        .outerjoin(Organization, Feedback.org_id == Organization.id)
        .where(*filters)
    )
    rows = (await db.execute(_query(filters).limit(limit).offset(offset))).all()
    return FeedbackPage(
        items=[_item(row) for row in rows],
        total=int(total or 0),
        counts=await _view_counts(db, actor_id),
    )


async def get_feedback_detail(db: AsyncSession, feedback_id: UUID) -> FeedbackDetail | None:
    row = (await db.execute(_query([Feedback.id == feedback_id]))).first()
    if not row:
        return None
    item = _item(row)
    msg_rows = (
        await db.execute(
            select(FeedbackMessage, User.full_name, User.email)
            .outerjoin(User, FeedbackMessage.author_user_id == User.id)
            .where(FeedbackMessage.feedback_id == feedback_id)
            .order_by(FeedbackMessage.created_at.asc())
        )
    ).all()
    messages = [
        FeedbackMessageItem(
            id=m.id,
            feedback_id=m.feedback_id,
            author_user_id=m.author_user_id,
            author_name=full_name or email,
            author_kind=m.author_kind,
            body=m.body,
            internal=bool(m.internal),
            created_at=m.created_at,
        )
        for m, full_name, email in msg_rows
    ]
    clinic_summary = None
    if item.org_id is not None:
        org = await db.get(Organization, item.org_id)
        sub = await db.get(Subscription, item.org_id)
        if org is not None:
            clinic_summary = {
                "id": str(org.id),
                "name": org.name,
                "plan": sub.plan if sub else "none",
                "status": sub.status if sub else "none",
            }
    call_row = None
    if item.call_id is not None:
        call = await db.get(Call, item.call_id)
        if call is not None:
            call_row = to_row(call, item.org_name or "Unknown")
    return FeedbackDetail(item=item, messages=messages, clinic=clinic_summary, call=call_row)


async def reply_feedback(db: AsyncSession, feedback_id: UUID, req: FeedbackReplyRequest, actor: User) -> FeedbackDetail:
    fb = await db.get(Feedback, feedback_id)
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback not found")
    now = datetime.now(UTC)
    body = req.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="Reply body is required")
    msg = FeedbackMessage(
        feedback_id=fb.id,
        author_user_id=actor.id,
        author_kind="admin",
        body=body,
        internal=req.internal,
    )
    db.add(msg)
    fb.last_activity_at = now
    if not req.internal:
        fb.clinic_unread = True
        if req.resolve:
            fb.status = "resolved"
            fb.awaiting = "none"
            fb.resolved_at = now
        else:
            fb.status = "waiting_on_clinic"
            fb.awaiting = "clinic"
    record_admin_action(
        db,
        actor,
        "reply_feedback_internal" if req.internal else "reply_feedback",
        "feedback",
        fb.id,
        "Inbox: internal note"
        if req.internal
        else ("Inbox: replied and resolved" if req.resolve else "Inbox: replied to clinic"),
        {},
        {"internal": req.internal, "status": fb.status, "awaiting": fb.awaiting},
        fb.org_id,
    )
    await db.commit()
    detail = await get_feedback_detail(db, feedback_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Feedback not found")
    return detail


async def update_feedback(db: AsyncSession, feedback_id: UUID, req: FeedbackUpdateRequest, actor: User) -> FeedbackItem:
    fb = await db.get(Feedback, feedback_id)
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback not found")
    now = datetime.now(UTC)
    before = {
        "status": fb.status,
        "priority": fb.priority,
        "assignee_id": str(fb.assignee_id) if fb.assignee_id else None,
    }
    if req.status is not None:
        fb.status = req.status
        if req.status == "resolved":
            fb.resolved_at = now
            fb.awaiting = "none"
        elif fb.resolved_at is not None:
            fb.resolved_at = None
    if req.priority is not None:
        fb.priority = req.priority
    if "assignee_id" in req.model_fields_set:
        fb.assignee_id = req.assignee_id
    fb.last_activity_at = now
    after = {
        "status": fb.status,
        "priority": fb.priority,
        "assignee_id": str(fb.assignee_id) if fb.assignee_id else None,
    }
    record_admin_action(
        db,
        actor,
        "update_feedback",
        "feedback",
        fb.id,
        req.reason or f"Inbox: updated {fb.status}",
        before,
        after,
        fb.org_id,
    )
    await db.commit()
    row = (await db.execute(_query([Feedback.id == feedback_id]))).first()
    return _item(row)


async def bulk_update_feedback(db: AsyncSession, req: FeedbackBulkRequest, actor: User) -> int:
    now = datetime.now(UTC)
    rows = (await db.scalars(select(Feedback).where(Feedback.id.in_(req.ids)))).all()
    updated = 0
    for fb in rows:
        before = {"status": fb.status, "assignee_id": str(fb.assignee_id) if fb.assignee_id else None}
        if req.status is not None:
            fb.status = req.status
            if req.status == "resolved":
                fb.resolved_at = now
                fb.awaiting = "none"
        if "assignee_id" in req.model_fields_set and req.assignee_id is not None:
            fb.assignee_id = req.assignee_id
        fb.last_activity_at = now
        after = {"status": fb.status, "assignee_id": str(fb.assignee_id) if fb.assignee_id else None}
        record_admin_action(
            db,
            actor,
            "bulk_update_feedback",
            "feedback",
            fb.id,
            req.reason,
            before,
            after,
            fb.org_id,
        )
        updated += 1
    await db.commit()
    return updated


async def unread_count(db: AsyncSession) -> int:
    return int(
        await db.scalar(
            select(func.count(Feedback.id)).where(Feedback.awaiting == "admin", Feedback.status != "resolved")
        )
        or 0
    )
