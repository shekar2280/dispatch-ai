import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.database import Base


class Call(Base):
    __tablename__ = "calls"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    caller_phone = Column(String, nullable=False)
    patient_id = Column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="SET NULL"), nullable=True)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    reserved_seconds = Column(Integer, nullable=True)
    billed_seconds = Column(Integer, nullable=True)
    transcript = Column(JSONB, nullable=False, default=list)
    summary = Column(String, nullable=True)
    recording_path = Column(String, nullable=True)
    audio_purged_at = Column(DateTime(timezone=True), nullable=True)
    outcome = Column(String, nullable=True)
    end_reason = Column(String, nullable=True)
    telemetry = Column(JSONB, nullable=True)
    transferred_to_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    transferred_at = Column(DateTime(timezone=True), nullable=True)
    twilio_call_sid = Column(String, nullable=True, index=True)
    twilio_child_sid = Column(String, nullable=True)
    language = Column(String, nullable=True)
    cost_status = Column(String, nullable=False, default="pending")
