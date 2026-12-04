from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import Header, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.database import AsyncSessionLocal, engine
from app.core.security import _auth_identity_cache, get_verified_auth_identity
from app.main import app
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.models.user import User
from app.services.infra.redis_cache import distributed_redis
from app.services.voice.providers.budget import coordinator
from tests.database_support import rebuild_test_database

_TOKENS: dict[str, dict] = {}


@dataclass
class Clinic:
    org: Organization
    doctor: User
    receptionist: User
    staff: dict[str, User] = field(default_factory=dict)


@pytest.fixture(scope="session", autouse=True)
def database():
    rebuild_test_database()


@pytest.fixture(autouse=True)
async def isolated_connections():
    distributed_redis._redis = None
    distributed_redis._fallback_active = False
    coordinator.clear_overrides()
    _auth_identity_cache.clear()

    app.dependency_overrides[get_verified_auth_identity] = _identity_override
    yield
    app.dependency_overrides.pop(get_verified_auth_identity, None)
    _TOKENS.clear()
    if distributed_redis._redis is not None:
        await distributed_redis._redis.aclose()
        distributed_redis._redis = None
    coordinator.clear_overrides()
    await engine.dispose()


async def _identity_override(authorization: str | None = Header(None, alias="Authorization")):
    token = (authorization or "").removeprefix("Bearer ").strip()
    if token not in _TOKENS:
        raise HTTPException(status_code=401, detail="Authentication token required.")
    return _TOKENS[token]


@pytest.fixture
async def db():
    async with AsyncSessionLocal() as session:
        yield session


async def _create_user(session, org_id: UUID | None, role: str | None, label: str, platform_admin=False) -> User:
    user_id = uuid4()
    email = f"{label}-{user_id.hex[:8]}@example.com"
    await session.execute(
        text("insert into auth.users (id, email) values (:id, :email)"), {"id": user_id, "email": email}
    )
    user = User(
        id=user_id,
        org_id=org_id,
        email=email,
        full_name=f"{label.title()} {user_id.hex[:4]}",
        role=role,
        is_active=True,
        is_platform_admin=platform_admin,
    )
    session.add(user)
    return user


@pytest.fixture
def make_clinic(db):
    async def build(name: str = "Sunrise Clinic", **org_fields) -> Clinic:
        fields = {
            "country_code": "IN",
            "timezone": "Asia/Kolkata",
            "currency_code": "INR",
            "consultation_fee": 500,
            "slot_minutes": 15,
            "patients_per_slot": 1,
            "weekly_hours": {str(day): [["00:00", "23:59"]] for day in range(7)},
            **org_fields,
        }
        org = Organization(id=uuid4(), name=f"{name} {uuid4().hex[:6]}", **fields)
        db.add(org)
        await db.flush()
        db.add(
            Subscription(
                org_id=org.id, plan="starter", status="active", period_ends_at=datetime.now(UTC) + timedelta(days=30)
            )
        )
        doctor = await _create_user(db, org.id, "doctor", "doctor")
        receptionist = await _create_user(db, org.id, "receptionist", "receptionist")
        await db.commit()
        return Clinic(org=org, doctor=doctor, receptionist=receptionist)

    return build


@pytest.fixture
def make_user(db):
    async def build(org_id: UUID | None, role: str | None, label: str = "staff", platform_admin: bool = False) -> User:
        user = await _create_user(db, org_id, role, label, platform_admin)
        await db.commit()
        return user

    return build


@pytest.fixture
def make_signup(db):
    async def build(label: str = "signup") -> SimpleNamespace:
        identity = SimpleNamespace(id=uuid4(), full_name=f"Dr {label.title()}")
        identity.email = f"{label}-{identity.id.hex[:8]}@example.com"
        await db.execute(
            text("insert into auth.users (id, email) values (:id, :email)"),
            {"id": identity.id, "email": identity.email},
        )
        await db.commit()
        return identity

    return build


@pytest.fixture
async def client_for():
    clients: list[AsyncClient] = []

    def build(user: User | None) -> AsyncClient:
        headers = {}
        if user is not None:
            token = f"test-token-{user.id}"
            _TOKENS[token] = {"id": user.id, "email": user.email, "full_name": user.full_name}
            headers["Authorization"] = f"Bearer {token}"
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)
        clients.append(client)
        return client

    yield build
    for client in clients:
        await client.aclose()
