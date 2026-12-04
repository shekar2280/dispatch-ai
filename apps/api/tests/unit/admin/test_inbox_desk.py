from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.feedback import (
    FeedbackCreateRequest,
    submit_feedback,
)
from app.models.call import Call
from app.models.feedback import Feedback
from app.models.organization import Organization
from app.models.user import User
from app.schemas.admin import FeedbackBulkRequest, FeedbackReplyRequest
from app.services.admin.inbox import bulk_update_feedback, list_feedback, reply_feedback


@pytest.mark.asyncio
async def test_reply_sets_waiting_on_clinic_and_clinic_unread(db_session):
    org = Organization(id=uuid4(), name="Clinic I1", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    admin = User(id=uuid4(), email="ad1@example.com", full_name="Admin1", is_active=True, is_platform_admin=True)
    fb = Feedback(id=uuid4(), org_id=org.id, category="bug", message="Broken button", status="new", awaiting="admin")
    db_session.add_all([org, admin, fb])
    await db_session.commit()

    detail = await reply_feedback(db_session, fb.id, FeedbackReplyRequest(body="We fixed it!", internal=False), admin)
    assert detail.item.status == "waiting_on_clinic"
    assert detail.item.awaiting == "clinic"
    assert detail.item.clinic_unread is True


@pytest.mark.asyncio
async def test_view_counts(db_session):
    org = Organization(id=uuid4(), name="Clinic I4", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    admin = User(id=uuid4(), email="ad4@example.com", full_name="Admin4", is_active=True, is_platform_admin=True)
    db_session.add_all(
        [
            org,
            admin,
            Feedback(id=uuid4(), org_id=org.id, category="bug", message="Bug 1", status="new", awaiting="admin"),
            Feedback(
                id=uuid4(),
                org_id=org.id,
                category="help",
                message="Help 1",
                status="waiting_on_clinic",
                awaiting="clinic",
                assignee_id=admin.id,
            ),
            Feedback(id=uuid4(), org_id=org.id, category="review", message="Good", status="resolved", awaiting="none"),
        ]
    )
    await db_session.commit()

    page = await list_feedback(db_session, actor_id=admin.id)
    assert page.counts["needs_reply"] >= 1
    assert page.counts["new"] >= 1
    assert page.counts["mine"] >= 1
    assert page.counts["waiting_on_clinic"] >= 1
    assert page.counts["bugs"] >= 1
    assert page.counts["resolved"] >= 1


@pytest.mark.asyncio
async def test_bulk_resolve_audits_each(db_session):
    org = Organization(id=uuid4(), name="Clinic I5", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    admin = User(id=uuid4(), email="ad5@example.com", full_name="Admin5", is_active=True, is_platform_admin=True)
    f1 = Feedback(id=uuid4(), org_id=org.id, category="bug", message="B1", status="open", awaiting="admin")
    f2 = Feedback(id=uuid4(), org_id=org.id, category="bug", message="B2", status="open", awaiting="admin")
    db_session.add_all([org, admin, f1, f2])
    await db_session.commit()

    updated = await bulk_update_feedback(
        db_session, FeedbackBulkRequest(ids=[f1.id, f2.id], status="resolved", reason="Resolved batch"), admin
    )
    assert updated == 2
    await db_session.refresh(f1)
    await db_session.refresh(f2)
    assert f1.status == "resolved"
    assert f2.status == "resolved"


@pytest.mark.asyncio
async def test_call_id_must_belong_to_org(db_session):
    org1 = Organization(id=uuid4(), name="Clinic C1", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    org2 = Organization(id=uuid4(), name="Clinic C2", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    doc2 = User(id=uuid4(), org_id=org2.id, email="docc@example.com", full_name="DocC", role="doctor")
    call1 = Call(id=uuid4(), org_id=org1.id, caller_phone="+919000000099", started_at=datetime.now(UTC))
    db_session.add_all([org1, org2, doc2, call1])
    await db_session.commit()

    with pytest.raises(HTTPException) as exc:
        await submit_feedback(
            FeedbackCreateRequest(category="bug", message="Call broke", call_id=call1.id),
            current_user=doc2,
            db=db_session,
        )
    assert exc.value.status_code == 404
