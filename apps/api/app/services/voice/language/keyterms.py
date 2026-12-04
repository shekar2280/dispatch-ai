from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User

logger = logging.getLogger("dispatch.voice.keyterms")

MAX_KEYTERMS = 100

_BASE_CLINICAL_TERMS: tuple[str, ...] = (
    "appointment",
    "reschedule",
    "cancel",
    "booking",
    "consultation",
    "prescription",
    "follow up",
    "checkup",
    "fever",
    "cough",
    "pain",
    "headache",
    "doctor",
    "receptionist",
    "clinic",
)


def _clean_term(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.strip().lower().split())


async def collect_org_keyterms(
    db: AsyncSession,
    org_id: UUID,
    *,
    org: Any = None,
    include_base: bool = True,
) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()

    def _add(value: Any) -> None:
        cleaned = _clean_term(value)
        if cleaned and cleaned not in seen:
            terms.append(cleaned)
            seen.add(cleaned)

    settings = getattr(org, "voice_settings", None) or {}
    for extra in settings.get("keyterms") or []:
        _add(extra)

    try:
        rows = (
            (
                await db.execute(
                    select(User.full_name).where(
                        User.org_id == org_id,
                        User.role == "doctor",
                        User.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        for raw in rows:
            if not raw:
                continue
            full = _clean_term(raw)
            if not full:
                continue
            _add(full)
            tokens = full.split()
            if len(tokens) > 1:
                _add(tokens[-1])
    except Exception:
        logger.warning("Keyterm doctor lookup failed org=%s", org_id, exc_info=True)

    if include_base:
        for term in _BASE_CLINICAL_TERMS:
            _add(term)

    return terms[:MAX_KEYTERMS]
