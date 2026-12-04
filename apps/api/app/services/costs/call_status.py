from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.usage_cost import UsageCost


def is_simulator_call(call: Call) -> bool:
    if call.twilio_call_sid:
        return False
    return (call.caller_phone or "").strip().lower() == "simulator" or call.cost_status == "not_applicable"


def expected_components_for_call(call: Call) -> set[str]:
    expected = {"llm", "agent"}
    if not is_simulator_call(call):
        expected.update({"telephony", "sip"})
    telemetry = call.telemetry if isinstance(call.telemetry, dict) else {}
    has_speech = bool(
        (telemetry.get("stt_audio_seconds") or 0) > 0
        or (telemetry.get("tts_characters") or 0) > 0
        or (telemetry.get("deepgram_requests") or [])
    )
    if has_speech:
        expected.update({"stt", "tts"})
    return expected


async def recompute_call_cost_status(db: AsyncSession, call: Call) -> str:
    rows = (await db.scalars(select(UsageCost).where(UsageCost.call_id == call.id))).all()
    expected = expected_components_for_call(call)
    final_components = {r.component for r in rows if r.status == "final"}
    pending_components = {r.component for r in rows if r.status == "pending"}
    unavailable_components = {r.component for r in rows if r.status == "unavailable"}

    covered = final_components | unavailable_components
    if expected.issubset(covered) and not (expected & pending_components):
        status = "final"
    elif final_components & expected:
        status = "partial"
    else:
        status = "pending"
    call.cost_status = status
    return status
