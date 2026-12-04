import logging
import re
import time as _time
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clinic_config import require_clinic_timezone
from app.models.appointment import Appointment
from app.models.call import Call
from app.models.organization import Organization
from app.models.patient import Patient
from app.services.appointments.booking import book_voice_appointment
from app.services.appointments.encounter import (
    cancel_clinic_appointment,
    reschedule_clinic_appointment,
)
from app.services.appointments.schedule import (
    get_open_windows,
    get_slots,
    is_open_now,
)
from app.services.patients.patient import canonical_phone, patient_phone_forms

logger = logging.getLogger(__name__)

_OP_CACHE_TTL_SECONDS = 600
_OP_CACHE_MAX_ENTRIES = 2048
_operation_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _op_cache_get(key: str) -> dict[str, Any] | None:
    entry = _operation_cache.get(key)
    if not entry:
        return None
    stamped_at, payload = entry
    if _time.monotonic() - stamped_at > _OP_CACHE_TTL_SECONDS:
        _operation_cache.pop(key, None)
        return None
    return payload


def _op_cache_put(key: str, payload: dict[str, Any]) -> None:
    if len(_operation_cache) >= _OP_CACHE_MAX_ENTRIES:
        oldest = min(_operation_cache.items(), key=lambda kv: kv[1][0])[0]
        _operation_cache.pop(oldest, None)
    _operation_cache[key] = (_time.monotonic(), payload)


CLINIC_TOOLS = {
    "verify_patient_identity",
    "search_doctor_slots",
    "confirm_appointment_booking",
    "reschedule_appointment",
    "cancel_appointment",
    "check_doctor_live_status",
    "lookup_clinic_faq",
    "transfer_to_human_operator",
    "find_existing_appointments",
}


def _normalize_doc_name(name: str) -> str:
    cleaned = re.sub(r"(?i)^(dr\.|dr|doctor)\s+", "", name.strip())
    return re.sub(r"\s+", " ", cleaned).strip().lower()


async def _select_doctor(
    db: Any,
    org_id: UUID,
    doctor_id: UUID | None = None,
    doctor_name: str | None = None,
) -> Any | None:
    from app.models.user import User

    if doctor_id:
        doctor = await db.get(User, doctor_id)
        if doctor is None or doctor.org_id != org_id or doctor.role != "doctor" or not doctor.is_active:
            return None
        return doctor

    if not doctor_name:
        return None

    norm_target = _normalize_doc_name(doctor_name)
    res = await db.execute(
        select(User).where(
            User.org_id == org_id,
            User.role == "doctor",
            User.is_active == True,  # noqa: E712 (SQLAlchemy column compare)
        )
    )
    doctors = res.scalars().all()
    matches = [d for d in doctors if _normalize_doc_name(getattr(d, "full_name", "")) == norm_target]
    if len(matches) == 1:
        return matches[0]
    return None


def parse_time_str(time_str: str) -> time | None:
    cleaned = str(time_str or "").strip().upper()
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p", "%H%M"):
        try:
            return datetime.strptime(cleaned, fmt).time()
        except ValueError:
            pass
    from app.services.voice.workflow.router import _extract_time_tuple

    parsed = _extract_time_tuple(str(time_str or ""))
    if parsed and 0 <= parsed[0] <= 23 and 0 <= parsed[1] <= 59:
        return time(parsed[0], parsed[1])
    return None


def _format_spoken_date(target_d: date, tz_name: str) -> str:
    today_d = datetime.now(ZoneInfo(tz_name)).date()
    diff = (target_d - today_d).days
    if diff == 0:
        return "today"
    if diff == 1:
        return "tomorrow"
    if 1 < diff < 7:
        return target_d.strftime("%A")
    return target_d.strftime("%A, %B %d")


MAX_BOOKING_HORIZON_DAYS = 90


def _clinic_local_today(org: Organization) -> date:
    return datetime.now(ZoneInfo(require_clinic_timezone(org))).date()


async def dispatch_clinic_tool(
    tool_name: str,
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    clean_phone: str | None = None,
    call_session_id: UUID | None = None,
) -> dict[str, Any]:
    if tool_name not in CLINIC_TOOLS:
        return {"error": f"Tool '{tool_name}' is not available."}

    org_obj = await db.get(Organization, org_id)
    if not org_obj:
        return {"status": "unavailable", "message": "Clinic configuration is unavailable."}

    if tool_name == "verify_patient_identity":
        return await _verify_patient(arguments, db, org_id, org_obj, clean_phone, call_session_id)
    if tool_name == "search_doctor_slots":
        return await _search_slots(arguments, db, org_obj, call_session_id)
    if tool_name == "confirm_appointment_booking":
        return await _confirm_booking(arguments, db, org_id, org_obj, clean_phone, call_session_id)
    if tool_name == "reschedule_appointment":
        return await _reschedule(arguments, db, org_id, org_obj, clean_phone, call_session_id)
    if tool_name == "cancel_appointment":
        return await _cancel(arguments, db, org_id, org_obj, clean_phone, call_session_id)
    if tool_name == "check_doctor_live_status":
        return await _check_doctor_status(db, org_id, org_obj)
    if tool_name == "lookup_clinic_faq":
        return await _lookup_faq(arguments, db, org_id, org_obj)
    if tool_name == "transfer_to_human_operator":
        return await _transfer_to_human(db, org_obj, call_session_id)
    if tool_name == "find_existing_appointments":
        return await _find_existing_appointments(arguments, db, org_id, org_obj, clean_phone, call_session_id)

    return {"error": "Unhandled clinic tool."}


async def _find_existing_appointments(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    org_obj: Organization,
    clean_phone: str | None,
    call_session_id: UUID | None,
) -> dict[str, Any]:
    first_name = str(arguments.get("first_name") or "").strip()
    last_name = str(arguments.get("last_name") or "").strip()
    if not clean_phone or not first_name or not last_name:
        return {"status": "none"}
    patient, ambiguous = await _find_named_patient(
        db,
        org_id,
        clean_phone,
        first_name,
        last_name,
        getattr(org_obj, "country_code", None),
    )
    if ambiguous or patient is None:
        return {"status": "none"}
    now_utc = datetime.now(UTC)
    res = await db.execute(
        select(Appointment)
        .where(
            Appointment.org_id == org_id,
            Appointment.patient_id == patient.id,
            Appointment.status == "booked",
            Appointment.scheduled_at >= now_utc,
        )
        .order_by(Appointment.scheduled_at.asc())
    )
    rows = list(res.scalars().all())
    if not rows:
        return {"status": "none"}
    tz = ZoneInfo(require_clinic_timezone(org_obj))
    next_appt = rows[0]
    local_dt = next_appt.scheduled_at.astimezone(tz)
    return {
        "status": "found",
        "patient_id": str(patient.id),
        "patient_name": patient.full_name,
        "appointment_id": str(next_appt.id),
        "slot_date": local_dt.date().isoformat(),
        "slot_time": local_dt.strftime("%I:%M %p").lstrip("0"),
        "more_count": len(rows) - 1,
    }


async def _find_named_patient(
    db: AsyncSession,
    org_id: UUID,
    phone: str,
    first_name: str,
    last_name: str,
    country_code: str | None = None,
    allow_close: bool = True,
) -> tuple[Patient | None, bool]:
    phone_forms = patient_phone_forms(phone, country_code)
    full = f"{first_name} {last_name}".strip().casefold()
    res = await db.execute(
        select(Patient).where(
            Patient.org_id == org_id,
            Patient.phone.in_(phone_forms),
        )
    )
    candidates = list(res.scalars().all())
    matches = [p for p in candidates if (p.full_name or "").strip().casefold() == full]
    if len(matches) == 1:
        return matches[0], False
    if len(matches) > 1:
        return None, True
    if not full:
        return None, False
    from app.services.voice.workflow.names import phonetic_name_key as _phonetic_name_key

    phonetic_target = _phonetic_name_key(full)
    if not phonetic_target:
        return None, False
    phonetic_matches = [p for p in candidates if _phonetic_name_key(p.full_name or "") == phonetic_target]
    if len(phonetic_matches) == 1:
        return phonetic_matches[0], False
    if len(phonetic_matches) > 1:
        return None, True
    if not allow_close:
        return None, False
    fk = _phonetic_name_key(first_name)
    lk = _phonetic_name_key(last_name)
    if not fk or not lk:
        return None, False
    close_matches = []
    for p in candidates:
        cparts = (p.full_name or "").strip().split(" ", 1)
        cf = _phonetic_name_key(cparts[0]) if cparts else ""
        cl = _phonetic_name_key(cparts[1]) if len(cparts) > 1 else ""
        if (cf == fk and _close_name_part(lk, cl, 0.60)) or (cl == lk and _close_name_part(fk, cf, 0.85)):
            close_matches.append(p)
    if len(close_matches) == 1:
        return close_matches[0], False
    if len(close_matches) > 1:
        return None, True
    return None, False


def _close_name_part(spoken: str, stored: str, threshold: float) -> bool:
    from difflib import SequenceMatcher

    return bool(
        spoken and stored and spoken[0] == stored[0] and SequenceMatcher(None, spoken, stored).ratio() >= threshold
    )


async def _load_active_appointments(
    db: AsyncSession,
    org_id: UUID,
    patient_id: UUID,
) -> list[dict[str, Any]]:
    res = await db.execute(
        select(Appointment)
        .where(
            Appointment.org_id == org_id,
            Appointment.patient_id == patient_id,
            Appointment.status == "booked",
        )
        .order_by(Appointment.scheduled_at.asc())
    )
    items = list(res.scalars().all())
    return [
        {
            "appointment_id": str(a.id),
            "scheduled_at": a.scheduled_at.isoformat() if getattr(a, "scheduled_at", None) else None,
            "status": a.status,
        }
        for a in items
    ]


async def _resolve_target_appointment(
    db: AsyncSession,
    org_id: UUID,
    appt_id_str: str,
    call_session_id: UUID | None,
    clean_phone: str | None,
) -> tuple[Appointment | None, dict[str, Any] | None]:
    if not appt_id_str:
        if not call_session_id:
            return None, {
                "status": "verification_required",
                "message": "Verify the patient for this appointment first. A shared phone number is not sufficient.",
            }
        call = await db.scalar(select(Call).where(Call.id == call_session_id, Call.org_id == org_id))
        patient_id = getattr(call, "patient_id", None) if call else None
        if not patient_id:
            return None, {
                "status": "verification_required",
                "message": "Verify the patient for this appointment first. A shared phone number is not sufficient.",
            }
        active = await _load_active_appointments(db, org_id, patient_id)
        if not active:
            return None, {"status": "error", "message": "No upcoming booked appointment found for this patient."}
        if len(active) > 1:
            return None, {
                "status": "clarification_required",
                "message": "Multiple upcoming appointments found. Please specify which appointment to update.",
                "active_appointments": active,
            }
        appt_id_str = active[0]["appointment_id"]

    try:
        appt_id = UUID(appt_id_str)
    except Exception:
        return None, {"status": "error", "message": "Invalid appointment ID."}

    res = await db.execute(select(Appointment).where(Appointment.id == appt_id, Appointment.org_id == org_id))
    appt = res.scalar_one_or_none()
    if not appt:
        return None, {"status": "error", "message": f"Appointment {appt_id_str} not found in clinic records."}

    if not await _call_has_verified_patient(db, org_id, call_session_id, appt.patient_id, clean_phone):
        return None, {
            "status": "verification_required",
            "message": "Verify the patient for this appointment first. A shared phone number is not sufficient.",
        }

    return appt, None


async def _call_has_verified_patient(
    db: AsyncSession,
    org_id: UUID,
    call_session_id: UUID | None,
    patient_id: UUID,
    caller_phone: str | None,
) -> bool:
    if not call_session_id:
        return False
    call = await db.scalar(select(Call).where(Call.id == call_session_id))
    return bool(
        call
        and getattr(call, "patient_id", None) == patient_id
        and canonical_phone(getattr(call, "caller_phone", None)) == canonical_phone(caller_phone)
    )


async def _verify_patient(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    *args,
    **kwargs,
) -> dict[str, Any]:
    org_obj = kwargs.get("org_obj")
    clean_phone = kwargs.get("clean_phone")
    call_session_id = kwargs.get("call_session_id")
    if len(args) == 1:
        if isinstance(args[0], str) or args[0] is None:
            clean_phone = args[0]
        else:
            org_obj = args[0]
    elif len(args) == 2:
        org_obj = args[0]
        clean_phone = args[1]
    elif len(args) >= 3:
        org_obj = args[0]
        clean_phone = args[1]
        call_session_id = args[2]

    country_code = getattr(org_obj, "country_code", None)
    first_name = str(arguments.get("first_name") or "").strip()
    last_name = str(arguments.get("last_name") or "").strip()
    full_name = f"{first_name} {last_name}".strip()
    phone = clean_phone or str(arguments.get("phone") or "").strip()
    target_phone = canonical_phone(phone, country_code)
    if not target_phone:
        return {
            "verified": False,
            "message": "A valid phone number is required to verify your profile.",
        }

    patient, ambiguous = await _find_named_patient(db, org_id, phone, first_name, last_name, country_code)
    if ambiguous:
        return {
            "verified": False,
            "message": "More than one profile matches. Please contact reception.",
        }

    if not patient:
        return {
            "verified": False,
            "message": "No matching patient profile found for that name and phone number.",
        }

    if patient:
        dob_val = arguments.get("dob")
        if dob_val and getattr(patient, "dob", None):
            try:
                provided_dob = date.fromisoformat(str(dob_val))
                if provided_dob != patient.dob:
                    return {
                        "verified": False,
                        "message": "The date of birth provided does not match our records.",
                    }
            except Exception:
                pass

        if call_session_id:
            call = await db.scalar(select(Call).where(Call.id == call_session_id))
            if call:
                call.patient_id = patient.id
                await db.commit()

        active_appointments = await _load_active_appointments(db, org_id, patient.id)
        return {
            "verified": True,
            "patient_id": str(patient.id),
            "patient_name": patient.full_name,
            "active_appointments": active_appointments,
        }

    return {
        "verified": True,
        "patient_id": None,
        "patient_name": full_name or "New Patient",
    }


async def _search_slots(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_obj: Organization,
    call_session_id: UUID | None = None,
) -> dict[str, Any]:
    target_date_str = str(arguments.get("target_date") or "").strip()
    try:
        req_date = date.fromisoformat(target_date_str)
    except Exception:
        return {"available": False, "reason": "INVALID_DATE", "message": "Which day would you like to come?"}

    today_local = _clinic_local_today(org_obj)
    if req_date < today_local:
        return {
            "available": False,
            "reason": "PAST_DATE",
            "message": "That date has already passed. Which upcoming day would you like?",
        }
    if req_date > today_local + timedelta(days=MAX_BOOKING_HORIZON_DAYS):
        return {
            "available": False,
            "reason": "BEYOND_HORIZON",
            "message": f"Appointments can only be booked up to {MAX_BOOKING_HORIZON_DAYS} days in advance.",
        }

    preferred_doctor = str(arguments.get("preferred_doctor_name") or "").strip() or None
    doctor = None
    doctor_id: UUID | None = None
    if preferred_doctor:
        doctor = await _select_doctor(db, org_obj.id, doctor_name=preferred_doctor)
        if doctor:
            doctor_id = getattr(doctor, "id", None)

    from app.services.infra.redis_cache import distributed_redis

    org_id_str = str(org_obj.id)
    doctor_id_str = str(doctor_id) if doctor_id else None
    slots_payload = await get_slots(db, org_obj, req_date, doctor_id=doctor_id)

    spoken_date = _format_spoken_date(req_date, require_clinic_timezone(org_obj))

    if not isinstance(slots_payload, dict):
        return {
            "available": False,
            "reason": "NO_SLOTS",
            "message": f"No available slots on {spoken_date}.",
        }

    if not slots_payload.get("is_open", False):
        return {
            "available": False,
            "reason": "CLOSED",
            "message": slots_payload.get("reason") or f"The clinic is closed on {spoken_date}.",
        }

    slot_list = [s for s in slots_payload.get("slots", []) if s.get("available")]
    if slot_list:
        call_id_str = str(call_session_id) if call_session_id else None
        slot_isos = [s.get("scheduled_at") for s in slot_list if s.get("scheduled_at")]
        blocked = await distributed_redis.filter_offered_elsewhere(org_id_str, slot_isos, call_id_str, doctor_id_str)
        slot_list = [s for s in slot_list if s.get("scheduled_at") not in blocked]

    if not slot_list:
        return {
            "available": False,
            "reason": "NO_SLOTS",
            "message": f"No available slots on {spoken_date}.",
        }

    from app.services.voice.workflow.spoken import free_ranges, nearest_slots

    offered = nearest_slots(slot_list, str(arguments.get("target_time") or "").strip() or None, 8)
    ranges = free_ranges(slot_list)
    if call_session_id:
        call_id_str = str(call_session_id)
        for s in offered[:3]:
            iso = s.get("scheduled_at")
            if iso:
                await distributed_redis.acquire_slot_offer(org_id_str, iso, call_id_str, doctor_id_str, ttl=45)

    response = {
        "available": True,
        "target_date": target_date_str,
        "slots": offered,
        "free_ranges": ranges,
        "spoken_date": spoken_date,
    }
    if doctor_id:
        response["doctor_id"] = str(doctor_id)
        response["doctor_name"] = getattr(doctor, "full_name", preferred_doctor)
    return response


async def _confirm_booking(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    org_obj: Organization | None = None,
    clean_phone: str | None = None,
    call_session_id: UUID | None = None,
) -> dict[str, Any]:
    op_key = str(arguments.get("operation_key") or "").strip()
    if op_key:
        cached = _op_cache_get(op_key)
        if cached is not None:
            return cached

    first_name = str(arguments.get("first_name") or "").strip()
    last_name = str(arguments.get("last_name") or "").strip()
    full_name = f"{first_name} {last_name}".strip()
    if not full_name:
        return {
            "status": "validation_error",
            "message": "Patient first name and last name are required.",
        }

    slot_date_str = str(arguments.get("slot_date") or "").strip()
    slot_time_str = str(arguments.get("slot_time") or "").strip()
    try:
        s_date = date.fromisoformat(slot_date_str)
    except Exception:
        return {"status": "validation_error", "message": "Please provide a valid date."}

    parsed_time = parse_time_str(slot_time_str)
    if not parsed_time:
        return {"status": "validation_error", "message": "Please provide a valid time."}

    try:
        tz = ZoneInfo(require_clinic_timezone(org_obj))
    except HTTPException as exc:
        logger.error("Voice booking blocked: %s org=%s", exc.detail, org_id)
        return {"status": "error", "message": str(exc.detail)}

    localized_dt = datetime.combine(s_date, parsed_time).replace(tzinfo=tz)
    scheduled_at = localized_dt.astimezone(UTC)

    if scheduled_at <= datetime.now(UTC):
        return {
            "status": "validation_error",
            "message": "That slot is in the past. Please choose an upcoming time.",
        }
    horizon_anchor = _clinic_local_today(org_obj)
    if s_date > horizon_anchor + timedelta(days=MAX_BOOKING_HORIZON_DAYS):
        return {
            "status": "validation_error",
            "message": f"Appointments can only be booked up to {MAX_BOOKING_HORIZON_DAYS} days in advance.",
        }

    target_phone = clean_phone or str(arguments.get("phone") or "").strip()
    if not target_phone:
        return {"status": "validation_error", "message": "A caller phone number is required."}

    doctor_name = str(arguments.get("doctor_name") or "").strip() or None
    resolved_doctor_id: UUID | None = None
    if doctor_name and org_obj is not None:
        doctor = await _select_doctor(db, org_obj.id, doctor_name=doctor_name)
        if doctor:
            resolved_doctor_id = getattr(doctor, "id", None)
    if resolved_doctor_id is None and org_obj is not None:
        from app.models.user import User

        docs_res = await db.execute(
            select(User).where(
                User.org_id == org_obj.id,
                User.role == "doctor",
                User.is_active.is_(True),
            )
        )
        docs = list(docs_res.scalars().all())
        if len(docs) == 1:
            resolved_doctor_id = getattr(docs[0], "id", None)

    try:
        known_patient, _ambiguous = await _find_named_patient(
            db,
            org_id,
            target_phone,
            first_name,
            last_name,
            getattr(org_obj, "country_code", None),
            allow_close=False,
        )
    except Exception:
        logger.warning("Known-patient spelling lookup failed org=%s", org_id, exc_info=True)
        known_patient = None
    if isinstance(known_patient, Patient) and (known_patient.full_name or "").strip():
        full_name = " ".join(known_patient.full_name.split())

    chief_complaint_raw = str(arguments.get("chief_complaint") or "").strip() or None
    raw_custom = arguments.get("custom_fields")
    custom_fields_val = raw_custom if isinstance(raw_custom, dict) else None
    try:
        appointment = await book_voice_appointment(
            db=db,
            org_id=org_id,
            caller_phone=target_phone,
            patient_name=full_name,
            scheduled_at=scheduled_at,
            call_id=call_session_id,
            doctor_id=resolved_doctor_id,
            chief_complaint=chief_complaint_raw,
            custom_fields=custom_fields_val,
        )
    except Exception as exc:
        return {"status": "error", "message": str(exc)}

    spoken_date = _format_spoken_date(s_date, require_clinic_timezone(org_obj))
    response = {
        "status": "confirmed",
        "appointment_id": str(appointment.id),
        "patient_name": full_name,
        "date": slot_date_str,
        "time": slot_time_str,
        "spoken_date": spoken_date,
    }
    if resolved_doctor_id:
        response["doctor_id"] = str(resolved_doctor_id)
    if op_key:
        _op_cache_put(op_key, response)
    return response


async def _reschedule(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    *args,
    **kwargs,
) -> dict[str, Any]:
    org_obj = None
    clean_phone = kwargs.get("clean_phone")
    call_session_id = kwargs.get("call_session_id")
    if len(args) == 1:
        if isinstance(args[0], str) or args[0] is None:
            clean_phone = args[0]
        else:
            org_obj = args[0]
    elif len(args) == 2:
        org_obj = args[0]
        clean_phone = args[1]
    elif len(args) >= 3:
        org_obj = args[0]
        clean_phone = args[1]
        call_session_id = args[2]

    op_key = str(arguments.get("operation_key") or "").strip()
    if op_key:
        cached = _op_cache_get(op_key)
        if cached is not None:
            return cached

    appt_id_str = str(arguments.get("appointment_id") or "").strip()
    new_date_str = str(arguments.get("new_date") or "").strip()
    new_time_str = str(arguments.get("new_time") or "").strip()

    appt, err = await _resolve_target_appointment(db, org_id, appt_id_str, call_session_id, clean_phone)
    if err is not None:
        return err
    appt_id = appt.id

    try:
        new_date = date.fromisoformat(new_date_str)
        parsed_time = parse_time_str(new_time_str)
        if not parsed_time:
            return {"status": "error", "message": "Invalid time format."}
        tz = ZoneInfo(require_clinic_timezone(org_obj))
        new_scheduled_at = datetime.combine(new_date, parsed_time).replace(tzinfo=tz).astimezone(UTC)
        if new_scheduled_at <= datetime.now(UTC):
            return {"status": "error", "message": "The new slot is in the past. Please choose an upcoming time."}
        if new_date > _clinic_local_today(org_obj) + timedelta(days=MAX_BOOKING_HORIZON_DAYS):
            return {
                "status": "error",
                "message": f"Appointments can only be moved up to {MAX_BOOKING_HORIZON_DAYS} days ahead.",
            }
        await reschedule_clinic_appointment(db, org_id, appt_id, new_scheduled_at, actor_call_id=call_session_id)
        if call_session_id:
            call = await db.get(Call, call_session_id)
            if call and not getattr(call, "outcome", None):
                call.outcome = "reschedule"
                await db.commit()
        response = {"status": "success", "message": "Appointment rescheduled."}
        if op_key:
            _op_cache_put(op_key, response)
        return response
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


async def _cancel(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    *args,
    **kwargs,
) -> dict[str, Any]:
    clean_phone = kwargs.get("clean_phone")
    call_session_id = kwargs.get("call_session_id")
    if len(args) == 1:
        if isinstance(args[0], str) or args[0] is None:
            clean_phone = args[0]
    elif len(args) == 2:
        clean_phone = args[0]
        call_session_id = args[1]
    elif len(args) >= 3:
        clean_phone = args[1]
        call_session_id = args[2]

    op_key = str(arguments.get("operation_key") or "").strip()
    if op_key:
        cached = _op_cache_get(op_key)
        if cached is not None:
            return cached

    appt_id_str = str(arguments.get("appointment_id") or "").strip()
    reason = str(arguments.get("cancellation_reason") or "Patient request via voice")

    appt, err = await _resolve_target_appointment(db, org_id, appt_id_str, call_session_id, clean_phone)
    if err is not None:
        return err
    appt_id = appt.id

    try:
        await cancel_clinic_appointment(db, org_id, appt_id, reason, actor_call_id=call_session_id)
        if call_session_id:
            call = await db.get(Call, call_session_id)
            if call and not getattr(call, "outcome", None):
                call.outcome = "cancel"
                await db.commit()
        response = {"status": "cancelled", "message": "Appointment cancelled."}
        if op_key:
            _op_cache_put(op_key, response)
        return response
    except Exception as exc:
        logger.exception("Failed to cancel appointment: %s", exc)
        return {"status": "error", "message": str(exc)}


async def _check_doctor_status(
    db: AsyncSession,
    org_id: UUID,
    org_obj: Organization,
) -> dict[str, Any]:
    open_now = await is_open_now(db, org_obj)
    return {
        "status": "available" if open_now else "closed",
        "open_now": open_now,
    }


async def _lookup_faq(
    arguments: dict[str, Any],
    db: AsyncSession,
    org_id: UUID,
    org_obj: Organization,
) -> dict[str, Any]:
    query = str(arguments.get("query") or "").lower()

    if any(k in query for k in ("hour", "time", "open", "close", "timing")):
        try:
            today_d = datetime.now(ZoneInfo(require_clinic_timezone(org_obj))).date()
        except HTTPException:
            return {"answer": "Please contact reception for today's clinic hours."}
        windows = await get_open_windows(db, org_obj, today_d)
        if windows:
            hours_str = ", ".join(f"{w[0].strftime('%I:%M %p')} - {w[1].strftime('%I:%M %p')}" for w in windows)
            answer = f"Today's hours: {hours_str}."
        else:
            answer = "The clinic is closed today."
    elif any(k in query for k in ("location", "address", "where", "direction")):
        answer = org_obj.address or "Please contact the clinic directly for address details."
    elif any(k in query for k in ("phone", "contact", "number", "call")):
        answer = f"You can reach us at {org_obj.inbound_voice_number or 'our main line'}."
    elif any(k in query for k in ("fee", "cost", "charge", "price", "consult")):
        fee = org_obj.consultation_fee
        answer = (
            f"Our consultation fee is {fee}."
            if fee is not None
            else "Please contact the clinic for consultation fee details."
        )
    else:
        answer = "For further questions, our front desk team is happy to assist you."

    return {"answer": answer}


async def _transfer_to_human(
    db: AsyncSession,
    org_obj: Organization,
    call_session_id: UUID | None,
) -> dict[str, Any]:
    receptionist_user_id: UUID | None = None
    try:
        from app.models.user import User as _User

        res = await db.execute(
            select(_User).where(
                _User.org_id == org_obj.id,
                _User.role == "receptionist",
                _User.is_active == True,  # noqa: E712
            )
        )
        receptionist = res.scalars().first()
        if receptionist:
            receptionist_user_id = receptionist.id
    except Exception:
        receptionist_user_id = None

    if call_session_id:
        call = await db.get(Call, call_session_id)
        if call and call.org_id == org_obj.id:
            call.outcome = "transferred"
            call.transferred_at = datetime.now(UTC)
            if receptionist_user_id:
                call.transferred_to_user_id = receptionist_user_id
            await db.commit()

    return {
        "status": "transfer_initiated",
        "message": "Transferring you to a clinic representative.",
    }
