import asyncio
import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID as PyUUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.future import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.call import Call
from app.models.organization import Organization
from app.services.infra.websocket_manager import ws_manager

try:
    from livekit.api import (
        AccessToken,
        ListRoomsRequest,
        LiveKitAPI,
        VideoGrants,
    )

    LIVEKIT_SDK_AVAILABLE = True
except Exception:
    LIVEKIT_SDK_AVAILABLE = False
    AccessToken = None
    VideoGrants = None

logger = logging.getLogger(__name__)


def get_livekit_url() -> str:
    return settings.LIVEKIT_URL or ""


class TokenRequest(BaseModel):
    call_id: str | None = None
    room_name: str | None = None
    participant_name: str | None = None
    caller_name: str | None = None
    phone_number: str | None = None
    caller_phone: str | None = None
    llm_provider: str | None = "gemini"
    stt_provider: str | None = "deepgram"
    tts_provider: str | None = "deepgram"
    override_closed: bool | None = True
    org_id: str | None = None
    call_mode: Literal["receptionist"] = "receptionist"


class TokenResponse(BaseModel):
    server_url: str
    room_name: str
    participant_name: str
    token: str
    status: str = "open"
    closure_notice: str | None = None
    call_id: str | None = None
    call_budget_seconds: int | None = None
    clinic_name: str | None = None
    called_phone: str | None = None
    call_mode: str = "receptionist"


async def generate_livekit_token(
    call_id: str | None = None,
    room_name: str | None = None,
    participant_name: str | None = None,
    caller_name: str | None = None,
    phone_number: str | None = None,
    llm_provider: str | None = "gemini",
    stt_provider: str | None = "deepgram",
    tts_provider: str | None = "deepgram",
    override_closed: bool | None = False,
    org_id: str | None = None,
    call_mode: str | None = "receptionist",
) -> TokenResponse:
    if not LIVEKIT_SDK_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="livekit-api package is not installed.",
        )
    if not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
        raise HTTPException(status_code=503, detail="Voice service credentials are not configured")

    org_closure_notice = None
    is_closed = False
    org = None
    reserved_room_name: str | None = None
    assigned_call_id: uuid.UUID | None = None
    call_budget = None

    if call_id:
        try:
            assigned_call_id = PyUUID(call_id)
        except Exception:
            assigned_call_id = uuid.uuid4()
    else:
        assigned_call_id = uuid.uuid4()

    async with AsyncSessionLocal() as db:
        if org_id:
            try:
                org_uuid = PyUUID(org_id)
                res = await db.execute(select(Organization).where(Organization.id == org_uuid))
                org = res.scalar_one_or_none()
            except Exception:
                org = None

        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        if org:
            resolved_org_id = str(org.id)
            reserved_room_name = room_name or f"call_{assigned_call_id.hex}"
            identity_for_quota = participant_name or f"caller_{uuid.uuid4().hex[:6]}"
            if not identity_for_quota.startswith("staff_"):
                from app.core.voice_admission import admit_voice_call

                call_budget = await admit_voice_call(
                    db,
                    org.id,
                    assigned_call_id,
                    phone_number or "Web Simulator",
                )

            from app.services.clinic.config import get_cached_clinic_context

            clinic_ctx = await get_cached_clinic_context(org.id, db)
            org_closure_notice = clinic_ctx.get("closure_notice") or ""
            if org_closure_notice:
                upper_notice = org_closure_notice.upper()
                if "CLOSED" in upper_notice or "SHUT" in upper_notice:
                    is_closed = True

    if is_closed and not override_closed:
        return TokenResponse(
            server_url=settings.LIVEKIT_URL or "",
            room_name=room_name or f"closed-{uuid.uuid4().hex[:8]}",
            participant_name=participant_name or "",
            token="",
            status="closed",
            closure_notice=org_closure_notice or "Clinic is currently closed.",
            call_id=str(assigned_call_id),
            call_mode=call_mode or "receptionist",
        )

    if org:
        resolved_org_id = str(org.id)
    elif org_id:
        resolved_org_id = str(org_id)
    else:
        raise HTTPException(status_code=400, detail="Organization ID is required.")

    target_room = reserved_room_name or room_name or f"room_{resolved_org_id[:8]}_{uuid.uuid4().hex[:8]}"
    identity = participant_name or f"caller_{uuid.uuid4().hex[:6]}"

    try:
        grant = VideoGrants(
            room_join=True,
            room=target_room,
            can_publish=True,
            can_subscribe=True,
            can_publish_data=True,
            can_publish_sources=None,
            can_update_own_metadata=None,
        )

        token_builder = AccessToken(
            api_key=settings.LIVEKIT_API_KEY,
            api_secret=settings.LIVEKIT_API_SECRET,
        )
        token_ttl = settings.VOICE_ADMISSION_TTL_SECONDS
        if call_budget is not None:
            token_ttl = min(call_budget, settings.VOICE_MAX_CALL_SECONDS)

        token_builder.with_identity(identity)
        token_builder.with_name(identity)
        token_builder.with_grants(grant)
        token_builder.with_ttl(timedelta(seconds=token_ttl))

        meta_dict = {
            "call_id": str(assigned_call_id),
            "phone_number": phone_number or "",
            "caller_phone": phone_number or "",
            "participant_name": participant_name or "",
            "caller_name": caller_name or participant_name or "",
            "llm_provider": "gemini",
            "stt_provider": "deepgram",
            "tts_provider": "deepgram",
            "org_id": resolved_org_id,
            "call_mode": call_mode or "receptionist",
            "created_at": time.time(),
            "max_duration_seconds": token_ttl,
        }
        token_builder.with_metadata(json.dumps(meta_dict))
        jwt_token = token_builder.to_jwt()

        is_staff = identity.startswith("staff_")
        if not is_staff:
            await ws_manager.broadcast_to_org(
                resolved_org_id,
                {
                    "event": "CALL_CONNECTING",
                    "call_id": str(assigned_call_id),
                    "room_name": target_room,
                    "caller_phone": phone_number or "",
                    "caller_name": caller_name or participant_name or "",
                    "chief_complaint": "Incoming Patient Voice Call",
                    "timestamp": time.time(),
                },
            )

        return TokenResponse(
            server_url=get_livekit_url(),
            room_name=target_room,
            participant_name=identity,
            token=jwt_token,
            status="open",
            call_id=str(assigned_call_id),
            call_budget_seconds=call_budget,
            clinic_name=org.name,
            called_phone=org.phone,
            call_mode=call_mode or "receptionist",
        )
    except Exception as e:
        if not identity.startswith("staff_"):
            async with AsyncSessionLocal() as db:
                failed_call = await db.get(Call, assigned_call_id)
                if failed_call:
                    failed_call.ended_at = datetime.now(UTC)
                    failed_call.duration_seconds = 0
                    await db.commit()
        logger.error("Token generation error: %s", type(e).__name__)
        raise HTTPException(status_code=500, detail="Unable to initialize voice session.") from e


async def check_telephony_health(simulate_down: bool = False):
    if simulate_down:
        return {
            "status": "down",
            "livekit": False,
            "database": False,
            "latency_ms": None,
            "server_url": get_livekit_url(),
            "message": "LiveKit Edge Media Server is restarting or unreachable (simulated).",
        }

    current_url = get_livekit_url()
    if not current_url:
        return {
            "status": "down",
            "livekit": False,
            "database": False,
            "latency_ms": None,
            "server_url": "",
            "message": "LiveKit media server URL not configured.",
        }

    db_ok = False
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(select(1))
            db_ok = True
    except Exception:
        db_ok = False

    from app.services.voice.providers.circuit_breaker import circuit_breaker
    from app.services.voice.providers.router import provider_router

    active_route = provider_router.select_route()
    llm_health = circuit_breaker.get_health(active_route.circuit_key)
    circuit_state = llm_health.state.value if hasattr(llm_health.state, "value") else str(llm_health.state)

    start_time = time.time()
    api_url = current_url.replace("wss://", "https://").replace("ws://", "http://").rstrip("/")

    try:
        api = LiveKitAPI(
            api_url,
            settings.LIVEKIT_API_KEY,
            settings.LIVEKIT_API_SECRET,
        )
        try:
            req = ListRoomsRequest()
            await asyncio.wait_for(api.room.list_rooms(req), timeout=2.0)
            latency = round((time.time() - start_time) * 1000, 1)
            is_healthy = db_ok and circuit_state != "open"
            return {
                "status": "healthy" if is_healthy else "degraded",
                "livekit": True,
                "database": db_ok,
                "latency_ms": latency,
                "server_url": current_url,
                "llm_provider": active_route.provider if active_route else settings.PRIMARY_LLM_PROVIDER,
                "circuit_state": circuit_state,
                "stt_configured": bool(getattr(settings, "DEEPGRAM_API_KEY", None)),
                "message": "LiveKit Edge Media Server Operational" if is_healthy else "Degraded dependencies detected",
            }
        finally:
            await api.aclose()
    except Exception as e:
        logger.warning("LiveKit health check failed: %s", type(e).__name__)
        return {
            "status": "down",
            "livekit": False,
            "database": db_ok,
            "latency_ms": None,
            "server_url": current_url,
            "llm_provider": active_route.provider if active_route else settings.PRIMARY_LLM_PROVIDER,
            "circuit_state": circuit_state,
            "stt_configured": bool(getattr(settings, "DEEPGRAM_API_KEY", None)),
            "message": "LiveKit Edge Media Server is restarting or unreachable.",
            "error": "LiveKit connection check failed.",
        }
