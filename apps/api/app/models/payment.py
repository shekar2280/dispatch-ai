import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base

payment_status_enum = SQLEnum(
    "paid",
    "pending",
    "refunded",
    name="payment_status",
    create_type=False,
    values_callable=lambda x: [e.value if hasattr(e, "value") else str(e) for e in x],
)


class Payment(Base):
    __tablename__ = "payments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    appointment_id = Column(
        UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    amount = Column(Numeric(12, 2), nullable=False)
    status = Column(payment_status_enum, nullable=False)
    method = Column(String, nullable=False)
    reference = Column(String, nullable=True)
    idempotency_key = Column(String, nullable=True)
    received_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
