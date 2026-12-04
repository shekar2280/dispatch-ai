from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.call import Call
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.services.costs.deepgram_sync import sync_deepgram_costs


@pytest.mark.asyncio
async def test_tagged_requests_map_to_calls(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    org = Organization(id=uuid4(), name="Clinic D1", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    call = Call(id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=datetime.now(UTC))
    db_session.add_all([org, call])
    await db_session.commit()

    payload = {
        "requests": [
            {
                "request_id": "dg-req-1",
                "path": "/v1/listen",
                "created": "2026-12-03T10:00:00Z",
                "config": {"tags": [f"call:{call.id}", f"org:{org.id}"]},
                "response": {"details": {"usd": 0.0042, "duration": 18.5, "model": "nova-3"}},
            }
        ]
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        n = await sync_deepgram_costs(db_session, http_client=client)
    assert n == 1
    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "dg-req-1"))
    assert row.call_id == call.id
    assert row.org_id == org.id
    assert float(row.amount_usd) == pytest.approx(0.0042)
    assert row.source == "provider_reported"


@pytest.mark.asyncio
async def test_untagged_requests_kept_without_call(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    payload = {
        "requests": [
            {
                "request_id": "dg-req-untagged",
                "path": "/v1/speak",
                "created": "2026-12-03T10:05:00Z",
                "response": {"details": {"usd": 0.0011, "characters": 80, "model": "aura-asteria-en"}},
            }
        ]
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        n = await sync_deepgram_costs(db_session, http_client=client)
    assert n == 1
    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "dg-req-untagged"))
    assert row.call_id is None
    assert row.component == "tts"


@pytest.mark.asyncio
async def test_cursor_resumes_after_restart(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    stored: dict[str, str] = {}

    async def fake_get():
        return stored.get("cursor")

    async def fake_set(val: str):
        stored["cursor"] = val

    monkeypatch.setattr("app.services.costs.deepgram_sync._get_cursor", fake_get)
    monkeypatch.setattr("app.services.costs.deepgram_sync._set_cursor", fake_set)

    seen_starts: list[str | None] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_starts.append(req.url.params.get("start"))
        return httpx.Response(
            200,
            json={
                "requests": [
                    {
                        "request_id": f"dg-cur-{len(seen_starts)}",
                        "path": "/v1/listen",
                        "created": "2026-12-03T11:00:00Z",
                        "response": {"details": {"usd": 0.001, "duration": 5.0}},
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        await sync_deepgram_costs(db_session, http_client=client)
        await sync_deepgram_costs(db_session, http_client=client)

    assert seen_starts == [None, "2026-12-03T11:00:00Z"]


@pytest.mark.asyncio
async def test_pages_past_first_full_page(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    monkeypatch.setattr("app.services.costs.deepgram_sync._get_cursor", _none_cursor)
    monkeypatch.setattr("app.services.costs.deepgram_sync._set_cursor", _ignore_cursor)

    def handler(req: httpx.Request) -> httpx.Response:
        page = int(req.url.params.get("page"))
        count = 100 if page == 0 else 7
        reqs = [
            {
                "request_id": f"dg-p{page}-{i}",
                "path": "/v1/speak",
                "created": "2026-12-03T12:00:00Z",
                "response": {"details": {"usd": 0.0001, "characters": 10}},
            }
            for i in range(count)
        ]
        return httpx.Response(200, json={"page": page, "limit": 100, "requests": reqs})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        n = await sync_deepgram_costs(db_session, http_client=client)
    assert n == 107


@pytest.mark.asyncio
async def test_cursor_holds_at_oldest_unpriced_request(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    stored: dict[str, str] = {}

    async def fake_set(val: str):
        stored["cursor"] = val

    monkeypatch.setattr("app.services.costs.deepgram_sync._get_cursor", _none_cursor)
    monkeypatch.setattr("app.services.costs.deepgram_sync._set_cursor", fake_set)
    payload = {
        "requests": [
            {
                "request_id": "dg-live-stt",
                "path": "/v1/listen",
                "created": "2026-12-03T13:00:00Z",
                "response": {"details": {}},
            },
            {
                "request_id": "dg-done-tts",
                "path": "/v1/speak",
                "created": "2026-12-03T13:05:00Z",
                "response": {"details": {"usd": 0.0002, "characters": 20}},
            },
        ]
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        n = await sync_deepgram_costs(db_session, http_client=client)
    assert n == 1
    assert stored["cursor"] == "2026-12-03T13:00:00Z"


async def _none_cursor():
    return None


async def _ignore_cursor(val: str):
    return None


def _flux_tts(req_id: str, created: str, chars: int) -> dict:
    return {
        "request_id": req_id,
        "path": "/v2/speak?encoding=linear16&model=flux-priya-en&sample_rate=24000",
        "created": created,
        "response": {
            "details": {"usd": 0.004, "models": ["m-1"], "tags": [], "config": {}},
            "tts_details": {"speech_segments": [{"characters": chars, "model": "m-1", "tier": "flux-tts"}]},
        },
    }


async def _sync_payload(db_session, monkeypatch, payload: dict) -> int:
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    monkeypatch.setattr("app.services.costs.deepgram_sync._get_cursor", _none_cursor)
    monkeypatch.setattr("app.services.costs.deepgram_sync._set_cursor", _ignore_cursor)
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        return await sync_deepgram_costs(db_session, http_client=client)


@pytest.mark.asyncio
async def test_untagged_tts_links_to_the_only_call_running(db_session, monkeypatch):
    org = Organization(id=uuid4(), name="Clinic D7", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    start = datetime(2019, 3, 7, 10, 0, tzinfo=UTC)
    call = Call(
        id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=start, ended_at=start + timedelta(minutes=2)
    )
    db_session.add_all([org, call])
    await db_session.commit()

    await _sync_payload(db_session, monkeypatch, {"requests": [_flux_tts("dg-flux-1", "2019-03-07T10:01:00Z", 85)]})

    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "dg-flux-1"))
    assert row.call_id == call.id
    assert row.org_id == org.id
    assert row.sku == "flux-priya-en"
    assert float(row.quantity) == 85
    assert row.raw["linked_by"] == "time_window"


@pytest.mark.asyncio
async def test_untagged_tts_stays_unlinked_when_calls_overlap(db_session, monkeypatch):
    org = Organization(id=uuid4(), name="Clinic D8", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    start = datetime(2019, 3, 7, 11, 0, tzinfo=UTC)
    a = Call(
        id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=start, ended_at=start + timedelta(minutes=3)
    )
    b = Call(
        id=uuid4(),
        org_id=org.id,
        caller_phone="simulator",
        started_at=start + timedelta(minutes=1),
        ended_at=start + timedelta(minutes=4),
    )
    db_session.add_all([org, a, b])
    await db_session.commit()

    await _sync_payload(db_session, monkeypatch, {"requests": [_flux_tts("dg-flux-2", "2019-03-07T11:02:00Z", 40)]})

    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "dg-flux-2"))
    assert row.call_id is None
    assert row.raw["linked_by"] is None


@pytest.mark.asyncio
async def test_preview_tagged_call_none_is_never_time_matched(db_session, monkeypatch):
    org = Organization(id=uuid4(), name="Clinic D9", timezone="Asia/Kolkata", currency_code="INR", country_code="IN")
    start = datetime(2019, 3, 7, 12, 0, tzinfo=UTC)
    call = Call(
        id=uuid4(), org_id=org.id, caller_phone="simulator", started_at=start, ended_at=start + timedelta(minutes=2)
    )
    db_session.add_all([org, call])
    await db_session.commit()
    item = _flux_tts("dg-preview-1", "2019-03-07T12:01:00Z", 30)
    item["response"]["details"]["tags"] = ["call:none", "feature:tts_preview"]

    await _sync_payload(db_session, monkeypatch, {"requests": [item]})

    row = await db_session.scalar(select(UsageCost).where(UsageCost.provider_ref == "dg-preview-1"))
    assert row.call_id is None


@pytest.mark.asyncio
async def test_failed_requests_do_not_pin_the_cursor(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEEPGRAM_PROJECT_ID", "proj-1")
    monkeypatch.setattr(settings, "DEEPGRAM_USAGE_API_KEY", "dg-key")
    stored: dict[str, str] = {}

    async def fake_set(val: str):
        stored["cursor"] = val

    monkeypatch.setattr("app.services.costs.deepgram_sync._get_cursor", _none_cursor)
    monkeypatch.setattr("app.services.costs.deepgram_sync._set_cursor", fake_set)
    payload = {
        "requests": [
            {
                "request_id": "dg-failed",
                "path": "/v2/speak?model=flux-priya-en",
                "created": "2026-11-23T11:58:58Z",
                "response": {"code": 403, "completed": "2026-11-23T11:58:58Z", "details": {}},
            },
            _flux_tts("dg-ok", "2026-12-03T14:00:00Z", 20),
        ]
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        await sync_deepgram_costs(db_session, http_client=client)
    assert stored["cursor"] == "2026-12-03T14:00:00Z"
