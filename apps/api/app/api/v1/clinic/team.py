from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    get_current_tenant_org,
    get_current_user,
    get_verified_auth_identity,
    require_clinic_administrator,
)
from app.models.user import User
from app.services.clinic.team import (
    InviteAcceptRequest,
    InviteCreateRequest,
    MemberUpdateRequest,
    accept_invite_service,
    cancel_invite_service,
    create_invite_service,
    list_team_service,
    update_member_service,
)

router = APIRouter()


@router.get("")
@router.get("/")
async def get_team(
    org_id: UUID = Depends(get_current_tenant_org),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    is_admin = current_user.role == "doctor" or bool(current_user.is_platform_admin)
    data = await list_team_service(db, org_id)
    if is_admin:
        return data
    self_rows = [u for u in data.get("users", []) if u.get("id") == str(current_user.id)]
    return {"users": self_rows, "invites": []}


@router.post("/invites")
async def create_invite(
    req: InviteCreateRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await create_invite_service(db, org_id, current_user.id, req)


@router.post("/invites/accept")
async def accept_invite(
    req: InviteAcceptRequest,
    identity: dict = Depends(get_verified_auth_identity),
    db: AsyncSession = Depends(get_db),
):
    return await accept_invite_service(
        db,
        identity["id"],
        identity["email"],
        identity.get("full_name"),
        req,
    )


@router.patch("/{user_id}")
async def update_member(
    user_id: UUID,
    req: MemberUpdateRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    return await update_member_service(db, org_id, user_id, req)


@router.delete("/invites/{id}")
async def cancel_invite(
    id: UUID,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    return await cancel_invite_service(db, org_id, id)
