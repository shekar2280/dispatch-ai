from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PhoneNormalizationResult(BaseModel):
    raw_phone: str
    e164_phone: str
    country_code: str
    country_calling_code: int
    is_valid: bool
    error_message: str | None = None


class HotCacheEvaluationResult(BaseModel):
    phone_number: str
    org_id: UUID
    should_cache: bool
    cache_ttl_seconds: int = 0
    promotion_reason: str = ""


class PatientBase(BaseModel):
    phone: str = Field(min_length=5, max_length=32)
    full_name: str = Field(min_length=1, max_length=200)
    dob: date | None = None
    gender: str | None = None
    address: str | None = None
    notes: str | None = None


class PatientCreate(BaseModel):
    phone: str = Field(min_length=5, max_length=32)
    full_name: str = Field(min_length=1, max_length=200)
    dob: date | None = None
    gender: str | None = None
    notes: str | None = None
    org_id: UUID | None = None


class PatientUpdate(BaseModel):
    phone: str | None = None
    full_name: str | None = None
    dob: date | None = None
    gender: str | None = None
    notes: str | None = None


class PatientResponse(PatientBase):
    id: UUID
    org_id: UUID
    created_at: datetime
    age: int | None = None
    last_visit_date: str | None = None

    model_config = ConfigDict(from_attributes=True)


class PatientProfileResponse(PatientResponse):
    pass


class PatientListResponse(BaseModel):
    items: list[PatientResponse]
    total: int
    page: int
    page_size: int
