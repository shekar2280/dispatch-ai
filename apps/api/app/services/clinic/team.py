import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.profile_validation import validate_person_name
from app.core.security import restore_user_sessions, revoke_user_sessions
from app.models.invitation import Invitation
from app.models.organization import Organization
from app.models.user import User


def _clean_name(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    return validate_person_name(value)


class InviteCreateRequest(BaseModel):
    email: EmailStr
    role: str = "receptionist"
    full_name: str | None = None

    _name = field_validator("full_name")(_clean_name)


class InviteAcceptRequest(BaseModel):
    token: str


class MemberUpdateRequest(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    full_name: str | None = None

    _name = field_validator("full_name")(_clean_name)


async def list_team_service(db: AsyncSession, org_id: UUID) -> dict:
    users_result = await db.execute(select(User).where(User.org_id == org_id).order_by(User.created_at.asc()))
    users = users_result.scalars().all()

    now = datetime.now(UTC)
    invites_result = await db.execute(
        select(Invitation)
        .where(
            Invitation.org_id == org_id,
            Invitation.expires_at > now,
        )
        .order_by(Invitation.expires_at.asc())
    )
    invites = invites_result.scalars().all()

    return {
        "users": [
            {
                "id": str(u.id),
                "email": u.email,
                "full_name": u.full_name,
                "role": str(getattr(u.role, "value", u.role)),
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ],
        "invites": [
            {
                "id": str(inv.id),
                "email": inv.email,
                "full_name": inv.full_name,
                "role": str(getattr(inv.role, "value", inv.role)),
                "expires_at": inv.expires_at.isoformat(),
            }
            for inv in invites
        ],
    }


async def create_invite_service(
    db: AsyncSession,
    org_id: UUID,
    invited_by: UUID,
    req: InviteCreateRequest,
) -> dict:
    normalized_email = req.email.strip().lower()
    role_clean = req.role.strip().lower()
    if role_clean != "receptionist":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only receptionist staff members can be invited to this clinic.",
        )

    now = datetime.now(UTC)
    active_staff_count = (
        await db.scalar(
            select(func.count(User.id)).where(
                User.org_id == org_id,
                User.role == "receptionist",
                User.is_active.is_(True),
            )
        )
        or 0
    )
    pending_invites_count = (
        await db.scalar(
            select(func.count(Invitation.id)).where(
                Invitation.org_id == org_id,
                Invitation.expires_at > now,
                Invitation.email != normalized_email,
            )
        )
        or 0
    )

    if active_staff_count + pending_invites_count >= 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum staff limit reached (2 receptionists). Remove an active staff member or revoke a pending invite.",
        )

    existing_user = await db.scalar(select(User).where(User.org_id == org_id, User.email == normalized_email))
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A staff member with this email already belongs to the clinic.",
        )

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(UTC) + timedelta(days=7)

    existing_invite = await db.scalar(
        select(Invitation).where(Invitation.org_id == org_id, Invitation.email == normalized_email)
    )
    if existing_invite:
        existing_invite.role = "receptionist"
        existing_invite.full_name = req.full_name
        existing_invite.token_hash = token_hash
        existing_invite.invited_by = invited_by
        existing_invite.expires_at = expires_at
        invite_id = existing_invite.id
    else:
        invite = Invitation(
            org_id=org_id,
            email=normalized_email,
            full_name=req.full_name,
            role="receptionist",
            token_hash=token_hash,
            invited_by=invited_by,
            expires_at=expires_at,
        )
        db.add(invite)
        await db.flush()
        invite_id = invite.id

    await db.commit()
    return {
        "id": str(invite_id),
        "email": normalized_email,
        "full_name": req.full_name,
        "role": "receptionist",
        "token": token,
        "expires_at": expires_at.isoformat(),
    }


async def accept_invite_service(
    db: AsyncSession,
    auth_user_id: UUID,
    auth_email: str,
    auth_full_name: str | None,
    req: InviteAcceptRequest,
) -> dict:
    token_clean = req.token.strip()
    if not token_clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation token is required.",
        )

    token_hash = hashlib.sha256(token_clean.encode("utf-8")).hexdigest()
    invite = await db.scalar(select(Invitation).where(Invitation.token_hash == token_hash))
    if not invite:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid invitation token.",
        )

    now = datetime.now(UTC)
    if invite.expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation token has expired.",
        )

    if invite.email.strip().lower() != auth_email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated email does not match invitation recipient.",
        )

    target_org = await db.get(Organization, invite.org_id)
    if not target_org or target_org.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Target clinic is unavailable or scheduled for deletion.",
        )

    user = await db.get(User, auth_user_id)
    if user and user.role == "doctor" and user.org_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account owns a clinic and cannot be added as a receptionist.",
        )
    if user and user.org_id and user.org_id != invite.org_id and user.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This Google account is already an active member of another clinic. "
                "Please have that clinic revoke your access before joining a new one."
            ),
        )
    if not user:
        user = User(
            id=auth_user_id,
            org_id=invite.org_id,
            email=auth_email.strip().lower(),
            full_name=invite.full_name or auth_full_name or auth_email.split("@")[0],
            role=invite.role,
            is_active=True,
            is_platform_admin=False,
        )
        db.add(user)
    else:
        user.org_id = invite.org_id
        user.role = invite.role
        user.is_active = True
        user.deleted_at = None
        if invite.full_name or auth_full_name:
            user.full_name = invite.full_name or auth_full_name

    org_id = invite.org_id
    role = invite.role
    await db.delete(invite)
    await db.commit()

    await restore_user_sessions(auth_user_id)

    return {
        "status": "success",
        "org_id": str(org_id),
        "role": str(getattr(role, "value", role)),
    }


async def update_member_service(
    db: AsyncSession,
    org_id: UUID,
    user_id: UUID,
    req: MemberUpdateRequest,
) -> dict:
    user = await db.get(User, user_id)
    if not user or user.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team member not found.",
        )

    if user.role == "doctor":
        if req.role is not None and req.role != "doctor":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change the clinic doctor's role.",
            )
        if req.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate the clinic doctor.",
            )

    if req.role is not None:
        role_clean = req.role.strip().lower()
        if role_clean != "receptionist":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Staff role can only be receptionist.",
            )
        user.role = role_clean

    if req.full_name is not None:
        user.full_name = req.full_name

    revoked_now = False
    restored_now = False
    if req.is_active is not None and user.role != "doctor":
        if user.is_active and req.is_active is False:
            revoked_now = True
        elif not user.is_active and req.is_active is True:
            restored_now = True
        user.is_active = req.is_active

    await db.commit()
    await db.refresh(user)

    if revoked_now:
        await revoke_user_sessions(user.id)
    elif restored_now:
        await restore_user_sessions(user.id)

    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": str(getattr(user.role, "value", user.role)),
        "is_active": user.is_active,
    }


async def cancel_invite_service(
    db: AsyncSession,
    org_id: UUID,
    invite_id: UUID,
) -> dict:
    invite = await db.get(Invitation, invite_id)
    if not invite or invite.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found.",
        )

    await db.delete(invite)
    await db.commit()
    return {"status": "success", "cancelled_invite_id": str(invite_id)}
