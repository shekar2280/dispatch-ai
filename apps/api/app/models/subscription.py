from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class Subscription(Base):
    __tablename__ = "subscriptions"

    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    plan = Column(String, nullable=False, default="free")
    status = Column(String, nullable=False, default="active")
    voice_minutes = Column(Integer, nullable=False, default=60)
    voice_seconds_used = Column(Integer, nullable=False, default=0)
    period_ends_at = Column(DateTime(timezone=True), nullable=False)
