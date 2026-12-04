import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from app.core.database import AsyncSessionLocal
from app.core.security import get_verified_auth_identity
from app.models.user import User
from app.services.infra.redis_cache import presence_service
from app.services.infra.websocket_manager import ws_manager

router = APIRouter()


async def authenticate_websocket(websocket: WebSocket, org_id: str, token: str | None) -> User | None:
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return None

    try:
        identity = await get_verified_auth_identity(authorization=f"Bearer {token}")
        user_uuid = identity["id"]
        target_org_uuid = UUID(org_id)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return None

    try:
        async with AsyncSessionLocal() as session:
            user_record = await session.get(User, user_uuid)
            if not user_record or not user_record.is_active or user_record.org_id != target_org_uuid:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return None
        return user_record
    except Exception:
        try:
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        except Exception:
            pass
        return None


@router.websocket("/ws/clinic/{org_id}")
@router.websocket("/ws/dispatch/{org_id}")
async def clinic_websocket(
    websocket: WebSocket,
    org_id: str,
):
    await websocket.accept()
    try:
        auth_message = await asyncio.wait_for(websocket.receive_text(), timeout=5)
        if len(auth_message) > 16384:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        auth_payload = json.loads(auth_message)
        token = (
            auth_payload.get("token") if isinstance(auth_payload, dict) and auth_payload.get("type") == "auth" else None
        )
        if not isinstance(token, str):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    except WebSocketDisconnect:
        return
    except (TimeoutError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user = await authenticate_websocket(websocket, org_id, token)
    if not user:
        return

    await ws_manager.connect(websocket, org_id)
    try:
        while True:
            data_raw = await websocket.receive_text()
            if not data_raw:
                continue
            try:
                data = json.loads(data_raw)
                if isinstance(data, dict) and data.get("type") in ("ping", "heartbeat"):
                    presence_service.record_heartbeat(org_id, str(user.id))
                    await websocket.send_json({"type": "pong", "status": "active"})
            except Exception:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, org_id)
    except Exception:
        ws_manager.disconnect(websocket, org_id)
