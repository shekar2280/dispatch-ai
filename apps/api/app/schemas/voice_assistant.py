from datetime import date
from typing import Literal

from pydantic import BaseModel


class ExtractedCallIntent(BaseModel):
    intent: str
    action: str
    target_date: date | None = None
    target_time: str | None = None
    time_context: Literal["morning", "afternoon", "evening", "earliest", "last_slot", "exact"] | None = None
    specialty_or_complaint: str | None = None
    specialty_matched: str | None = None
    specialty_confidence: float = 1.0
    extracted_name: str | None = None
    booking_for: str | None = None
    requested_doctor_name: str | None = None
    dob: date | None = None
    is_followup: bool = False
    is_correction: bool = False
    is_silent: bool = False
    clinic_category: str | None = None
    reason: str | None = None
