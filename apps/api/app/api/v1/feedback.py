import logging
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.call import Call
from app.models.feedback import Feedback
from app.models.subscription import Subscription
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()

_CATEGORY_LABELS = {
    "feedback": "Feedback",
    "review": "Review",
    "bug": "Bug Report",
    "feature": "Feature Request",
    "help": "Help Request",
}

_CATEGORY_COLORS = {
    "feedback": 0x0EA5E9,
    "review": 0x10B981,
    "bug": 0xEF4444,
    "feature": 0x6366F1,
    "help": 0xF59E0B,
}


class FeedbackCreateRequest(BaseModel):
    category: Literal["feedback", "review", "bug", "feature", "help"] = "feedback"
    rating: int | None = Field(default=None, ge=1, le=5)
    subject: str | None = Field(default=None, max_length=120)
    message: str = Field(..., min_length=5, max_length=1500)
    page: str | None = Field(default=None, max_length=200)
    call_id: UUID | None = None
    context: dict[str, Any] | None = None


async def _notify_discord(req: FeedbackCreateRequest, message: str, current_user: User) -> bool:
    webhook_url = (settings.DISCORD_WEBHOOK_URL or settings.ADMIN_ALERT_WEBHOOK_URL or "").strip()
    if not webhook_url:
        return False

    label = _CATEGORY_LABELS.get(req.category, "Feedback")
    subject = (req.subject or "").strip()
    title = f"{label}: {subject}" if subject else f"New {label}"
    sender = current_user.full_name or current_user.email or str(current_user.id)

    fields = [
        {"name": "Category", "value": label, "inline": True},
        {"name": "From", "value": f"{sender} ({current_user.role or 'member'})", "inline": True},
    ]
    if req.rating is not None:
        stars = "★" * req.rating + "☆" * (5 - req.rating)
        fields.append({"name": "Rating", "value": f"{stars} ({req.rating}/5)", "inline": True})
    if req.page:
        fields.append({"name": "Page", "value": req.page.strip()[:200], "inline": True})
    fields.append({"name": "Org ID", "value": str(current_user.org_id), "inline": False})

    payload = {
        "username": "Dispatch AI Feedback",
        "embeds": [
            {
                "title": title[:256],
                "description": message,
                "color": _CATEGORY_COLORS.get(req.category, 0x0EA5E9),
                "fields": fields,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(webhook_url, json=payload)
    except httpx.HTTPError as exc:
        logger.warning("Discord webhook request failed: %s", type(exc).__name__)
        return False
    if resp.status_code >= 400:
        logger.warning("Discord webhook returned status=%s", resp.status_code)
        return False
    return True


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    req: FeedbackCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not associated with a clinic organization.",
        )

    message = req.message.strip()
    if len(message) < 5:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter at least 5 characters.",
        )

    if req.call_id is not None:
        call = await db.get(Call, req.call_id)
        if call is None or call.org_id != current_user.org_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found for this organization.")

    sub = await db.get(Subscription, current_user.org_id)
    ctx = dict(req.context) if isinstance(req.context, dict) else {}
    ctx["role"] = getattr(current_user.role, "value", current_user.role)
    ctx["plan"] = sub.plan if sub else "none"
    ctx["subscription_status"] = sub.status if sub else "none"

    now = datetime.now(UTC)
    row = Feedback(
        org_id=current_user.org_id,
        user_id=current_user.id,
        category=req.category,
        rating=req.rating,
        subject=(req.subject or "").strip() or None,
        message=message,
        page=(req.page or "").strip()[:200] or None,
        status="new",
        priority="normal",
        call_id=req.call_id,
        context=ctx,
        last_activity_at=now,
        awaiting="admin",
        clinic_unread=False,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)

    notified = await _notify_discord(req, message, current_user)
    return {"status": "received", "id": str(row.id), "notified": notified}
