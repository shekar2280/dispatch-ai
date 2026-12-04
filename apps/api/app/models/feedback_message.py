import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class FeedbackMessage(Base):
    __tablename__ = "feedback_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    feedback_id = Column(UUID(as_uuid=True), ForeignKey("feedback.id", ondelete="CASCADE"), nullable=False)
    author_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_kind = Column(String, nullable=False)
    body = Column(String, nullable=False)
    internal = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("author_kind in ('admin','clinic','system')", name="feedback_messages_author_kind_check"),
        Index("idx_feedback_messages_thread", "feedback_id", "created_at"),
    )
