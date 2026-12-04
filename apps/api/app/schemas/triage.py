from typing import Literal

from pydantic import BaseModel, Field


class TriageRequest(BaseModel):
    speech_text: str = Field(min_length=1, max_length=2000)
    phone_number: str | None = None


class TriageResponse(TriageRequest):
    intent: Literal["EMERGENCY", "ADMINISTRATIVE"]
    urgency_score: int
    reason: str
