import uuid

from sqlalchemy import Column, Date, DateTime, ForeignKey, String, func
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.database import Base

appointment_status_enum = SQLEnum(
    "booked",
    "arrived",
    "completed",
    "cancelled",
    "no_show",
    name="appointment_status",
    create_type=False,
    values_callable=lambda x: [e.value if hasattr(e, "value") else str(e) for e in x],
)


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(UUID(as_uuid=True), nullable=False)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    source = Column(String, nullable=False, default="staff")
    status = Column(appointment_status_enum, nullable=False, default="booked")
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    arrived_at = Column(DateTime(timezone=True), nullable=True)
    called_in_at = Column(DateTime(timezone=True), nullable=True)
    chief_complaint = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    vitals = Column(JSONB, nullable=True)
    prescription = Column(JSONB, nullable=True)
    bill_items = Column(JSONB, nullable=False, default=list)
    custom_fields = Column(JSONB, nullable=False, default=dict)
    billed_on = Column(Date, nullable=True)
    billed_at = Column(DateTime(timezone=True), nullable=True)
    cancellation_reason = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
