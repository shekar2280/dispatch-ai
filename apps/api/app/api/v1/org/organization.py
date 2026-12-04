import hashlib
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.core.database import get_db
from app.core.profile_validation import validate_clinic_name, validate_emergency_phone
from app.core.security import (
    get_current_tenant_org,
    get_current_user,
    get_verified_auth_identity,
    require_clinic_administrator,
)
from app.models.user import User
from app.schemas.clinic_hours import (
    ClinicExceptionCreate,
    ClinicExceptionResponse,
    ClinicExceptionUpdate,
    ClinicHoursUpdateRequest,
)
from app.services.clinic.organization import (
    create_clinic_exception,
    delete_clinic_exception,
    get_organization_by_id,
    get_weekly_hours,
    list_clinic_exceptions,
    replace_weekly_hours,
    update_clinic_exception,
    update_organization_settings,
)

router = APIRouter()


class OrgSettingsUpdate(BaseModel):
    name: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    country_code: str | None = Field(None, min_length=2, max_length=2)
    emergency_phone: str | None = None
    timezone: str | None = None
    currency_code: str | None = Field(None, min_length=3, max_length=3)
    slot_minutes: int | None = Field(None, gt=0)
    patients_per_slot: int | None = Field(None, gt=0)
    buffer_minutes: int | None = Field(None, ge=0)
    max_daily_patients: int | None = Field(None, gt=0)
    consultation_fee: float | None = Field(None, ge=0.0)
    billing_catalog: list[dict[str, Any]] | None = None
    voice_settings: dict[str, Any] | None = None
    specialty: str | None = Field(None, max_length=80)
    services_offered: list[dict[str, Any]] | None = None
    intake_schema: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def _valid_name(cls, value: str | None) -> str | None:
        return None if value is None else validate_clinic_name(value)

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Timezone cannot be empty.")
        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {cleaned}") from exc
        return cleaned

    @field_validator("emergency_phone")
    @classmethod
    def _valid_emergency_phone(cls, value: str | None) -> str | None:
        return None if value is None else validate_emergency_phone(value)


OrgConfigUpdate = OrgSettingsUpdate


class VoicePreviewRequest(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    voice_id: str | None = "aura-asteria-en"
    language: str | None = "en"
    is_sample: bool = False


async def preview_voice_greeting(
    req: VoicePreviewRequest,
    org_id: UUID | None = None,
    db: AsyncSession | None = None,
) -> Response:
    from app.services.audio.tts import clean_speech_text_for_tts, generate_voice_speech, resolve_voice
    from app.services.infra.redis_cache import distributed_redis
    from app.services.infra.storage import (
        download_audio_bytes_from_supabase,
        upload_global_prompt_bytes_to_supabase,
    )

    voice = resolve_voice(req.voice_id)
    lang = req.language or "en"
    clean_text = clean_speech_text_for_tts(req.text)
    cached_audio = await distributed_redis.get_tts_preview(lang, voice, clean_text)
    if cached_audio:
        return Response(content=cached_audio, media_type="audio/mpeg")

    if req.is_sample:
        digest = hashlib.sha256(f"{lang}:{voice}:{clean_text}".encode()).hexdigest()[:16]
        sample_key = f"{lang}/{voice}_{digest}.mp3"
        storage_path = f"emergency-audio/global-prompts/persona-samples/{sample_key}"
        stored_audio = await download_audio_bytes_from_supabase(storage_path)
        if stored_audio:
            await distributed_redis.set_tts_preview(lang, voice, clean_text, stored_audio, ttl=1800)
            return Response(content=stored_audio, media_type="audio/mpeg")
        audio = await generate_voice_speech(req.text, voice_id=voice, language=lang, reserve_preview=False)
        await upload_global_prompt_bytes_to_supabase("persona-samples", sample_key, audio)
        return Response(content=audio, media_type="audio/mpeg")

    if org_id and db is not None:
        org = await get_organization_by_id(db, org_id)
        tz_str = require_clinic_timezone(org)
        today_str = datetime.now(ZoneInfo(tz_str)).date().isoformat()
        allowed, _ = await distributed_redis.consume_preview_quota(str(org_id), today_str, limit=20)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Daily preview limit (20/day) reached. Resets at midnight.",
            )

    audio = await generate_voice_speech(req.text, voice_id=voice, language=lang)
    await distributed_redis.set_tts_preview(lang, voice, clean_text, audio, ttl=1800)
    return Response(content=audio, media_type="audio/mpeg")


@router.post("/voice/preview")
async def preview_voice_greeting_endpoint(
    req: VoicePreviewRequest,
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
) -> Response:
    return await preview_voice_greeting(req, org_id=org_id, db=db)


@router.get("/speech-capabilities")
async def get_speech_capabilities(
    response: Response,
    _: dict = Depends(get_verified_auth_identity),
) -> dict:
    from app.services.audio.tts import SUPPORTED_VOICE_CATALOG
    from app.services.audio.voice_configuration import (
        FALLBACK_LANGUAGES,
        GREETING_TEMPLATE_VERSION,
        LANGUAGES,
        PRIMARY_LANGUAGE_OPTIONS,
    )

    languages = [
        {
            "id": code,
            "name": info["name"],
            "native_name": info["native_name"],
            "greeting": info["greeting"],
            "greeting_presets": info.get("greeting_presets", []),
        }
        for code, info in LANGUAGES.items()
        if code in PRIMARY_LANGUAGE_OPTIONS
    ]

    voices = [
        {
            "id": voice["id"],
            "name": voice["name"],
            "gender": voice.get("gender", "female"),
            "accent": voice.get("accent", ""),
            "description": voice.get("description", ""),
            "languages": voice.get("languages", ["en"]),
            "available": True,
            "sample_phrase": voice.get("sample_phrase"),
        }
        for voice in SUPPORTED_VOICE_CATALOG
    ]

    response.headers["Cache-Control"] = "private, max-age=3600"
    return {
        "languages": languages,
        "voices": voices,
        "fallback_options": list(FALLBACK_LANGUAGES),
        "greeting_template_version": GREETING_TEMPLATE_VERSION,
    }


def _serialize_org(org, *, is_receptionist: bool = False) -> dict:
    data = {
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
        "slot_minutes": org.slot_minutes,
        "patients_per_slot": org.patients_per_slot,
        "buffer_minutes": org.buffer_minutes,
        "max_daily_patients": org.max_daily_patients,
        "consultation_fee": float(org.consultation_fee) if org.consultation_fee is not None else 0.0,
        "specialty": org.specialty,
        "services_offered": org.services_offered or [],
        "intake_schema": org.intake_schema or {},
        "created_at": org.created_at.isoformat() if org.created_at else None,
    }
    if not is_receptionist:
        data["voice_settings"] = org.voice_settings or {}
        data["billing_catalog"] = org.billing_catalog or []
    return data


def _is_receptionist(user: User) -> bool:
    role_val = str(getattr(user.role, "value", user.role)) if user.role else None
    return role_val == "receptionist"


@router.get("/{target_org_id}")
@router.get("/me")
async def get_my_organization(
    target_org_id: UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not associated with a clinic organization.",
        )
    resolved_id = target_org_id or current_user.org_id
    if target_org_id and target_org_id != current_user.org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden: Cross-tenant access denied")
    org = await get_organization_by_id(db, resolved_id)
    return _serialize_org(org, is_receptionist=_is_receptionist(current_user))


@router.patch("/me")
async def update_my_organization(
    req: OrgSettingsUpdate,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    payload = req.model_dump(exclude_unset=True)
    org = await update_organization_settings(db, org_id, payload)
    return _serialize_org(org)


@router.get("/me/hours")
async def get_organization_hours(
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    from app.services.clinic.weekly_hours import weekly_hours_to_rows

    return weekly_hours_to_rows(await get_weekly_hours(db, org_id))


@router.put("/me/hours")
async def put_organization_hours(
    req: ClinicHoursUpdateRequest,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    from app.services.clinic.weekly_hours import weekly_hours_to_rows

    return weekly_hours_to_rows(await replace_weekly_hours(db, org_id, req.hours))


@router.get("/me/exceptions", response_model=list[ClinicExceptionResponse])
async def get_organization_exceptions(
    org_id: UUID = Depends(get_current_tenant_org),
    db: AsyncSession = Depends(get_db),
):
    rows = await list_clinic_exceptions(db, org_id)
    return [
        ClinicExceptionResponse(
            id=r.id,
            org_id=r.org_id,
            starts_on=r.starts_on,
            ends_on=r.ends_on,
            is_closed=r.is_closed,
            opens_at=r.opens_at,
            closes_at=r.closes_at,
            note=r.note,
        )
        for r in rows
    ]


@router.post("/me/exceptions", response_model=ClinicExceptionResponse, status_code=status.HTTP_201_CREATED)
async def post_organization_exception(
    req: ClinicExceptionCreate,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    r = await create_clinic_exception(db, org_id, req)
    return ClinicExceptionResponse(
        id=r.id,
        org_id=r.org_id,
        starts_on=r.starts_on,
        ends_on=r.ends_on,
        is_closed=r.is_closed,
        opens_at=r.opens_at,
        closes_at=r.closes_at,
        note=r.note,
    )


@router.patch("/me/exceptions/{exception_id}", response_model=ClinicExceptionResponse)
async def patch_organization_exception(
    exception_id: UUID,
    req: ClinicExceptionUpdate,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    r = await update_clinic_exception(db, org_id, exception_id, req)
    return ClinicExceptionResponse(
        id=r.id,
        org_id=r.org_id,
        starts_on=r.starts_on,
        ends_on=r.ends_on,
        is_closed=r.is_closed,
        opens_at=r.opens_at,
        closes_at=r.closes_at,
        note=r.note,
    )


@router.delete("/me/exceptions/{exception_id}")
async def delete_organization_exception(
    exception_id: UUID,
    org_id: UUID = Depends(require_clinic_administrator),
    db: AsyncSession = Depends(get_db),
):
    await delete_clinic_exception(db, org_id, exception_id)
    return {"status": "success", "id": str(exception_id)}
