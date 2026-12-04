import asyncio
import os
from pathlib import Path

import asyncpg
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = REPO_ROOT / "supabase" / "migrations"
SUPABASE_STUB = Path(__file__).resolve().parent / "integration" / "supabase_stub.sql"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def get_test_database_url() -> str:
    value = os.environ.get("TEST_DATABASE_URL", "")
    if not value:
        raise RuntimeError("TEST_DATABASE_URL must identify a disposable test database")
    parsed = make_url(value)
    if parsed.get_backend_name() != "postgresql" or "test" not in (parsed.database or "").lower():
        raise RuntimeError("TEST_DATABASE_URL must use PostgreSQL and a database name containing 'test'")
    if parsed.host not in LOCAL_HOSTS:
        raise RuntimeError("TEST_DATABASE_URL must point at a local disposable database; the tests drop its schema")
    return parsed.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)


def _asyncpg_dsn() -> str:
    return make_url(get_test_database_url()).set(drivername="postgresql").render_as_string(hide_password=False)


async def _rebuild() -> None:
    connection = await asyncpg.connect(_asyncpg_dsn())
    try:
        await connection.execute("drop schema if exists public cascade; drop schema if exists auth cascade;")
        await connection.execute("create schema public; grant all on schema public to public;")
        await connection.execute(SUPABASE_STUB.read_text(encoding="utf-8"))
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            await connection.execute(migration.read_text(encoding="utf-8"))
    finally:
        await connection.close()


def rebuild_test_database() -> None:
    asyncio.run(_rebuild())
