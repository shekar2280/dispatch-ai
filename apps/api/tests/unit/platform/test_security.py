import asyncio
import sys
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from supabase import AuthApiError

from app.core import security
from app.models.call import Call
from app.models.patient import Patient
from app.services.appointments.booking import _resolve_patient


def run(coroutine):
    if sys.platform != "win32":
        return asyncio.run(coroutine)
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("Unexpected asynchronous operation in isolated auth test")


def test_bearer_header_is_required():
    for authorization in (None, "", "Basic token", "Bearer "):
        with pytest.raises(HTTPException) as error:
            run(security.get_verified_auth_identity(authorization))
        assert error.value.status_code == 401


def test_expired_token_and_auth_outage_have_different_responses(monkeypatch):
    monkeypatch.setattr(
        security,
        "get_supabase_admin_client",
        lambda: SimpleNamespace(auth=SimpleNamespace(get_user=lambda _token: None)),
    )

    async def invalid_token(*_args):
        raise AuthApiError("expired", 401, None)

    monkeypatch.setattr(security, "run_in_threadpool", invalid_token)
    with pytest.raises(HTTPException) as error:
        run(security.get_verified_auth_identity("Bearer expired"))
    assert error.value.status_code == 401

    async def auth_outage(*_args):
        raise RuntimeError("network unavailable")

    monkeypatch.setattr(security, "run_in_threadpool", auth_outage)
    with pytest.raises(HTTPException) as error:
        run(security.get_verified_auth_identity("Bearer valid"))
    assert error.value.status_code == 503


def test_verified_identity_requires_confirmed_email(monkeypatch):
    user_id = uuid4()
    monkeypatch.setattr(
        security,
        "get_supabase_admin_client",
        lambda: SimpleNamespace(auth=SimpleNamespace(get_user=lambda _token: None)),
    )

    async def get_user(*_args):
        return SimpleNamespace(
            user=SimpleNamespace(
                id=str(user_id),
                email=" Doctor@Example.com ",
                email_confirmed_at="2026-10-10T00:00:00Z",
                user_metadata={"full_name": "Doctor"},
            )
        )

    monkeypatch.setattr(security, "run_in_threadpool", get_user)
    identity = run(security.get_verified_auth_identity("bearer valid"))
    assert identity["id"] == user_id
    assert identity["email"] == "doctor@example.com"


def test_user_without_org_id_raises_forbidden():
    user = SimpleNamespace(id=uuid4(), org_id=None)
    with pytest.raises(HTTPException) as error:
        run(security.get_current_tenant_org(current_user=user))
    assert error.value.status_code == 403


def _patient(first_name: str, last_name: str, org_id):
    return Patient(
        id=uuid4(),
        org_id=org_id,
        phone="+919876543210",
        full_name=f"{first_name} {last_name}",
        notes="private diagnosis",
        created_at=datetime.now(UTC),
    )


def test_operational_patient_model():
    patient = _patient("Rohan", "Sharma", uuid4())
    assert patient.full_name == "Rohan Sharma"
    assert patient.notes == "private diagnosis"


@pytest.mark.anyio
async def test_shared_phone_selects_patient_by_full_name():
    org_id = uuid4()
    mother = _patient("Sunita", "Sharma", org_id)
    son = _patient("Rohan", "Sharma", org_id)
    db = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = [mother, son]
    db.execute.return_value = result
    request = SimpleNamespace(patient_id=None, patient_name="Rohan Sharma", dob=None)

    resolved = await _resolve_patient(db, org_id, request, "+919876543210")
    assert resolved.id == son.id


def test_call_model_schema_invariants():
    assert Call.__tablename__ == "calls"
    columns = Call.__table__.columns
    assert "caller_phone" in columns
    assert "recording_path" in columns
    assert "transcript" in columns
    assert "duration_seconds" in columns


def test_token_identity_caching(monkeypatch):
    user_id = uuid4()
    call_count = 0

    monkeypatch.setattr(
        security,
        "get_supabase_admin_client",
        lambda: SimpleNamespace(auth=SimpleNamespace(get_user=lambda _token: None)),
    )

    async def get_user(*_args):
        nonlocal call_count
        call_count += 1
        return SimpleNamespace(
            user=SimpleNamespace(
                id=str(user_id),
                email="cached@example.com",
                email_confirmed_at="2026-10-10T00:00:00Z",
                user_metadata={"full_name": "Cached Doctor"},
            )
        )

    monkeypatch.setattr(security, "run_in_threadpool", get_user)

    token_str = f"test-cache-token-{uuid4().hex}"
    identity1 = run(security.get_verified_auth_identity(f"Bearer {token_str}"))
    identity2 = run(security.get_verified_auth_identity(f"Bearer {token_str}"))

    assert identity1["id"] == user_id
    assert identity2["id"] == user_id
    assert call_count == 1
