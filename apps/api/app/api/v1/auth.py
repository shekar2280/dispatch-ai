import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.profile_validation import (
    validate_clinic_name,
    validate_clinic_phone,
    validate_emergency_phone,
    validate_person_name,
)
from app.core.security import get_current_user, get_verified_auth_identity, revoke_auth_identity
from app.models.organization import Organization
from app.models.subscription import Subscription
from app.models.user import User
from app.services.clinic.weekly_hours import DEFAULT_WEEKLY_HOURS
from app.services.voice.retention import purge_org_audio

GRACE_PERIOD_DAYS = 14

router = APIRouter()


class OnboardClinicRequest(BaseModel):
    name: str = Field(..., min_length=1)
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    country_code: str = Field(..., min_length=2, max_length=2)
    emergency_phone: str | None = None
    timezone: str = Field(..., min_length=1)
    currency_code: str = Field(..., min_length=3, max_length=3)
    full_name: str | None = None
    slot_minutes: int = Field(default=30, gt=0)
    consultation_fee: float = Field(default=0.0, ge=0.0)
    primary_language: str | None = Field(default=None, max_length=8)
    voice_id: str | None = Field(default=None, max_length=64)
    greeting: str | None = Field(default=None, max_length=800)
    specialty: str | None = Field(default=None, max_length=80)
    services_offered: list[dict] | None = Field(default=None)

    @field_validator("timezone")
    @classmethod
    def _known_iana_zone(cls, value: str) -> str:
        name = value.strip()
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"'{name}' is not a known IANA timezone name") from None
        return name

    @field_validator("name")
    @classmethod
    def _valid_name(cls, value: str) -> str:
        return validate_clinic_name(value)

    @field_validator("emergency_phone")
    @classmethod
    def _valid_emergency_phone(cls, value: str | None) -> str | None:
        return None if value is None or not value.strip() else validate_emergency_phone(value)

    @model_validator(mode="after")
    def _valid_phone(self) -> "OnboardClinicRequest":
        if self.phone is not None and self.phone.strip():
            self.phone = validate_clinic_phone(self.phone, self.country_code)
        return self


@router.post("/onboard")
async def onboard_clinic(
    req: OnboardClinicRequest,
    identity: dict = Depends(get_verified_auth_identity),
    db: AsyncSession = Depends(get_db),
):
    user_id = identity["id"]
    existing_user = await db.get(User, user_id)
    if existing_user and existing_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already belongs to a clinic organization.",
        )

    email_lc = identity["email"].strip().lower()
    pending = (
        await db.execute(
            select(Organization.purge_after)
            .join(User, User.org_id == Organization.id)
            .where(
                User.email == email_lc,
                User.deleted_at.is_not(None),
                Organization.purge_after.is_not(None),
                Organization.purge_after > datetime.now(UTC),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "pending_deletion",
                "scheduled_purge_at": pending.isoformat(),
                "can_restore": True,
            },
        )

    DEFAULT_VOICE_BY_LANGUAGE = {
        "en": "flux-priya-en",
        "hi": "flux-anjali-hi",
        "mr": "flux-pooja-mr",
        "bn": "flux-afsana-bn",
        "ta": "flux-kavya-ta",
        "te": "flux-sravani-te",
        "kn": "flux-manjunath-kn",
        "gu": "flux-bhavna-gu",
    }
    primary_lang = (req.primary_language or "en").strip().lower()
    chosen_voice = (req.voice_id or "").strip() or DEFAULT_VOICE_BY_LANGUAGE.get(primary_lang, "flux-priya-en")
    greeting_text = (req.greeting or "").strip() or f"Hello! Welcome to {req.name.strip()}. How can I help you today?"
    voice_settings = {
        "ai_voice_name": chosen_voice,
        "ai_language_mode": "primary_fallback",
        "ai_greeting_prompt": greeting_text,
        "voice_configuration": {
            "language": primary_lang,
            "fallback_languages": ["en", "hi"]
            if primary_lang not in ("en", "hi")
            else (["hi"] if primary_lang == "en" else ["en"]),
            "routing_mode": "primary_fallback",
            "fallback_voice_id": "flux-priya-en",
            "greetings": {primary_lang: greeting_text},
        },
    }

    org_id = uuid4()
    org = Organization(
        id=org_id,
        name=req.name.strip(),
        phone=req.phone.strip() if req.phone else None,
        address=req.address.strip() if req.address else None,
        city=req.city.strip() if req.city else None,
        country_code=req.country_code.strip()[:2].upper(),
        emergency_phone=req.emergency_phone.strip() if req.emergency_phone else None,
        timezone=req.timezone.strip(),
        currency_code=req.currency_code.strip()[:3].upper(),
        slot_minutes=req.slot_minutes,
        weekly_hours=dict(DEFAULT_WEEKLY_HOURS),
        patients_per_slot=1,
        buffer_minutes=0,
        consultation_fee=req.consultation_fee,
        billing_catalog=[],
        voice_settings=voice_settings,
        specialty=(req.specialty.strip() if req.specialty else None),
        services_offered=(req.services_offered or []),
        intake_schema={
            "core": {
                "gender": "optional",
                "dob": "optional",
                "address": "optional",
                "blood_group": "optional",
            },
            "custom": [],
        },
    )
    db.add(org)
    await db.flush()

    full_name = req.full_name or identity.get("full_name") or identity["email"].split("@")[0]
    if existing_user:
        existing_user.org_id = org_id
        existing_user.role = "doctor"
        existing_user.full_name = full_name
        existing_user.is_active = True
        existing_user.deleted_at = None
        user_record = existing_user
    else:
        user_record = User(
            id=user_id,
            org_id=org_id,
            email=identity["email"].strip().lower(),
            full_name=full_name,
            role="doctor",
            is_active=True,
            is_platform_admin=False,
        )
        db.add(user_record)

    now = datetime.now(UTC)
    subscription = Subscription(
        org_id=org_id,
        plan="free",
        status="active",
        voice_minutes=15,
        voice_seconds_used=0,
        period_ends_at=now + timedelta(days=30),
    )
    db.add(subscription)

    await db.commit()

    try:
        from app.services.audio.voice_configuration import resolve_profile_speech_route
        from app.services.clinic.organization import _synthesize_and_publish_greeting

        route = resolve_profile_speech_route(chosen_voice, primary_lang).speech_route
        content_hash = route.cache_key(greeting_text)
        asyncio.create_task(
            _synthesize_and_publish_greeting(
                org_id=org_id,
                version=1,
                content_hash=content_hash,
                voice_id=route.voice_id,
                text=greeting_text,
                language=route.language,
            )
        )
    except Exception:
        pass

    return {
        "status": "success",
        "org_id": str(org_id),
        "org": {
            "id": str(org_id),
            "name": org.name,
        },
        "user": {
            "id": str(user_id),
            "email": user_record.email,
            "role": "doctor",
        },
    }


@router.get("/me")
async def get_me(
    identity: dict = Depends(get_verified_auth_identity),
    db: AsyncSession = Depends(get_db),
):
    user_id = identity["id"]
    user = await db.get(User, user_id)
    if not user:
        return {
            "user": {
                "id": str(user_id),
                "email": identity["email"],
                "full_name": identity.get("full_name"),
                "org_id": None,
                "role": None,
                "is_active": True,
                "is_platform_admin": False,
            },
            "org": None,
            "subscription": None,
        }

    if user.deleted_at is not None:
        org = await db.get(Organization, user.org_id) if user.org_id else None
        now = datetime.now(UTC)
        if org and org.purge_after and org.purge_after > now:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail={
                    "deleted": True,
                    "scheduled_purge_at": org.purge_after.isoformat(),
                    "can_restore": True,
                },
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deleted.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clinic access has been revoked. Please contact your clinic administrator.",
        )

    org = await db.get(Organization, user.org_id) if user.org_id else None
    subscription = await db.get(Subscription, user.org_id) if user.org_id else None
    role_val = str(getattr(user.role, "value", user.role)) if user.role else None
    is_receptionist = role_val == "receptionist"

    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "org_id": str(user.org_id) if user.org_id else None,
            "role": role_val,
            "is_active": user.is_active,
            "is_platform_admin": user.is_platform_admin,
        },
        "org": {
            "id": str(org.id),
            "name": org.name,
            "phone": org.phone,
            "address": org.address,
            "city": org.city,
            "country_code": org.country_code,
            "emergency_phone": org.emergency_phone,
            "timezone": org.timezone,
            "currency_code": org.currency_code,
            "inbound_voice_number": org.inbound_voice_number,
            **({} if is_receptionist else {"voice_settings": org.voice_settings or {}}),
            "slot_minutes": org.slot_minutes,
            "patients_per_slot": org.patients_per_slot,
            "buffer_minutes": org.buffer_minutes,
            "max_daily_patients": org.max_daily_patients,
            "consultation_fee": float(org.consultation_fee) if org.consultation_fee is not None else 0.0,
            **({} if is_receptionist else {"billing_catalog": org.billing_catalog or []}),
            "specialty": org.specialty,
            "services_offered": org.services_offered or [],
            "intake_schema": org.intake_schema or {},
        }
        if org
        else None,
        "subscription": {
            "org_id": str(subscription.org_id),
            "plan": subscription.plan,
            "status": subscription.status,
            "voice_minutes": subscription.voice_minutes,
            "voice_seconds_used": subscription.voice_seconds_used,
            "period_ends_at": subscription.period_ends_at.isoformat() if subscription.period_ends_at else None,
        }
        if subscription
        else None,
    }


class UpdateMeRequest(BaseModel):
    full_name: str

    @field_validator("full_name")
    @classmethod
    def _valid_full_name(cls, value: str) -> str:
        return validate_person_name(value)


@router.patch("/me")
async def update_me(
    req: UpdateMeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    current_user.full_name = req.full_name
    await db.commit()
    return {"id": str(current_user.id), "full_name": current_user.full_name}


@router.post("/logout")
async def logout(authorization: str | None = Header(None, alias="Authorization")):
    scheme, separator, token = (authorization or "").partition(" ")
    if separator == " " and scheme.lower() == "bearer" and token.strip():
        await revoke_auth_identity(token.strip())
    return {"status": "success"}


@router.post("/delete-account")
async def delete_account(
    identity: dict = Depends(get_verified_auth_identity),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, identity["id"])
    if not user or not user.org_id:
        raise HTTPException(status_code=404, detail="No clinic to delete.")
    role_value = getattr(user.role, "value", user.role)
    if role_value != "doctor":
        raise HTTPException(status_code=403, detail="Only the clinic doctor can delete the account.")

    org = await db.get(Organization, user.org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Clinic not found.")
    if org.deleted_at is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_scheduled",
                "scheduled_purge_at": org.purge_after.isoformat() if org.purge_after else None,
            },
        )

    now = datetime.now(UTC)
    purge_at = now + timedelta(days=GRACE_PERIOD_DAYS)

    org.deleted_at = now
    org.purge_after = purge_at

    await db.execute(update(User).where(User.org_id == org.id).values(deleted_at=now))

    sub = await db.get(Subscription, org.id)
    if sub:
        sub.status = "cancelled"

    await db.commit()

    try:
        await purge_org_audio(org.id)
    except Exception:
        pass

    return {
        "status": "scheduled",
        "scheduled_purge_at": purge_at.isoformat(),
        "grace_period_days": GRACE_PERIOD_DAYS,
    }


@router.post("/restore-account")
async def restore_account(
    identity: dict = Depends(get_verified_auth_identity),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, identity["id"])
    if not user or not user.org_id:
        raise HTTPException(status_code=404, detail="No clinic to restore.")
    if not user.is_active or (user.role != "doctor" and not user.is_platform_admin):
        raise HTTPException(status_code=403, detail="Only an active clinic administrator can restore this clinic.")

    org = await db.get(Organization, user.org_id)
    now = datetime.now(UTC)
    if not org or not org.purge_after or org.purge_after <= now:
        raise HTTPException(status_code=410, detail="This account can no longer be restored.")

    from app.services.account.deletion_sweep import restore_scheduled_org

    await restore_scheduled_org(db, org)
    await db.commit()

    return {"status": "restored", "org_id": str(org.id)}
