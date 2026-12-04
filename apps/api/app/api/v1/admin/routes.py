import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.superadmin import require_superadmin
from app.models.subscription import Subscription
from app.models.user import User
from app.schemas.admin import (
    AuditPage,
    CallDetail,
    CallPage,
    CircuitResetRequest,
    ClinicActionRequest,
    ClinicDetail,
    ClinicPage,
    CommandCenter,
    Costs,
    CostSyncRequest,
    DataOverview,
    FeedbackBulkRequest,
    FeedbackDetail,
    FeedbackItem,
    FeedbackPage,
    FeedbackReplyRequest,
    FeedbackUpdateRequest,
    Funnel,
    PriceBookResponse,
    PriceCreateRequest,
    ProviderPriceRow,
    RangeKey,
    RepriceRequest,
    SearchResult,
    StatementComparisonRow,
    StatementCreateRequest,
    SystemHealth,
    VoiceQuality,
)
from app.services.admin.audit import list_admin_actions, record_admin_action
from app.services.admin.calls import get_call_detail, list_calls
from app.services.admin.clinics import apply_clinic_action, get_clinic_detail, get_funnel, list_clinics
from app.services.admin.command import get_command_center
from app.services.admin.costs import (
    create_manual_statement,
    get_costs,
    get_price_book,
    get_statements_comparison,
)
from app.services.admin.directory import get_data_overview, search
from app.services.admin.health import circuit_keys, get_system_health
from app.services.admin.inbox import (
    bulk_update_feedback,
    get_feedback_detail,
    list_feedback,
    reply_feedback,
    unread_count,
    update_feedback,
)
from app.services.admin.quality import get_voice_quality
from app.services.costs.metered import reprice_usage_costs
from app.services.costs.prices import upsert_price
from app.services.costs.sync import run_cost_sync
from app.services.voice.providers.circuit_breaker import circuit_breaker

router = APIRouter(prefix="/admin", tags=["admin"])

RangeParam = Query("7d", alias="range")


@router.get("/command-center", response_model=CommandCenter)
async def command_center(
    range_key: RangeKey = RangeParam,
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_command_center(db, range_key)


@router.get("/health", response_model=SystemHealth)
async def system_health(_: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    return await get_system_health(db)


@router.post("/health/circuits/{key}/reset", response_model=SystemHealth)
async def reset_circuit(
    key: str,
    req: CircuitResetRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    if key not in circuit_keys():
        raise HTTPException(status_code=404, detail="Unknown provider circuit")
    before = await circuit_breaker.snapshot(key)
    await circuit_breaker.reset(key)
    record_admin_action(db, actor, "reset_circuit", "circuit", key, req.reason, before, {"state": "closed"})
    await db.commit()
    return await get_system_health(db)


@router.get("/calls", response_model=CallPage)
async def calls(
    range_key: RangeKey = RangeParam,
    org_id: UUID | None = Query(None),
    outcome: str | None = Query(None),
    end_reason: str | None = Query(None),
    flagged: bool = Query(False),
    live: bool = Query(False),
    q: str | None = Query(None, max_length=80),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await list_calls(
        db,
        range_key=range_key,
        org_id=org_id,
        outcome=outcome,
        end_reason=end_reason,
        flagged=flagged,
        live=live,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/calls/{call_id}", response_model=CallDetail)
async def call_detail(call_id: UUID, _: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    detail = await get_call_detail(db, call_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Call not found")
    return detail


@router.get("/clinics", response_model=ClinicPage)
async def clinics(
    range_key: RangeKey = RangeParam,
    search_term: str | None = Query(None, alias="q", max_length=80),
    plan: str | None = Query(None),
    status: str | None = Query(None),
    state: str | None = Query(None),
    attention: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await list_clinics(
        db,
        range_key=range_key,
        search=search_term,
        plan=plan,
        status=status,
        state=state,
        attention=attention,
        limit=limit,
        offset=offset,
    )


@router.get("/clinics/funnel", response_model=Funnel)
async def clinic_funnel(
    range_key: RangeKey = Query("30d", alias="range"),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_funnel(db, range_key)


@router.get("/clinics/{org_id}", response_model=ClinicDetail)
async def clinic_detail(
    org_id: UUID,
    range_key: RangeKey = RangeParam,
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    detail = await get_clinic_detail(db, org_id, range_key)
    if not detail:
        raise HTTPException(status_code=404, detail="Clinic not found")
    return detail


@router.post("/clinics/{org_id}/actions", response_model=ClinicDetail)
async def clinic_action(
    org_id: UUID,
    req: ClinicActionRequest,
    range_key: RangeKey = RangeParam,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await apply_clinic_action(db, org_id, req, actor)
    return await get_clinic_detail(db, org_id, range_key)


@router.get("/voice-quality", response_model=VoiceQuality)
async def voice_quality(
    range_key: RangeKey = RangeParam,
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_voice_quality(db, range_key)


_last_manual_sync_at = 0.0


@router.get("/costs", response_model=Costs)
async def costs(
    range_key: RangeKey = RangeParam,
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_costs(db, range_key)


@router.get("/costs/prices", response_model=PriceBookResponse)
async def costs_prices(_: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    return await get_price_book(db)


@router.post("/costs/prices", response_model=ProviderPriceRow)
async def costs_add_price(
    req: PriceCreateRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    row = await upsert_price(
        db,
        provider=req.provider,
        sku=req.sku,
        unit=req.unit,
        unit_price_usd=req.unit_price_usd,
        tier=req.tier,
        included_per_month=req.included_per_month,
        effective_from=req.effective_from,
        source_url=req.source_url,
        note=req.note,
        actor=actor,
        reason=req.reason,
    )
    return ProviderPriceRow(
        id=row.id,
        provider=row.provider,
        sku=row.sku,
        unit=row.unit,
        unit_price_usd=float(row.unit_price_usd),
        included_per_month=float(row.included_per_month or 0),
        tier=row.tier,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        source_url=row.source_url,
        note=row.note,
        created_at=row.created_at,
    )


@router.post("/costs/reprice")
async def costs_reprice(
    req: RepriceRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await reprice_usage_costs(db, start_at=req.start_at, end_at=req.end_at, actor=actor, reason=req.reason)


@router.get("/costs/statements", response_model=list[StatementComparisonRow])
async def costs_statements(
    months: int = Query(6, ge=1, le=24),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_statements_comparison(db, months=months)


@router.post("/costs/statements")
async def costs_add_statement(
    req: StatementCreateRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    row = await create_manual_statement(db, req, actor)
    return {
        "id": str(row.id),
        "provider": row.provider,
        "period_month": row.period_month.isoformat(),
        "amount_usd": float(row.amount_usd),
    }


@router.post("/costs/sync")
async def costs_sync(
    req: CostSyncRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    global _last_manual_sync_at
    now = time.monotonic()
    if now - _last_manual_sync_at < 60.0:
        raise HTTPException(status_code=429, detail="Cost sync is rate-limited to once per minute")
    _last_manual_sync_at = now
    res = await run_cost_sync(db, call_id=req.call_id)
    record_admin_action(db, actor, "manual_cost_sync", "usage_costs", req.call_id, req.reason, {}, res)
    await db.commit()
    return res


@router.get("/inbox", response_model=FeedbackPage)
async def inbox(
    view: str | None = Query(None),
    status: str | None = Query(None),
    category: str | None = Query(None),
    org_id: UUID | None = Query(None),
    q: str | None = Query(None, max_length=120),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await list_feedback(
        db,
        view=view,
        status=status,
        category=category,
        org_id=org_id,
        q=q,
        actor_id=actor.id,
        limit=limit,
        offset=offset,
    )


@router.get("/inbox/unread")
async def inbox_unread(_: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    return {"count": await unread_count(db)}


@router.post("/inbox/bulk")
async def inbox_bulk(
    req: FeedbackBulkRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return {"updated": await bulk_update_feedback(db, req, actor)}


@router.get("/inbox/{feedback_id}", response_model=FeedbackDetail)
async def inbox_detail(
    feedback_id: UUID,
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    detail = await get_feedback_detail(db, feedback_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Feedback not found")
    return detail


@router.post("/inbox/{feedback_id}/messages", response_model=FeedbackDetail)
async def inbox_reply(
    feedback_id: UUID,
    req: FeedbackReplyRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await reply_feedback(db, feedback_id, req, actor)


@router.patch("/inbox/{feedback_id}", response_model=FeedbackItem)
async def inbox_update(
    feedback_id: UUID,
    req: FeedbackUpdateRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await update_feedback(db, feedback_id, req, actor)


@router.get("/audit", response_model=AuditPage)
async def audit(
    org_id: UUID | None = Query(None),
    action: str | None = Query(None),
    actor: str | None = Query(None, max_length=120),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await list_admin_actions(db, org_id=org_id, action=action, actor=actor, limit=limit, offset=offset)


@router.get("/data", response_model=DataOverview)
async def data_overview(
    range_key: RangeKey = Query("30d", alias="range"),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_data_overview(db, range_key)


@router.get("/search", response_model=SearchResult)
async def global_search(
    q: str = Query(..., min_length=1, max_length=80),
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await search(db, q)


class AdjustVoiceMinutesRequest(BaseModel):
    email: EmailStr
    voice_minutes: int
    plan: str | None = None
    reason: str = "Set by grant_minutes script"


@router.patch("/subscriptions/adjust-voice-minutes")
async def adjust_voice_minutes(
    req: AdjustVoiceMinutesRequest,
    actor: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    if req.voice_minutes < 1 or req.voice_minutes > 100_000:
        raise HTTPException(status_code=422, detail="voice_minutes must be between 1 and 100000")
    if req.plan and req.plan not in ("free", "starter", "pro"):
        raise HTTPException(status_code=422, detail="plan must be free, starter or pro")

    user = (await db.execute(select(User).where(User.email == req.email.lower()))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail=f"No user found with email {req.email}")

    sub = await db.get(Subscription, user.org_id)
    if not sub:
        raise HTTPException(status_code=404, detail=f"No subscription found for org {user.org_id}")

    old_minutes = sub.voice_minutes
    old_plan = sub.plan
    sub.voice_minutes = req.voice_minutes
    if req.plan:
        sub.plan = req.plan
    record_admin_action(
        db,
        actor,
        "set_voice_minutes",
        "subscription",
        user.org_id,
        req.reason,
        {"voice_minutes": old_minutes, "plan": old_plan},
        {"voice_minutes": sub.voice_minutes, "plan": sub.plan},
        user.org_id,
    )
    await db.commit()
    await db.refresh(sub)

    return {
        "org_id": str(user.org_id),
        "email": req.email,
        "old_plan": old_plan,
        "new_plan": sub.plan,
        "old_voice_minutes": old_minutes,
        "new_voice_minutes": sub.voice_minutes,
        "voice_seconds_used": sub.voice_seconds_used,
        "remaining_seconds": max(0, sub.voice_minutes * 60 - sub.voice_seconds_used),
    }
