from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.api.v1.feedback import FeedbackCreateRequest, submit_feedback
from app.core.config import settings
from app.models.feedback import Feedback


def _user():
    return SimpleNamespace(
        id=uuid4(),
        org_id=uuid4(),
        email="doctor@clinic.test",
        full_name="Dr. Asha Rao",
        role="doctor",
    )


def _client(post):
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value.post = post
    return mock_client


async def _stored(db_session, feedback_id):
    return (await db_session.scalars(select(Feedback).where(Feedback.id == UUID(feedback_id)))).first()


@pytest.mark.asyncio
async def test_feedback_is_stored_even_without_webhook(monkeypatch, db_session):
    monkeypatch.setattr(settings, "DISCORD_WEBHOOK_URL", "")
    monkeypatch.setattr(settings, "ADMIN_ALERT_WEBHOOK_URL", "")
    user = _user()
    req = FeedbackCreateRequest(category="review", rating=5, message="Great voice receptionist!")

    res = await submit_feedback(req, current_user=user, db=db_session)

    assert res["status"] == "received"
    assert res["notified"] is False
    row = await _stored(db_session, res["id"])
    assert row.org_id == user.org_id
    assert row.user_id == user.id
    assert row.category == "review"
    assert row.rating == 5
    assert row.status == "new"


@pytest.mark.asyncio
async def test_feedback_uses_admin_alert_webhook_fallback(monkeypatch, db_session):
    monkeypatch.setattr(settings, "DISCORD_WEBHOOK_URL", "")
    monkeypatch.setattr(settings, "ADMIN_ALERT_WEBHOOK_URL", "https://discord.com/api/webhooks/999/xyz")
    req = FeedbackCreateRequest(category="feedback", message="Works great with fallback env.")
    mock_post = AsyncMock(return_value=MagicMock(status_code=204))

    with patch("app.api.v1.feedback.httpx.AsyncClient", return_value=_client(mock_post)):
        res = await submit_feedback(req, current_user=_user(), db=db_session)

    assert res["notified"] is True
    assert mock_post.await_args.args[0] == "https://discord.com/api/webhooks/999/xyz"


@pytest.mark.asyncio
async def test_feedback_posts_discord_embed(monkeypatch, db_session):
    monkeypatch.setattr(settings, "DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/123/abc")
    req = FeedbackCreateRequest(
        category="review",
        rating=5,
        subject="Smooth booking",
        message="Patients love the Telugu voice flow.",
        page="/clinic/calls",
    )
    mock_post = AsyncMock(return_value=MagicMock(status_code=204))

    with patch("app.api.v1.feedback.httpx.AsyncClient", return_value=_client(mock_post)):
        res = await submit_feedback(req, current_user=_user(), db=db_session)

    assert res["notified"] is True
    mock_post.assert_awaited_once()
    embed = mock_post.await_args.kwargs["json"]["embeds"][0]
    assert embed["title"] == "Review: Smooth booking"
    assert embed["description"] == "Patients love the Telugu voice flow."
    assert any(f["name"] == "Rating" and "5/5" in f["value"] for f in embed["fields"])
    row = await _stored(db_session, res["id"])
    assert row.subject == "Smooth booking"
    assert row.page == "/clinic/calls"


@pytest.mark.asyncio
async def test_feedback_survives_discord_error(monkeypatch, db_session):
    monkeypatch.setattr(settings, "DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/123/abc")
    req = FeedbackCreateRequest(category="bug", message="Audio dropped on reconnect.")
    post = AsyncMock(side_effect=httpx.ConnectError("boom"))

    with patch("app.api.v1.feedback.httpx.AsyncClient", return_value=_client(post)):
        res = await submit_feedback(req, current_user=_user(), db=db_session)

    assert res["notified"] is False
    assert (await _stored(db_session, res["id"])).category == "bug"
