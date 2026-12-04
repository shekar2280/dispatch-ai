import json
import time
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.future import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.call import Call
from app.models.patient import Patient
from app.services.infra.redis_cache import presence_service, redis_service
from app.services.infra.websocket_manager import ws_manager
from app.services.telephony.call_query import load_call_page

try:
    from livekit.api import AccessToken, VideoGrants

    LIVEKIT_SDK_AVAILABLE = True
except Exception:
    LIVEKIT_SDK_AVAILABLE = False
    AccessToken = None
    VideoGrants = None


class CallAcceptRequest(BaseModel):
    staff_id: str
    staff_name: str
    role: str = "dispatcher"
    org_id: str


class CallHangupRequest(BaseModel):
    staff_id: str
    org_id: str


class SimulatorEndRequest(BaseModel):
    org_id: str
    caller_phone: str | None = None
    caller_name: str | None = None
    call_outcome: str = "caller_abandoned"


async def accept_telephony_call(room_name: str, req: CallAcceptRequest):
    if not LIVEKIT_SDK_AVAILABLE:
        raise HTTPException(status_code=500, detail="LiveKit SDK unavailable")

    locked = await redis_service.acquire_call_lock(room_name, req.staff_id, ttl_seconds=300)
    if not locked:
        owner = await redis_service.get_call_owner(room_name)
        if owner and owner != req.staff_id:
            raise HTTPException(
                status_code=409,
                detail=f"Call already claimed by another operator ({owner}).",
            )

    presence_service.set_staff_busy(
        org_id=req.org_id,
        staff_id=req.staff_id,
        room_name=room_name,
    )

    await ws_manager.broadcast_to_org(
        req.org_id,
        {
            "event": "CALL_ANSWERED",
            "room_name": room_name,
            "staff_id": req.staff_id,
            "staff_name": req.staff_name,
            "role": req.role,
            "timestamp": time.time(),
        },
    )

    grant = VideoGrants(
        room_join=True,
        room=room_name,
        can_publish=True,
        can_subscribe=True,
        can_publish_data=True,
    )

    token = AccessToken(
        api_key=settings.LIVEKIT_API_KEY,
        api_secret=settings.LIVEKIT_API_SECRET,
    )
    token.with_identity(f"staff_{req.staff_id}")
    token.with_name(req.staff_name)
    token.with_metadata(json.dumps({"role": req.role, "staff_id": req.staff_id, "name": req.staff_name}))
    token.with_grants(grant)

    return {
        "status": "success",
        "room_name": room_name,
        "token": token.to_jwt(),
    }


async def hangup_telephony_call(room_name: str, req: CallHangupRequest):
    presence_service.clear_staff_busy(org_id=req.org_id, staff_id=req.staff_id)
    await ws_manager.broadcast_to_org(
        req.org_id,
        {
            "event": "CALL_ENDED",
            "room_name": room_name,
            "staff_id": req.staff_id,
            "timestamp": time.time(),
        },
    )
    return {"status": "success"}


async def end_simulator_call(call_id: Any, req: SimulatorEndRequest | None = None):
    if req is None and isinstance(call_id, SimulatorEndRequest):
        req = call_id
        call_id = getattr(req, "call_id", None)
    try:
        cid = call_id if isinstance(call_id, UUID) else UUID(str(call_id))
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Invalid call_id") from None
    if not req or not req.org_id:
        raise HTTPException(status_code=400, detail="Organization ID is required")
    try:
        org_id = UUID(str(req.org_id))
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Invalid org_id") from None
    call_outcome = getattr(req, "call_outcome", None)
    async with AsyncSessionLocal() as db:
        call = await db.scalar(select(Call).where(Call.id == cid, Call.org_id == org_id))
        if not call:
            raise HTTPException(status_code=404, detail="Call not found")
        already_settled = call.ended_at is not None
    if not already_settled:
        from app.services.voice.lifecycle import _cleanup_livekit, terminate_call

        await terminate_call(cid, org_id, call_outcome or "simulator_ended")
        await _cleanup_livekit(f"call_{cid.hex}")
    return {
        "status": "recorded",
        "call_id": str(cid),
        "already_settled": already_settled,
    }


async def get_daily_call_logs(org_id: str | UUID, session_factory=None, **kwargs):
    if session_factory is None:
        session_factory = AsyncSessionLocal
    async with session_factory() as db:
        calls, _, metrics, counts = await load_call_page(db, org_id)
        patient_ids = [c.patient_id for c in calls if getattr(c, "patient_id", None)]
        patient_map = {}
        if patient_ids:
            res = await db.execute(select(Patient).where(Patient.id.in_(patient_ids)))
            for p in res.scalars().all():
                patient_map[p.id] = (
                    getattr(p, "full_name", None) or f"{getattr(p, 'first_name', '')} {getattr(p, 'last_name', '')}"
                ).strip()

        logs = []
        for c in calls:
            patient_name = patient_map.get(getattr(c, "patient_id", None))
            caller_name = getattr(c, "caller_name", None) or getattr(c, "caller_phone", None)
            logs.append(
                {
                    "id": str(c.id),
                    "caller_phone": getattr(c, "caller_phone", None),
                    "caller_name": caller_name,
                    "patient_id": str(c.patient_id) if getattr(c, "patient_id", None) else None,
                    "patient_name": patient_name,
                    "start_time": c.started_at.isoformat() if getattr(c, "started_at", None) else "",
                    "duration_seconds": getattr(c, "duration_seconds", 0) or 0,
                    "summary": getattr(c, "summary", None),
                    "appointment_id": str(c.appointment_id) if getattr(c, "appointment_id", None) else None,
                }
            )
        return {
            "metrics": metrics,
            "counts": counts,
            "logs": logs,
        }
