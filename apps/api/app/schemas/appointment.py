import re
from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AppointmentBase(BaseModel):
    patient_id: UUID
    doctor_id: UUID | None = None
    scheduled_at: datetime
    source: str = "staff"
    status: str = "booked"
    chief_complaint: str | None = None
    notes: str | None = None
    vitals: dict[str, Any] | None = None
    prescription: dict[str, Any] | list[dict[str, Any]] | None = None
    bill_items: list[dict[str, Any]] = Field(default_factory=list)
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class AppointmentCreate(AppointmentBase):
    org_id: UUID


class BillItem(BaseModel):
    name: str
    price: float = 0.0
    amount: float = 0.0
    qty: int = 1
    quantity: int | None = None
    unit_price: float | None = None
    category: str | None = None

    def model_post_init(self, __context: Any) -> None:
        if self.quantity is not None:
            self.qty = self.quantity
        if self.unit_price is not None:
            self.price = self.unit_price
        if self.amount == 0.0 and self.price > 0:
            self.amount = self.price * self.qty
        elif self.price == 0.0 and self.amount > 0:
            self.price = self.amount / self.qty
            self.unit_price = self.price


class ClinicCheckInRequest(BaseModel):
    appointment_id: UUID | None = None


class ClinicPaymentUpdate(BaseModel):
    amount: float | None = None
    amount_received: float | None = None
    fee: float = 0.0
    payment_method: str | None = None
    method: str | None = None
    payment_status: str = "paid"
    status: str = "paid"
    reference: str | None = None
    idempotency_key: str | None = None
    bill_items: list[Any] | None = None


class ClinicPatientNoteRequest(BaseModel):
    notes: str | None = None
    note: str | None = None


class AppointmentStatusUpdate(BaseModel):
    status: str
    notes: str | None = None
    vitals: dict[str, Any] | None = None
    prescription: dict[str, Any] | list[dict[str, Any]] | None = None
    bill_items: list[dict[str, Any]] | None = None


class AppointmentResponse(AppointmentBase):
    id: UUID
    org_id: UUID
    arrived_at: datetime | None = None
    billed_on: date | None = None
    billed_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    patient_name: str | None = None
    patient_phone: str | None = None
    doctor_name: str | None = None
    amount_paid: float = 0.0
    total_fee: float = 0.0
    fee: float = 0.0
    balance_due: float = 0.0
    appointment_date: str | None = None
    appointment_time: str | None = None

    model_config = ConfigDict(from_attributes=True)


def _normalize_phone(raw: str | None) -> str:
    if raw is None:
        raise ValueError("Phone number is required.")
    s = re.sub(r"[\s\-()]", "", str(raw))
    if not re.fullmatch(r"\+?\d+", s):
        raise ValueError("Phone number may only contain digits and an optional leading '+'.")
    if s.startswith("+"):
        digits = s[1:]
        if not (8 <= len(digits) <= 15):
            raise ValueError("Phone number has an invalid length.")
        return s
    if len(s) == 10:
        return f"+91{s}"
    if len(s) == 12 and s.startswith("91"):
        return f"+{s}"
    raise ValueError("Enter a 10-digit mobile number (we'll add +91) or an E.164 number.")


class ClinicWalkinBookingRequest(BaseModel):
    patient_name: str = Field(..., min_length=1, max_length=120)
    patient_phone: str = Field(..., min_length=5, max_length=32)
    patient_id: UUID | None = None
    doctor_id: UUID | None = None
    dob: date | None = None
    gender: str | None = None
    chief_complaint: str | None = Field(None, max_length=240)
    notes: str | None = None
    bill_items: list[dict[str, Any]] | None = None
    custom_fields: dict[str, Any] | None = None

    @field_validator("patient_phone")
    @classmethod
    def _v_phone(cls, v: str) -> str:
        return _normalize_phone(v)


class ClinicScheduledBookingRequest(BaseModel):
    patient_name: str = Field(..., min_length=1, max_length=120)
    patient_phone: str = Field(..., min_length=5, max_length=32)
    scheduled_at: datetime
    patient_id: UUID | None = None
    doctor_id: UUID | None = None
    dob: date | None = None
    gender: str | None = None
    chief_complaint: str | None = Field(None, max_length=240)
    notes: str | None = None
    bill_items: list[dict[str, Any]] | None = None
    custom_fields: dict[str, Any] | None = None

    @field_validator("patient_phone")
    @classmethod
    def _v_phone(cls, v: str) -> str:
        return _normalize_phone(v)


class ClinicArriveRequest(BaseModel):
    doctor_id: UUID | None = None
    patient_name: str | None = Field(None, min_length=1, max_length=120)
    patient_phone: str | None = Field(None, min_length=5, max_length=32)
    dob: date | None = None
    gender: str | None = None
    chief_complaint: str | None = Field(None, max_length=240)
    custom_fields: dict[str, Any] | None = None

    @field_validator("patient_phone")
    @classmethod
    def _v_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _normalize_phone(v)


class ClinicRescheduleRequest(BaseModel):
    scheduled_at: datetime
    doctor_id: UUID | None = None


class ClinicClinicalUpdate(BaseModel):
    notes: str | None = None
    doctor_notes: str | None = None
    vitals: dict[str, Any] | None = None
    prescription: dict[str, Any] | list[dict[str, Any]] | None = None
    bill_items: list[dict[str, Any]] | None = None
    fee: float | None = None
