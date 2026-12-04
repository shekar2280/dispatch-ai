import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class ProviderPrice(Base):
    __tablename__ = "provider_prices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider = Column(String, nullable=False)
    sku = Column(String, nullable=False)
    unit = Column(String, nullable=False)
    unit_price_usd = Column(Numeric(18, 10), nullable=False)
    included_per_month = Column(Numeric(18, 2), nullable=False, default=0)
    tier = Column(String, nullable=False, default="paid")
    effective_from = Column(DateTime(timezone=True), nullable=False)
    effective_to = Column(DateTime(timezone=True), nullable=True)
    source_url = Column(String, nullable=True)
    note = Column(String, nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "unit in ('input_token','cached_input_token','output_token','thinking_token','audio_second','character','minute')",
            name="provider_prices_unit_check",
        ),
        CheckConstraint("unit_price_usd >= 0", name="provider_prices_unit_price_check"),
        CheckConstraint("tier in ('free','paid')", name="provider_prices_tier_check"),
        Index("idx_provider_prices_lookup", "provider", "sku", "unit", "effective_from"),
    )
