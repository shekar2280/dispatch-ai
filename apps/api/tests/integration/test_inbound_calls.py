from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.database import AsyncSessionLocal
from app.services.telephony.twilio import handle_twilio_inbound


async def _call(number: str) -> str:
    response = await handle_twilio_inbound(
        From="+919812345678", To=number, CallSid=f"CA{uuid4().hex}", session_factory=AsyncSessionLocal
    )
    return response.body.decode()


async def test_active_clinic_number_is_connected_to_the_voice_agent(make_clinic):
    number = f"+9180{uuid4().int % 10**8:08d}"
    await make_clinic(inbound_voice_number=number)
    twiml = await _call(number)
    assert "not registered" not in twiml
    assert "<Dial" in twiml or "<Sip" in twiml or "<Say" in twiml


async def test_unknown_number_is_politely_rejected():
    twiml = await _call("+918000000000")
    assert "not registered" in twiml


async def test_deleted_clinic_stops_answering_calls(make_clinic, db):
    number = f"+9180{uuid4().int % 10**8:08d}"
    clinic = await make_clinic(inbound_voice_number=number)
    clinic.org.deleted_at = datetime.now(UTC)
    clinic.org.purge_after = datetime.now(UTC) + timedelta(days=30)
    db.add(clinic.org)
    await db.commit()

    assert "not registered" in await _call(number)
