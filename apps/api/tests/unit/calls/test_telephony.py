import asyncio
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request
from twilio.request_validator import RequestValidator

from app.api.v1.org.organization import OrgConfigUpdate
from app.core.config import settings
from app.core.telephony_security import validate_twilio_request
from app.main import app
from app.models.call import Call
from app.models.organization import Organization
from app.services.clinic.organization import update_organization_settings
from app.services.telephony.twilio import (
    handle_twilio_dial_status,
    handle_twilio_inbound,
    handle_twilio_sip_status,
    handle_twilio_status,
)


@pytest.fixture
def mock_twilio_auth():
    app.dependency_overrides[validate_twilio_request] = lambda: True
    yield
    app.dependency_overrides.pop(validate_twilio_request, None)


def test_twilio_signature_missing_returns_403():
    async def _runner():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/telephony/twilio/inbound", data={"From": "+1234567890", "To": "+916302296868"}
            )
            assert resp.status_code == 403
            assert "Missing X-Twilio-Signature" in resp.json()["detail"]

    asyncio.run(_runner())


def test_inbound_routing_unregistered_number():
    async def _runner():
        mock_db = AsyncMock()
        mock_db.execute.return_value = MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        )
        maker = MagicMock()
        maker.return_value.__aenter__.return_value = mock_db
        maker.return_value.__aexit__.return_value = None

        resp = await handle_twilio_inbound(
            From="+19999999999",
            To="+10000000000",
            CallSid="CA_unregistered_123",
            session_factory=maker,
        )

        assert resp.status_code == 200
        assert resp.media_type == "application/xml"
        assert "This number is not registered" in resp.body.decode("utf-8")
        assert "<Hangup/>" in resp.body.decode("utf-8")

    asyncio.run(_runner())


def test_inbound_routing_registered_generates_dual_callback_twiml():
    async def _runner():
        org_id = uuid.uuid4()
        mock_org = Organization(
            id=org_id,
            name="City Clinic",
            inbound_voice_number="+916302296868",
            phone="+916302296868",
            timezone="Asia/Kolkata",
            currency_code="INR",
            country_code="IN",
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_db.commit = AsyncMock()
        mock_db.get = AsyncMock(return_value=None)
        mock_db.execute.return_value = MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[mock_org])))
        )

        maker = MagicMock()
        maker.return_value.__aenter__.return_value = mock_db
        maker.return_value.__aexit__.return_value = None

        call_sid = "CA_inbound_success_999"

        async def _admit_side_effect(db, org, call_id, caller_phone):
            from datetime import datetime

            from app.models.call import Call as CallModel

            db.add(
                CallModel(
                    id=call_id,
                    org_id=org,
                    caller_phone=caller_phone,
                    started_at=datetime.now(UTC),
                    transcript=[],
                )
            )
            return 120

        with (
            patch("app.core.voice_admission.admit_voice_call", AsyncMock(side_effect=_admit_side_effect)),
            patch("app.services.telephony.twilio.ws_manager.broadcast_to_org", AsyncMock()),
        ):
            resp = await handle_twilio_inbound(
                From="+19876543210",
                To="+916302296868",
                CallSid=call_sid,
                CallerName="Jane Doe",
                session_factory=maker,
            )

            assert resp.status_code == 200
            twiml = resp.body.decode("utf-8")
            assert 'action="/api/v1/telephony/twilio/dial-status"' in twiml
            assert f'statusCallback="/api/v1/telephony/twilio/sip-status?parent_call_sid={call_sid}"' in twiml
            assert "statusCallbackEvent=" in twiml
            assert "<Sip" in twiml

            added_call = None
            for call_args in mock_db.add.call_args_list:
                obj = call_args[0][0]
                if isinstance(obj, Call):
                    added_call = obj
                    break

            assert added_call is not None
            assert added_call.started_at is not None
            assert added_call.ended_at is None
            expected_id = uuid.uuid5(uuid.NAMESPACE_OID, call_sid)
            assert added_call.id == expected_id

    asyncio.run(_runner())


def test_child_sip_progress_sets_status():
    async def _runner():
        parent_call_sid = "CA_sip_progress_123"
        result = await handle_twilio_sip_status(
            parent_call_sid=parent_call_sid,
            CallSid="CA_child_sip_456",
            CallStatus="answered",
        )
        assert result["status"] == "recorded"
        assert result["child_status"] == "answered"

    asyncio.run(_runner())


def test_dial_status_completed_and_late_webhook():
    async def _runner():
        parent_call_sid = "CA_dial_terminal_789"
        canonical_id = uuid.uuid5(uuid.NAMESPACE_OID, parent_call_sid)

        mock_call = Call(
            id=canonical_id,
            org_id=uuid.uuid4(),
            caller_phone="+1234567890",
            duration_seconds=0,
            ended_at=None,
        )

        mock_db = AsyncMock()
        mock_db.execute.return_value = MagicMock(
            scalars=MagicMock(return_value=MagicMock(first=MagicMock(return_value=mock_call)))
        )
        mock_db.commit = AsyncMock()

        maker = MagicMock()
        maker.return_value.__aenter__.return_value = mock_db
        maker.return_value.__aexit__.return_value = None

        settle = AsyncMock(return_value=42)
        with (
            patch("app.services.telephony.twilio.settle_call_usage", settle),
            patch("app.services.telephony.twilio.ws_manager.broadcast_to_org", AsyncMock()),
        ):
            resp = await handle_twilio_dial_status(
                CallSid=parent_call_sid,
                DialCallSid="CA_child_leg_789",
                DialCallStatus="completed",
                DialCallDuration="42",
                session_factory=maker,
            )

            assert resp.status_code == 200
            assert "<Hangup/>" in resp.body.decode("utf-8")
            settle.assert_awaited_once_with(mock_db, canonical_id, 42)
            assert mock_call.ended_at is None

            mock_call.ended_at = datetime.now(UTC)
            await handle_twilio_dial_status(
                CallSid=parent_call_sid,
                DialCallSid="CA_child_leg_789",
                DialCallStatus="busy",
                DialCallDuration="0",
                session_factory=maker,
            )
            settle.assert_awaited_once()

    asyncio.run(_runner())


def test_parent_status_reconciliation():
    async def _runner():
        parent_call_sid = "CA_parent_status_111"
        canonical_id = uuid.uuid5(uuid.NAMESPACE_OID, parent_call_sid)

        mock_call = Call(
            id=canonical_id,
            org_id=uuid.uuid4(),
            caller_phone="+1234567890",
            duration_seconds=10,
            ended_at=None,
        )

        mock_db = AsyncMock()
        mock_db.execute.return_value = MagicMock(
            scalars=MagicMock(return_value=MagicMock(first=MagicMock(return_value=mock_call)))
        )
        mock_db.commit = AsyncMock()

        maker = MagicMock()
        maker.return_value.__aenter__.return_value = mock_db
        maker.return_value.__aexit__.return_value = None

        settle = AsyncMock(return_value=95)
        with (
            patch("app.services.telephony.twilio.settle_call_usage", settle),
            patch("app.services.telephony.twilio.ws_manager.broadcast_to_org", AsyncMock()),
        ):
            resp = await handle_twilio_status(
                CallSid=parent_call_sid,
                CallStatus="completed",
                CallDuration="95",
                session_factory=maker,
            )

            assert resp["status"] == "updated"
            settle.assert_awaited_once_with(mock_db, canonical_id, 95)

    asyncio.run(_runner())


def test_monotonic_callback_order_invariance():
    async def _runner():
        parent_call_sid = "CA_monotonic_terminal_test"
        canonical_id = uuid.uuid5(uuid.NAMESPACE_OID, parent_call_sid)
        initial_ended_at = datetime(2026, 10, 8, 12, 2, 0, tzinfo=UTC)

        mock_call = Call(
            id=canonical_id,
            org_id=uuid.uuid4(),
            caller_phone="+1234567890",
            duration_seconds=120,
            ended_at=initial_ended_at,
        )

        mock_db = AsyncMock()
        mock_db.execute.return_value = MagicMock(
            scalars=MagicMock(return_value=MagicMock(first=MagicMock(return_value=mock_call)))
        )
        mock_db.commit = AsyncMock()

        maker = MagicMock()
        maker.return_value.__aenter__.return_value = mock_db
        maker.return_value.__aexit__.return_value = None

        await handle_twilio_dial_status(
            CallSid=parent_call_sid,
            DialCallSid="CA_child_leg_late",
            DialCallStatus="busy",
            DialCallDuration="0",
            session_factory=maker,
        )
        assert mock_call.duration_seconds == 120
        assert mock_call.ended_at == initial_ended_at

    asyncio.run(_runner())


def test_call_sid_uuid5_canonical_isolation():
    sid_a = "CA_test_isolation_root"
    sid_b = "CA_test_isolation_root_extended"
    id_a = uuid.uuid5(uuid.NAMESPACE_OID, sid_a)
    id_b = uuid.uuid5(uuid.NAMESPACE_OID, sid_b)
    assert id_a != id_b
    assert id_a == uuid.uuid5(uuid.NAMESPACE_OID, sid_a)


def test_real_twilio_hmac_signature_validation():
    async def _runner():
        auth_token = "mock_secret_twilio_token_12345"
        validator = RequestValidator(auth_token)
        url = "https://dispatch-demo.ngrok-free.app/api/v1/telephony/twilio/inbound"
        form_params = {"From": "+15551234567", "To": "+15559876543", "CallSid": "CA_signature_test"}

        valid_signature = validator.compute_signature(url, form_params)

        with (
            patch.object(settings, "TWILIO_AUTH_TOKEN", auth_token),
            patch.object(settings, "NGROK_DOMAIN", "dispatch-demo.ngrok-free.app"),
        ):
            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/telephony/twilio/inbound",
                "headers": [
                    (b"x-twilio-signature", valid_signature.encode("utf-8")),
                    (b"host", b"dispatch-demo.ngrok-free.app"),
                    (b"x-forwarded-proto", b"https"),
                    (b"x-forwarded-host", b"dispatch-demo.ngrok-free.app"),
                    (b"content-type", b"application/x-www-form-urlencoded"),
                ],
                "query_string": b"",
            }

            body_bytes = b"From=%2B15551234567&To=%2B15559876543&CallSid=CA_signature_test"

            async def receive():
                return {"type": "http.request", "body": body_bytes}

            req = Request(scope, receive)
            is_valid = await validate_twilio_request(req)
            assert is_valid is True

            scope_tampered = {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/telephony/twilio/inbound",
                "headers": [
                    (b"x-twilio-signature", b"forged_invalid_signature_here"),
                    (b"host", b"dispatch-demo.ngrok-free.app"),
                    (b"content-type", b"application/x-www-form-urlencoded"),
                ],
                "query_string": b"",
            }
            req_tampered = Request(scope_tampered, receive)
            with pytest.raises(HTTPException) as exc_tampered:
                await validate_twilio_request(req_tampered)
            assert exc_tampered.value.status_code == 403

    asyncio.run(_runner())


def test_hotline_write_boundary_validation():
    async def _runner():
        org_id = uuid.uuid4()
        mock_org = Organization(
            id=org_id,
            name="Main Practice",
            phone="+15551112222",
            country_code="US",
            timezone="Asia/Kolkata",
            currency_code="INR",
        )

        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_org)
        mock_db.scalar = AsyncMock(return_value=None)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        updated = await update_organization_settings(
            db=mock_db,
            org_id=org_id,
            updates=OrgConfigUpdate(phone="+12125550199"),
        )
        assert updated.phone == "+12125550199"

    asyncio.run(_runner())


def _signed_request(url_path: str, host: bytes, signature: str, body: bytes) -> Request:
    async def receive():
        return {"type": "http.request", "body": body}

    scope = {
        "type": "http",
        "method": "POST",
        "scheme": "http",
        "server": ("10.0.0.5", 10000),
        "path": url_path,
        "headers": [
            (b"x-twilio-signature", signature.encode("utf-8")),
            (b"host", host),
            (b"content-type", b"application/x-www-form-urlencoded"),
        ],
        "query_string": b"",
    }
    return Request(scope, receive)


def test_twilio_signature_is_accepted_behind_a_proxy_with_public_api_url():
    async def run():
        token = "render-production-token"
        public = "https://dispatch-api.onrender.com"
        path = "/api/v1/telephony/twilio/inbound"
        form = {"From": "+15551234567", "To": "+15559876543", "CallSid": "CA_render"}
        signature = RequestValidator(token).compute_signature(f"{public}{path}", form)
        body = b"From=%2B15551234567&To=%2B15559876543&CallSid=CA_render"
        with (
            patch.object(settings, "TWILIO_AUTH_TOKEN", token),
            patch.object(settings, "NGROK_DOMAIN", ""),
            patch.object(settings, "PUBLIC_API_URL", f"{public}/"),
        ):
            assert await validate_twilio_request(_signed_request(path, b"10.0.0.5:10000", signature, body)) is True
            with pytest.raises(HTTPException) as rejected:
                await validate_twilio_request(_signed_request(path, b"10.0.0.5:10000", "forged", body))
            assert rejected.value.status_code == 403

    asyncio.run(run())


def test_status_callbacks_use_the_public_api_url():
    from app.core.telephony_security import public_api_base

    with (
        patch.object(settings, "PUBLIC_API_URL", "https://dispatch-api.onrender.com/"),
        patch.object(settings, "NGROK_DOMAIN", "ignored.ngrok-free.app"),
    ):
        assert public_api_base() == "https://dispatch-api.onrender.com"
    with patch.object(settings, "PUBLIC_API_URL", ""), patch.object(settings, "NGROK_DOMAIN", "dev.ngrok-free.app"):
        assert public_api_base() == "https://dev.ngrok-free.app"
