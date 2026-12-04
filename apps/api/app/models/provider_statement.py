import uuid

from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class ProviderStatement(Base):
    __tablename__ = "provider_statements"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider = Column(String, nullable=False)
    period_month = Column(Date, nullable=False)
    amount = Column(Numeric(14, 4), nullable=False)
    currency = Column(String, nullable=False)
    amount_usd = Column(Numeric(14, 4), nullable=False)
    source = Column(String, nullable=False)
    note = Column(String, nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("source in ('api','manual')", name="provider_statements_source_check"),
        UniqueConstraint("provider", "period_month", "source", name="uq_provider_statements_provider_month_source"),
    )
