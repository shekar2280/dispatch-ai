import logging
import time
import uuid
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from fastapi import HTTPException, Response
from sqlalchemy.future import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.phone_utils import normalize_phone_e164
from app.core.telephony_security import public_api_base
from app.models.call import Call
from app.models.organization import Organization
from app.services.billing.voice_quota import settle_call_usage
from app.services.infra.websocket_manager import ws_manager

logger = logging.getLogger(__name__)


async def handle_twilio_inbound(
    From: str | None = None,
    To: str | None = None,
    CallSid: str | None = None,
    CallerName: str | None = None,
    session_factory=None,
) -> Response:
    raw_called = (To or "").strip()
    raw_caller = (From or "").strip()
    call_sid = CallSid or f"call_{int(time.time())}"
    caller_name = CallerName or "Incoming Caller"

    if not raw_called:
        return Response(
            content="""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Reject reason="unallocated-number"/>
</Response>""",
            media_type="application/xml",
        )

    called_norm = normalize_phone_e164(raw_called)
    called_e164 = called_norm.e164_phone if called_norm.is_valid else raw_called

    caller_norm = normalize_phone_e164(raw_caller)
    caller_phone = caller_norm.e164_phone if caller_norm.is_valid else (raw_caller or "Unknown")

    if CallSid:
        canonical_call_id = uuid.uuid5(uuid.NAMESPACE_OID, call_sid)
    else:
        canonical_call_id = uuid.uuid4()
    room_name = f"call_{canonical_call_id.hex}_{call_sid}"

    maker = session_factory if session_factory is not None else AsyncSessionLocal
    async with maker() as db:
        query = select(Organization).where(
            Organization.inbound_voice_number == called_e164,
            Organization.deleted_at.is_(None),
        )
        res = await db.execute(query)
        orgs = res.scalars().all()

        if not orgs:
            logger.warning(
                f"Rejecting inbound call: number {raw_called} ({called_e164}) not mapped to any organization"
            )
            reject_twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>This number is not registered with any medical facility on this platform. Please verify the number and try again. Goodbye.</Say>
    <Hangup/>
</Response>"""
            return Response(content=reject_twiml, media_type="application/xml")

        if len(orgs) > 1:
            logger.error(f"Ambiguous hotline configuration: number {called_e164} matches multiple organizations")
            return Response(
                content="""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>System error: multiple clinics configured for this number. Goodbye.</Say>
    <Hangup/>
</Response>""",
                status_code=500,
            )

        org = orgs[0]
        org_id = str(org.id)

        existing_session = await db.get(Call, canonical_call_id)

        if isinstance(existing_session, Call):
            if existing_session.ended_at is not None or not existing_session.reserved_seconds:
                return Response(
                    content="""<?xml version="1.0" encoding="UTF-8"?>
<Response><Hangup/></Response>""",
                    media_type="application/xml",
                )
            canonical_call_id = existing_session.id
            call_budget = int(existing_session.reserved_seconds)
        else:
            try:
                from app.core.voice_admission import admit_voice_call

                call_budget = await admit_voice_call(
                    db,
                    org.id,
                    canonical_call_id,
                    caller_phone,
                )
                if CallSid:
                    admitted_call = await db.get(Call, canonical_call_id)
                    if admitted_call and not admitted_call.twilio_call_sid:
                        admitted_call.twilio_call_sid = CallSid
                        await db.commit()
            except HTTPException as exc:
                if exc.status_code == 402:
                    return Response(
                        content="""<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>This clinic's AI receptionist is not available right now. Please contact the clinic directly. Goodbye.</Say><Hangup/></Response>""",
                        media_type="application/xml",
                    )
                if exc.status_code == 429:
                    return Response(
                        content="""<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>All phone lines for this clinic are currently busy. Please try calling back in a few minutes. Goodbye.</Say><Hangup/></Response>""",
                        media_type="application/xml",
                    )
                return Response(
                    content="""<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>We are unable to connect your call at this time. Please try again later. Goodbye.</Say><Hangup/></Response>""",
                    media_type="application/xml",
                )

    livekit_sip_domain = getattr(settings, "LIVEKIT_SIP_DOMAIN", "sip.livekit.cloud")
    sip_target = f"sip:{room_name}@{livekit_sip_domain}"

    server_base = public_api_base()
    status_callback_url = f"{server_base}/api/v1/telephony/twilio/sip-status?parent_call_sid={call_sid}"
    dial_status_callback_url = f"{server_base}/api/v1/telephony/twilio/dial-status"

    sip_params = {
        "call_id": str(canonical_call_id),
        "caller_phone": caller_phone,
        "caller_name": caller_name,
        "org_id": org_id,
        "clinic_name": org.name,
    }
    encoded_sip_params = urlencode(sip_params)
    escaped_sip_target = escape(f"{sip_target}?{encoded_sip_params}")

    status_attrs = f' statusCallback="{status_callback_url}" statusCallbackEvent="initiated ringing answered completed" statusCallbackMethod="POST"'
    dial_time_limit = int(call_budget) + settings.VOICE_CALL_GRACE_SECONDS
    dial_attrs = f' action="{dial_status_callback_url}" method="POST" timeLimit="{dial_time_limit}"'

    twiml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Dial timeout="30" answerOnBridge="true"{dial_attrs}>
        <Sip{status_attrs}>
            {escaped_sip_target}
        </Sip>
    </Dial>
</Response>"""
    return Response(content=twiml_response, media_type="application/xml")


async def handle_twilio_dial_status(
    CallSid: str | None = None,
    DialCallSid: str | None = None,
    DialCallStatus: str | None = None,
    DialCallDuration: str | None = None,
    session_factory=None,
) -> Response:
    if CallSid:
        canonical_call_id = uuid.uuid5(uuid.NAMESPACE_OID, CallSid)
        duration = int(DialCallDuration) if DialCallDuration and DialCallDuration.isdigit() else 0
        maker = session_factory if session_factory is not None else AsyncSessionLocal

        async with maker() as db:
            query = select(Call).where(Call.id == canonical_call_id).with_for_update()
            res = await db.execute(query)
            call = res.scalars().first()

            if call and call.ended_at is None:
                org_id = str(call.org_id)
                settled_duration = max(call.duration_seconds or 0, duration)
                await settle_call_usage(db, call.id, settled_duration)
                await ws_manager.broadcast_to_org(
                    org_id,
                    {
                        "event": "CALL_ENDED",
                        "call_id": str(canonical_call_id),
                        "duration_seconds": settled_duration,
                    },
                )

    closing_twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Hangup/>
</Response>"""
    return Response(content=closing_twiml, media_type="application/xml")


async def handle_twilio_sip_status(
    parent_call_sid: str | None = None,
    CallSid: str | None = None,
    CallStatus: str | None = None,
    session_factory=None,
) -> dict:
    if parent_call_sid and CallSid:
        maker = session_factory if session_factory is not None else AsyncSessionLocal
        canonical_call_id = uuid.uuid5(uuid.NAMESPACE_OID, parent_call_sid)
        try:
            async with maker() as db:
                call = await db.scalar(
                    select(Call).where((Call.twilio_call_sid == parent_call_sid) | (Call.id == canonical_call_id))
                )
                if call and not call.twilio_child_sid:
                    call.twilio_child_sid = CallSid
                    await db.commit()
        except Exception:
            pass
    return {"status": "recorded", "child_status": CallStatus}


async def handle_twilio_status(
    CallSid: str | None = None,
    CallStatus: str | None = None,
    CallDuration: str | None = None,
    session_factory=None,
) -> dict:
    if not CallSid:
        return {"status": "ignored", "reason": "missing_call_sid"}

    canonical_call_id = uuid.uuid5(uuid.NAMESPACE_OID, CallSid)
    duration = int(CallDuration) if CallDuration and CallDuration.isdigit() else 0
    status_lower = (CallStatus or "").lower()
    maker = session_factory if session_factory is not None else AsyncSessionLocal

    async with maker() as db:
        query = select(Call).where(Call.id == canonical_call_id).with_for_update()
        res = await db.execute(query)
        call = res.scalars().first()

        if call and call.ended_at is None:
            org_id = str(call.org_id)
            settled_duration = max(call.duration_seconds or 0, duration)
            if status_lower in ["completed", "no-answer", "busy", "failed", "canceled"]:
                if status_lower != "completed" and not call.end_reason:
                    call.end_reason = f"twilio_{status_lower.replace('-', '_')}"
                await settle_call_usage(db, call.id, settled_duration)
                await ws_manager.broadcast_to_org(
                    org_id,
                    {
                        "event": "CALL_ENDED",
                        "call_id": str(canonical_call_id),
                        "duration_seconds": settled_duration,
                    },
                )
            elif duration > (call.duration_seconds or 0):
                call.duration_seconds = duration
                await db.commit()

    return {"status": "updated", "call_sid": CallSid}
