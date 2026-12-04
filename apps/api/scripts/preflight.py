import asyncio
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import text

import app.models  # noqa: F401
from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base
from app.core.telephony_security import public_api_base

TIMEOUT = httpx.Timeout(10.0)


class Skip(Exception):
    pass


def require(*names: str) -> None:
    missing = [name for name in names if not getattr(settings, name, "")]
    if missing:
        raise Skip(f"not configured: {', '.join(missing)}")


async def database() -> str:
    require("DATABASE_URL")
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                text("select table_name, column_name from information_schema.columns where table_schema = 'public'")
            )
        ).all()
    live: dict[str, set[str]] = {}
    for table, column in rows:
        live.setdefault(table, set()).add(column)
    drift = []
    for name, table in Base.metadata.tables.items():
        missing = {column.name for column in table.columns} - live.get(name, set())
        if missing:
            drift.append(f"{name} missing {sorted(missing)}")
    if drift:
        raise RuntimeError("schema does not match the app: " + "; ".join(drift))
    return f"{len(Base.metadata.tables)} tables match the app models"


async def supabase_auth() -> str:
    require("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY")
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.get(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users",
            params={"page": 1, "per_page": 1},
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )
    response.raise_for_status()
    return "service role key accepted"


async def redis_ping() -> str:
    require("REDIS_URL")
    from redis.asyncio import from_url

    client = from_url(settings.REDIS_URL, socket_connect_timeout=5)
    try:
        await client.ping()
    finally:
        await client.aclose()
    return "ping ok"


async def gemini() -> str:
    require("GEMINI_API_KEY")
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.get(
            f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}",
            headers={"x-goog-api-key": settings.GEMINI_API_KEY},
        )
    response.raise_for_status()
    return f"key accepted, model {settings.GEMINI_MODEL} available"


async def groq() -> str:
    require("GROQ_API_KEY")
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.get(
            "https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"}
        )
    response.raise_for_status()
    return "key accepted"


async def deepgram() -> str:
    require("DEEPGRAM_API_KEY")
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.get(
            "https://api.deepgram.com/v1/projects", headers={"Authorization": f"Token {settings.DEEPGRAM_API_KEY}"}
        )
    response.raise_for_status()
    return "key accepted"


async def livekit() -> str:
    require("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    from livekit.api import ListRoomsRequest, LiveKitAPI

    url = settings.LIVEKIT_URL.replace("wss://", "https://").replace("ws://", "http://").rstrip("/")
    api = LiveKitAPI(url, settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
    try:
        rooms = await asyncio.wait_for(api.room.list_rooms(ListRoomsRequest()), timeout=10)
    finally:
        await api.aclose()
    return f"credentials accepted, {len(rooms.rooms)} active rooms"


async def twilio() -> str:
    require("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER")
    sid = settings.TWILIO_ACCOUNT_SID
    base = f"https://api.twilio.com/2010-04-01/Accounts/{sid}"
    async with httpx.AsyncClient(timeout=TIMEOUT, auth=(sid, settings.TWILIO_AUTH_TOKEN)) as client:
        account = await client.get(f"{base}.json")
        account.raise_for_status()
        numbers = await client.get(
            f"{base}/IncomingPhoneNumbers.json", params={"PhoneNumber": settings.TWILIO_PHONE_NUMBER}
        )
        numbers.raise_for_status()
    owned = numbers.json().get("incoming_phone_numbers", [])
    if not owned:
        raise RuntimeError("TWILIO_PHONE_NUMBER is not owned by this Twilio account")
    expected = f"{public_api_base()}/api/v1/telephony/twilio/inbound"
    voice_url = owned[0].get("voice_url") or ""
    if public_api_base() and voice_url.rstrip("/") != expected:
        raise RuntimeError(f"number's voice webhook is {voice_url or 'unset'}, expected {expected}")
    return f"account {account.json().get('status', 'unknown')}, number routes to this API"


async def public_url() -> str:
    require("PUBLIC_API_URL")
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        response = await client.get(f"{public_api_base()}/health")
    response.raise_for_status()
    return "health endpoint reachable"


CHECKS: list[tuple[str, Callable[[], Awaitable[str]]]] = [
    ("Database schema", database),
    ("Supabase Auth", supabase_auth),
    ("Redis", redis_ping),
    ("Gemini", gemini),
    ("Groq", groq),
    ("Deepgram", deepgram),
    ("LiveKit", livekit),
    ("Twilio", twilio),
    ("Public API URL", public_url),
]


def describe(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code} from {error.request.url.host}"
    return f"{type(error).__name__}: {error}"[:200]


async def main() -> int:
    failed = 0
    for name, check in CHECKS:
        try:
            print(f"PASS  {name}: {await check()}")
        except Skip as skip:
            failed += 1
            print(f"MISS  {name}: {skip}")
        except Exception as error:
            failed += 1
            print(f"FAIL  {name}: {describe(error)}")
    print(f"\n{len(CHECKS) - failed}/{len(CHECKS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
