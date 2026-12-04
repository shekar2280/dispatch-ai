import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.database import Base


class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    category = Column(String, nullable=False)
    rating = Column(SmallInteger, nullable=True)
    subject = Column(String, nullable=True)
    message = Column(String, nullable=False)
    page = Column(String, nullable=True)
    status = Column(String, nullable=False, default="new")
    priority = Column(String, nullable=False, default="normal")
    assignee_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    call_id = Column(UUID(as_uuid=True), ForeignKey("calls.id", ondelete="SET NULL"), nullable=True)
    context = Column(JSONB, nullable=False, default=dict)
    last_activity_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    awaiting = Column(String, nullable=False, default="admin")
    clinic_unread = Column(Boolean, nullable=False, default=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("status in ('new','open','waiting_on_clinic','resolved')", name="feedback_status_check"),
        CheckConstraint("priority in ('low','normal','high','urgent')", name="feedback_priority_check"),
        CheckConstraint("awaiting in ('admin','clinic','none')", name="feedback_awaiting_check"),
    )
