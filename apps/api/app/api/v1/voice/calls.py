import json
import uuid
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.database import get_db
from app.core.security import (
    get_current_tenant_org,
    get_current_user,
    require_clinic_administrator,
)
from app.core.superadmin import require_superadmin
from app.models.call import Call
from app.models.user import User
from app.services.billing.voice_quota import allowance_snapshot
from app.services.telephony import (
    CallHangupRequest,
    SimulatorEndRequest,
    TokenRequest,
    TokenResponse,
    check_telephony_health,
    generate_livekit_token,
    hangup_telephony_call,
    load_call_page,
)
from app.services.telephony import (
    end_simulator_call as service_end_simulator_call,
)

router = APIRouter()


class SimulatorStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    caller_name: str = Field(default="Test Caller", min_length=1, max_length=120)
    caller_phone: str = Field(min_length=7, max_length=32)
    call_mode: Literal["receptionist"] = "receptionist"


@router.get("/{session_id}/recording")
async def get_call_recording(
    session_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != "doctor" and not current_user.is_platform_admin:
        raise HTTPException(status_code=403, detail="Only clinicians can access call recordings.")
    from app.services.infra.storage import sign_call_recording

    call = await db.scalar(select(Call).where(Call.id == session_id, Call.org_id == org_id))
    if not call or not call.recording_path:
        raise HTTPException(404, "Recording not available")
    try:
        url = await sign_call_recording(call.recording_path, org_id, session_id)
    except (ValueError, RuntimeError):
        raise HTTPException(503, "Recording playback unavailable") from None
    return {"url": url, "expires_in_seconds": 300}


@router.get("/allowance")
async def get_voice_allowance(
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    return await allowance_snapshot(db, org_id)


@router.post("/simulator/start", response_model=TokenResponse)
async def start_simulator_session(
    req: SimulatorStartRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
):
    new_call_id = uuid.uuid4()
    server_call_id = str(new_call_id)
    server_room_name = f"call_{new_call_id.hex}"
    server_participant = f"caller_{uuid.uuid4().hex}"

    return await generate_livekit_token(
        call_id=server_call_id,
        room_name=server_room_name,
        participant_name=server_participant,
        caller_name=req.caller_name or "Web Simulator Caller",
        phone_number=req.caller_phone,
        override_closed=True,
        org_id=str(org_id),
        call_mode=req.call_mode,
    )


@router.post("/token", response_model=TokenResponse)
async def generate_token(
    req: TokenRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
):
    if req.org_id:
        try:
            requested_org = UUID(str(req.org_id))
            if requested_org != org_id:
                raise HTTPException(status_code=403, detail="Cross-tenant token generation forbidden")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid org_id format") from None

    return await start_simulator_session(
        req=SimulatorStartRequest(
            caller_name=req.caller_name or "Test Caller",
            caller_phone=req.caller_phone or req.phone_number or "Web Simulator",
            call_mode=req.call_mode,
        ),
        org_id=org_id,
        current_user=current_user,
    )


@router.get("/")
@router.get("/calls")
@router.get("/daily-call-logs")
async def get_daily_calls(
    limit: int = Query(50, ge=1, le=150),
    offset: int = Query(0, ge=0),
    search: str = Query("", max_length=120),
    target_date: date | None = None,
    category: str = "all",
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    calls, dropped, metrics, breakdown = await load_call_page(
        db=db,
        org_id=org_id,
        limit=limit,
        offset=offset,
        search=search,
        target_date=target_date,
        category=category,
    )

    from app.models.patient import Patient

    patient_ids = {c.patient_id for c in calls if c.patient_id}
    names_by_id: dict = {}
    if patient_ids:
        prows = await db.execute(
            select(Patient.id, Patient.full_name).where(Patient.org_id == org_id, Patient.id.in_(patient_ids))
        )
        names_by_id = dict(prows.all())

    can_see_clinical = current_user.role == "doctor" or bool(current_user.is_platform_admin)
    serialized_calls = [
        {
            "id": str(c.id),
            "org_id": str(c.org_id),
            "caller_phone": c.caller_phone,
            "patient_id": str(c.patient_id) if c.patient_id else None,
            "patient_name": names_by_id.get(c.patient_id) if c.patient_id else None,
            "appointment_id": str(c.appointment_id) if c.appointment_id else None,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "ended_at": c.ended_at.isoformat() if c.ended_at else None,
            "duration_seconds": c.duration_seconds,
            "transcript": c.transcript if can_see_clinical else None,
            "summary": c.summary if can_see_clinical else None,
            "recording_path": "available" if (c.recording_path and not getattr(c, "audio_purged_at", None)) else None,
            "audio_purged_at": c.audio_purged_at.isoformat() if getattr(c, "audio_purged_at", None) else None,
            "outcome": getattr(c, "outcome", None),
            "transferred_to_user_id": str(c.transferred_to_user_id)
            if getattr(c, "transferred_to_user_id", None)
            else None,
            "transferred_at": c.transferred_at.isoformat() if getattr(c, "transferred_at", None) else None,
        }
        for c in calls
    ]
    total_count = metrics.get("total_calls_historical", len(serialized_calls))
    filtered_total = metrics.get("filtered_total", total_count)
    counts = {
        "all": breakdown.get("all", total_count),
        "missed": breakdown.get("missed", 0),
        "ai": breakdown.get("ai", 0),
        "emergency": breakdown.get("emergency", 0),
    }
    return {
        "calls": serialized_calls,
        "logs": serialized_calls,
        "counts": counts,
        "total": filtered_total,
        "has_more": (offset + len(serialized_calls)) < filtered_total,
        "metrics": metrics,
        "breakdown": breakdown,
    }


@router.post("/{call_id}/simulator-end")
async def end_simulator_call(
    call_id: UUID,
    req: SimulatorEndRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
):
    if str(req.org_id) != str(org_id):
        raise HTTPException(status_code=403, detail="Cross-tenant simulator update forbidden")
    return await service_end_simulator_call(call_id, req)


RECEPTION_ROLES = frozenset({"doctor", "receptionist"})


def _require_reception_user(current_user: User) -> None:
    if current_user.role not in RECEPTION_ROLES:
        raise HTTPException(status_code=403, detail="Only clinic staff can take over calls.")


@router.get("/transfers/pending")
async def list_pending_transfers(
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
):
    _require_reception_user(current_user)
    from app.services.voice.transfer import list_transfer_requests

    return {"transfers": await list_transfer_requests(str(org_id))}


@router.post("/{call_id}/join")
async def join_transferred_call(
    call_id: UUID,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_reception_user(current_user)
    from datetime import UTC, datetime

    from livekit.api import AccessToken, VideoGrants

    from app.core.config import settings
    from app.services.infra.redis_cache import redis_service
    from app.services.telephony.tokens import get_livekit_url
    from app.services.voice.transfer import get_transfer_request

    request = await get_transfer_request(str(org_id), str(call_id))
    room_name = (request or {}).get("room_name")
    if not request or not room_name:
        raise HTTPException(status_code=404, detail="This call is no longer waiting for reception.")
    call = await db.get(Call, call_id)
    if call is None or call.org_id != org_id or call.ended_at is not None:
        raise HTTPException(status_code=404, detail="This call has already ended.")
    staff_id = str(current_user.id)
    if not await redis_service.acquire_call_lock(room_name, staff_id, ttl_seconds=600):
        owner = await redis_service.get_call_owner(room_name)
        if owner != staff_id:
            raise HTTPException(status_code=409, detail="Another team member is already taking this call.")
    call.transferred_to_user_id = current_user.id
    call.transferred_at = datetime.now(UTC)
    await db.commit()
    staff_name = current_user.full_name or "Reception"
    token = AccessToken(api_key=settings.LIVEKIT_API_KEY, api_secret=settings.LIVEKIT_API_SECRET)
    token.with_identity(f"staff_{staff_id}")
    token.with_name(staff_name)
    token.with_metadata(json.dumps({"role": "staff", "staff_id": staff_id, "name": staff_name}))
    token.with_grants(
        VideoGrants(room_join=True, room=room_name, can_publish=True, can_subscribe=True, can_publish_data=True)
    )
    return {"token": token.to_jwt(), "server_url": get_livekit_url(), "room_name": room_name, "transfer": request}


@router.post("/{call_id}/hangup")
async def hangup_call(
    call_id: str,
    req: CallHangupRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_reception_user(current_user)
    try:
        call_uuid = UUID(call_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Call not found.") from exc
    call = await db.get(Call, call_uuid)
    if call is None or call.org_id != org_id:
        raise HTTPException(status_code=404, detail="Call not found.")
    secured_req = CallHangupRequest(
        staff_id=str(current_user.id),
        org_id=str(org_id),
    )
    return await hangup_telephony_call(call_id, secured_req)


@router.get("/health")
async def get_health_status(
    simulate_down: bool | None = Query(False),
    org_id: UUID = Depends(get_current_tenant_org),
):
    return await check_telephony_health(simulate_down=simulate_down or False)


@router.get("/metrics")
async def get_voice_metrics(
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    from app.services.voice.observability.metrics import collect_voice_system_metrics

    return await collect_voice_system_metrics(db)
