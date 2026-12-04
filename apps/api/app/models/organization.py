import uuid

from sqlalchemy import Column, DateTime, Numeric, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.database import Base


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    address = Column(String, nullable=True)
    city = Column(String, nullable=True)
    country_code = Column(String(2), nullable=False)
    emergency_phone = Column(String, nullable=True)
    timezone = Column(String, nullable=False)
    currency_code = Column(String(3), nullable=False)
    inbound_voice_number = Column(String, nullable=True, unique=True)
    voice_settings = Column(JSONB, nullable=False, default=dict)

    slot_minutes = Column(SmallInteger, nullable=False, default=30)
    patients_per_slot = Column(SmallInteger, nullable=False, default=1)
    buffer_minutes = Column(SmallInteger, nullable=False, default=0)
    max_daily_patients = Column(SmallInteger, nullable=True)
    weekly_hours = Column(JSONB, nullable=False, default=dict)

    consultation_fee = Column(Numeric(12, 2), nullable=False, default=0)
    billing_catalog = Column(JSONB, nullable=False, default=list)

    specialty = Column(String, nullable=True)
    services_offered = Column(JSONB, nullable=False, default=list)
    intake_schema = Column(JSONB, nullable=False, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    purge_after = Column(DateTime(timezone=True), nullable=True)
