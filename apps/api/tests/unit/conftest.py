from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.database import Base

compiles(JSONB, "sqlite")(lambda type_, compiler, **kw: "JSON")
compiles(PG_UUID, "sqlite")(lambda type_, compiler, **kw: "CHAR(36)")

_SQLITE_ENGINE = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
Base.metadata.create_all(_SQLITE_ENGINE)
_SqliteSession = sessionmaker(bind=_SQLITE_ENGINE)


class AsyncSqliteSession:
    def __init__(self, session):
        self.session = session

    def add(self, obj):
        self.session.add(obj)

    def add_all(self, objs):
        self.session.add_all(objs)

    async def commit(self):
        self.session.commit()

    async def flush(self):
        self.session.flush()

    async def rollback(self):
        self.session.rollback()

    async def refresh(self, obj):
        self.session.refresh(obj)

    async def get(self, entity, ident):
        return self.session.get(entity, ident)

    async def scalar(self, stmt, *args, **kwargs):
        if "pg_advisory" in str(stmt):
            return 1
        return self.session.scalar(stmt, *args, **kwargs)

    async def scalars(self, stmt, *args, **kwargs):
        return self.session.scalars(stmt, *args, **kwargs)

    async def delete(self, obj):
        self.session.delete(obj)

    async def execute(self, stmt, *args, **kwargs):
        if "pg_advisory" in str(stmt):
            return MagicMock(scalars=MagicMock(return_value=MagicMock(all=list)))
        return self.session.execute(stmt, *args, **kwargs)


@pytest.fixture(autouse=True)
def no_real_redis(monkeypatch):
    from app.core.config import settings
    from app.services.infra.redis_cache import distributed_redis

    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(distributed_redis, "_redis", None)


@pytest.fixture
def db_session():
    session = _SqliteSession()
    try:
        yield AsyncSqliteSession(session)
    finally:
        session.rollback()
        session.close()
