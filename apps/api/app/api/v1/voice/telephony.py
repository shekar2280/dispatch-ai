from fastapi import APIRouter, Depends, Form, Query, Request

from app.core.database import AsyncSessionLocal
from app.core.telephony_security import validate_twilio_request
from app.services.telephony.twilio import (
    handle_twilio_dial_status,
    handle_twilio_inbound,
    handle_twilio_sip_status,
    handle_twilio_status,
)

router = APIRouter()


@router.post("/twilio/inbound")
async def handle_inbound_voice(
    request: Request,
    From: str | None = Form(None),
    To: str | None = Form(None),
    CallSid: str | None = Form(None),
    CallerName: str | None = Form(None),
    _valid: bool = Depends(validate_twilio_request),
):
    return await handle_twilio_inbound(
        From=From,
        To=To,
        CallSid=CallSid,
        CallerName=CallerName,
        session_factory=AsyncSessionLocal,
    )


@router.post("/twilio/dial-status")
async def handle_dial_status(
    CallSid: str | None = Form(None),
    DialCallSid: str | None = Form(None),
    DialCallStatus: str | None = Form(None),
    DialCallDuration: str | None = Form(None),
    _valid: bool = Depends(validate_twilio_request),
):
    return await handle_twilio_dial_status(
        CallSid=CallSid,
        DialCallSid=DialCallSid,
        DialCallStatus=DialCallStatus,
        DialCallDuration=DialCallDuration,
        session_factory=AsyncSessionLocal,
    )


@router.post("/twilio/sip-status")
async def handle_sip_status(
    parent_call_sid: str | None = Query(None),
    CallSid: str | None = Form(None),
    CallStatus: str | None = Form(None),
    _valid: bool = Depends(validate_twilio_request),
):
    return await handle_twilio_sip_status(
        parent_call_sid=parent_call_sid,
        CallSid=CallSid,
        CallStatus=CallStatus,
        session_factory=AsyncSessionLocal,
    )


@router.post("/twilio/status")
async def handle_call_status(
    CallSid: str | None = Form(None),
    CallStatus: str | None = Form(None),
    CallDuration: str | None = Form(None),
    _valid: bool = Depends(validate_twilio_request),
):
    return await handle_twilio_status(
        CallSid=CallSid,
        CallStatus=CallStatus,
        CallDuration=CallDuration,
        session_factory=AsyncSessionLocal,
    )
