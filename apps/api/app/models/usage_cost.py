import uuid

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.database import Base


class UsageCost(Base):
    __tablename__ = "usage_costs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_id = Column(UUID(as_uuid=True), ForeignKey("calls.id", ondelete="SET NULL"), nullable=True)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    provider = Column(String, nullable=False)
    component = Column(String, nullable=False)
    sku = Column(String, nullable=False)
    unit = Column(String, nullable=False)
    quantity = Column(Numeric(18, 4), nullable=False)
    unit_price_usd = Column(Numeric(18, 10), nullable=True)
    amount = Column(Numeric(14, 6), nullable=True)
    currency = Column(String, nullable=True)
    amount_usd = Column(Numeric(14, 6), nullable=True)
    source = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    provider_ref = Column(String, nullable=False)
    price_id = Column(UUID(as_uuid=True), ForeignKey("provider_prices.id", ondelete="SET NULL"), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    raw = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "component in ('telephony','sip','stt','tts','llm','agent','other')",
            name="usage_costs_component_check",
        ),
        CheckConstraint(
            "source in ('provider_reported','metered','unpriced')",
            name="usage_costs_source_check",
        ),
        CheckConstraint(
            "status in ('pending','final','unavailable')",
            name="usage_costs_status_check",
        ),
        UniqueConstraint("provider", "component", "provider_ref", name="uq_usage_costs_provider_component_ref"),
        Index("idx_usage_costs_occurred", "occurred_at"),
        Index("idx_usage_costs_call", "call_id"),
    )
