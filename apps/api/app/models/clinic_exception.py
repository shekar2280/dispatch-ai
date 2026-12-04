import uuid

from sqlalchemy import Boolean, Column, Date, ForeignKey, String, Time
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class ClinicException(Base):
    __tablename__ = "clinic_exceptions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    starts_on = Column(Date, nullable=False)
    ends_on = Column(Date, nullable=False)
    is_closed = Column(Boolean, nullable=False)
    opens_at = Column(Time, nullable=True)
    closes_at = Column(Time, nullable=True)
    note = Column(String, nullable=True)
