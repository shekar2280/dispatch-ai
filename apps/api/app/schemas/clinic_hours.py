from datetime import date, time
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ClinicHourItem(BaseModel):
    weekday: int = Field(..., ge=0, le=6)
    opens_at: time
    closes_at: time

    @model_validator(mode="after")
    def validate_times(self):
        if self.closes_at <= self.opens_at:
            raise ValueError("closes_at must be strictly after opens_at")
        return self


class ClinicHoursUpdateRequest(BaseModel):
    hours: list[ClinicHourItem]


class ClinicExceptionCreate(BaseModel):
    starts_on: date
    ends_on: date
    is_closed: bool
    opens_at: time | None = None
    closes_at: time | None = None
    note: str | None = None

    @model_validator(mode="after")
    def validate_exception(self):
        if self.ends_on < self.starts_on:
            raise ValueError("ends_on must be greater than or equal to starts_on")
        if self.is_closed:
            self.opens_at = None
            self.closes_at = None
        else:
            if not self.opens_at or not self.closes_at:
                raise ValueError("opens_at and closes_at are required when is_closed is False")
            if self.closes_at <= self.opens_at:
                raise ValueError("closes_at must be strictly after opens_at")
        return self


class ClinicExceptionUpdate(BaseModel):
    starts_on: date | None = None
    ends_on: date | None = None
    is_closed: bool | None = None
    opens_at: time | None = None
    closes_at: time | None = None
    note: str | None = None


class ClinicExceptionResponse(BaseModel):
    id: UUID
    org_id: UUID
    starts_on: date
    ends_on: date
    is_closed: bool
    opens_at: time | None = None
    closes_at: time | None = None
    note: str | None = None
