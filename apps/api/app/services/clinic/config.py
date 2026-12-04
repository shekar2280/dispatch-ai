from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.clinic_exception import ClinicException
from app.models.organization import Organization
from app.services.infra.redis_cache import redis_service
from app.services.voice.country_emergency import resolve_emergency_phone


async def get_cached_clinic_context(org_id: UUID, db: AsyncSession) -> dict[str, Any]:
    cached = await redis_service.get_clinic_config(str(org_id))
    if cached:
        return cached

    org_res = await db.execute(select(Organization).where(Organization.id == org_id))
    org_obj = org_res.scalar_one_or_none()
    if not org_obj:
        return {}

    tz_name = require_clinic_timezone(org_obj)
    today_date = datetime.now(ZoneInfo(tz_name)).date()

    closure_res = await db.execute(
        select(ClinicException).where(
            ClinicException.org_id == org_id,
            ClinicException.starts_on <= today_date,
            ClinicException.ends_on >= today_date,
        )
    )
    active_exception = closure_res.scalars().first()
    closure_notice = ""
    if active_exception:
        if active_exception.is_closed:
            closure_notice = f"Clinic is closed today: {active_exception.note or 'Holiday'}."
        else:
            closure_notice = f"Clinic is operating on special hours today: {active_exception.opens_at} to {active_exception.closes_at}."

    emergency_phone = resolve_emergency_phone(org_obj.emergency_phone, org_obj.country_code)

    config_data = {
        "org_id": str(org_obj.id),
        "name": org_obj.name,
        "city": org_obj.city,
        "address": org_obj.address,
        "phone": org_obj.phone,
        "timezone": tz_name,
        "currency_code": org_obj.currency_code,
        "slot_minutes": org_obj.slot_minutes,
        "patients_per_slot": org_obj.patients_per_slot,
        "buffer_minutes": org_obj.buffer_minutes,
        "max_daily_patients": org_obj.max_daily_patients,
        "consultation_fee": float(org_obj.consultation_fee) if org_obj.consultation_fee is not None else 0.0,
        "billing_catalog": org_obj.billing_catalog or [],
        "emergency_phone": emergency_phone,
        "voice_settings": org_obj.voice_settings or {},
        "closure_notice": closure_notice,
    }

    await redis_service.set_clinic_config(str(org_id), config_data, ttl=3600)
    return config_data
