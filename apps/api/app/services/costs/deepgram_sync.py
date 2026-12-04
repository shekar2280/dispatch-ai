import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.call import Call
from app.models.organization import Organization
from app.models.usage_cost import UsageCost
from app.services.costs.call_status import recompute_call_cost_status
from app.services.infra.redis_cache import distributed_redis

logger = logging.getLogger(__name__)

DEEPGRAM_CURSOR_KEY = "costs:cursor:deepgram"
MATCH_LEAD = timedelta(seconds=5)
MATCH_TAIL = timedelta(seconds=30)
OPEN_CALL_MAX = timedelta(hours=2)


def _model_from_path(path: str) -> str | None:
    try:
        values = parse_qs(urlparse(path).query).get("model")
    except ValueError:
        return None
    return values[0] if values else None


def _tts_characters(response: dict) -> int:
    segments = ((response.get("tts_details") or {}).get("speech_segments")) or []
    total = 0
    for seg in segments:
        try:
            total += int(seg.get("characters") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
    return total


async def _sole_call_running_at(db: AsyncSession, at: datetime) -> Call | None:
    candidates = (
        await db.scalars(
            select(Call)
            .where(
                Call.started_at <= at + MATCH_LEAD,
                or_(
                    Call.ended_at >= at - MATCH_TAIL,
                    and_(Call.ended_at.is_(None), Call.started_at >= at - OPEN_CALL_MAX),
                ),
            )
            .limit(2)
        )
    ).all()
    return candidates[0] if len(candidates) == 1 else None


def _parse_tags(tags: list[str] | None) -> tuple[UUID | None, UUID | None]:
    call_id: UUID | None = None
    org_id: UUID | None = None
    for tag in tags or []:
        if not isinstance(tag, str):
            continue
        if tag.startswith("call:") and tag != "call:none":
            try:
                call_id = UUID(tag.split(":", 1)[1])
            except ValueError:
                pass
        elif tag.startswith("org:"):
            try:
                org_id = UUID(tag.split(":", 1)[1])
            except ValueError:
                pass
    return call_id, org_id


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.now(UTC)
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return datetime.now(UTC)


async def _get_cursor() -> str | None:
    try:
        client = await distributed_redis.get_client()
        if client is not None:
            return await client.get(DEEPGRAM_CURSOR_KEY)
    except Exception:
        pass
    return None


async def _set_cursor(value: str) -> None:
    try:
        client = await distributed_redis.get_client()
        if client is not None:
            await client.set(DEEPGRAM_CURSOR_KEY, value)
    except Exception:
        pass


async def sync_deepgram_costs(
    db: AsyncSession,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> int:
    project_id = settings.DEEPGRAM_PROJECT_ID
    api_key = settings.DEEPGRAM_USAGE_API_KEY or settings.DEEPGRAM_API_KEY
    if not (project_id and api_key):
        return 0

    headers = {"Authorization": f"Token {api_key}"}
    cursor = await _get_cursor()
    page_size = 100
    params: dict[str, str | int] = {"limit": page_size, "page": 0}
    if cursor:
        params["start"] = cursor

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=20.0)
    processed = 0
    newest_ts: str | None = cursor
    oldest_unpriced_ts: str | None = None
    touched_call_ids: set[UUID] = set()
    try:
        while True:
            url = f"https://api.deepgram.com/v1/projects/{project_id}/requests"
            res = await client.get(url, headers=headers, params=params)
            if res.status_code != 200:
                logger.warning("Deepgram requests sync returned HTTP %s", res.status_code)
                break
            data = res.json()
            reqs = data.get("requests") or []
            if not reqs:
                break
            for item in reqs:
                req_id = item.get("request_id")
                if not req_id:
                    continue
                path = str(item.get("path") or "")
                component = "tts" if "speak" in path else "stt"
                unit = "character" if component == "tts" else "audio_second"
                response = item.get("response") or {}
                details = response.get("details") or {}
                usd = details.get("usd")
                if usd is None:
                    usd = item.get("usd")
                created_str = item.get("created") or item.get("ended")
                if usd is None:
                    still_running = not response.get("completed")
                    if (
                        still_running
                        and created_str
                        and (oldest_unpriced_ts is None or created_str < oldest_unpriced_ts)
                    ):
                        oldest_unpriced_ts = created_str
                    continue
                tags = ((item.get("config") or {}).get("tags")) or details.get("tags") or item.get("tags") or []
                call_id, org_id = _parse_tags(tags)
                occurred_at = _parse_iso(created_str)
                if created_str and (newest_ts is None or created_str > newest_ts):
                    newest_ts = created_str
                linked_by = "tag" if call_id else None
                if call_id is None and not tags:
                    match = await _sole_call_running_at(db, occurred_at)
                    if match is not None:
                        call_id, org_id, linked_by = match.id, match.org_id, "time_window"

                if component == "tts":
                    qty = Decimal(_tts_characters(response) or details.get("characters") or 0)
                else:
                    qty = Decimal(str(details.get("duration") or 0))
                sku = str(
                    _model_from_path(path) or details.get("model") or ("aura" if component == "tts" else "nova-3")
                )
                existing = await db.scalar(
                    select(UsageCost).where(
                        UsageCost.provider == "deepgram",
                        UsageCost.component == component,
                        UsageCost.provider_ref == str(req_id),
                    )
                )
                if call_id is not None and await db.get(Call, call_id) is None:
                    call_id = None
                if org_id is not None and await db.get(Organization, org_id) is None:
                    org_id = None
                amt_usd = Decimal(str(usd)).quantize(Decimal("0.000001"))
                if existing is None:
                    db.add(
                        UsageCost(
                            call_id=call_id,
                            org_id=org_id,
                            occurred_at=occurred_at,
                            provider="deepgram",
                            component=component,
                            sku=sku,
                            unit=unit,
                            quantity=qty,
                            amount=amt_usd,
                            currency="USD",
                            amount_usd=amt_usd,
                            source="provider_reported",
                            status="final",
                            provider_ref=str(req_id),
                            raw={**item, "linked_by": linked_by},
                        )
                    )
                    processed += 1
                    if call_id is not None:
                        touched_call_ids.add(call_id)

            if len(reqs) < page_size:
                break
            params["page"] = int(params["page"]) + 1

        await db.flush()
        for cid in touched_call_ids:
            call = await db.get(Call, cid)
            if call:
                await recompute_call_cost_status(db, call)
        await db.commit()
        next_cursor = newest_ts
        if oldest_unpriced_ts and (next_cursor is None or oldest_unpriced_ts < next_cursor):
            next_cursor = oldest_unpriced_ts
        if next_cursor and next_cursor != cursor:
            await _set_cursor(next_cursor)
    finally:
        if owns_client:
            await client.aclose()
    return processed
