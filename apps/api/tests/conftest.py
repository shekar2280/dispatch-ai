import os
import socket
import sys
from pathlib import Path

import pytest

TESTS_ROOT = Path(__file__).resolve().parent
DATABASE_LAYERS = ("integration", "e2e")
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")
REQUIRE_DATABASE_TESTS = os.environ.get("REQUIRE_DATABASE_TESTS") == "1"

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL or "postgresql+asyncpg://test:test@127.0.0.1:1/dispatch_test"
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:1/0")
os.environ["ADMIN_SECRET_KEY"] = ""
for name in list(os.environ):
    if any(part in name for part in ("SUPABASE", "LIVEKIT", "TWILIO", "GROQ", "GEMINI", "DEEPGRAM", "ELEVEN")):
        os.environ.pop(name)

from app.core.config import settings  # noqa: E402

for name in type(settings).model_fields:
    if any(
        part in name for part in ("API_KEY", "API_SECRET", "AUTH_TOKEN", "SERVICE_ROLE", "ADMIN_SECRET", "SUPABASE_URL")
    ):
        setattr(settings, name, "")
settings.LIVEKIT_API_KEY = "unit-test-key"
settings.LIVEKIT_API_SECRET = "unit-test-secret-with-at-least-32-characters"


def _layer(item) -> str:
    return Path(str(item.path)).resolve().relative_to(TESTS_ROOT).parts[0]


def pytest_collection_modifyitems(config, items):
    database_items = [item for item in items if _layer(item) in DATABASE_LAYERS]
    for item in database_items:
        item.add_marker(pytest.mark.database)
    if not database_items or TEST_DATABASE_URL:
        return
    if REQUIRE_DATABASE_TESTS:
        raise pytest.UsageError("REQUIRE_DATABASE_TESTS=1 but TEST_DATABASE_URL is not set")
    skip = pytest.mark.skip(reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database to run this layer")
    for item in database_items:
        item.add_marker(skip)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def block_unexpected_network(request, monkeypatch):
    if request.node.get_closest_marker("database"):
        return
    original_connect = socket.socket.connect

    def connect(sock, address):
        if sys._getframe(1).f_code.co_name == "_fallback_socketpair" and address[0] in {"127.0.0.1", "::1"}:
            return original_connect(sock, address)
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise RuntimeError("Unit tests must not open network connections; mock the dependency")
        return original_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
