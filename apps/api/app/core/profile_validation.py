import re
import unicodedata

import phonenumbers
from phonenumbers import NumberParseException

CLINIC_NAME_MAX = 80
_NAME_PUNCTUATION = set(" &'.,-()/")
_EMERGENCY_RE = re.compile(r"^\+?\d{2,15}$")


def _is_name_char(ch: str) -> bool:
    return unicodedata.category(ch)[0] in {"L", "M", "N"}


def validate_clinic_name(value: str) -> str:
    name = re.sub(r"\s+", " ", value).strip()
    if len(name) < 2:
        raise ValueError("Clinic name must be at least 2 characters.")
    if len(name) > CLINIC_NAME_MAX:
        raise ValueError(f"Clinic name must be at most {CLINIC_NAME_MAX} characters.")
    if not _is_name_char(name[0]):
        raise ValueError("Clinic name must start with a letter or number.")
    if any(not (_is_name_char(ch) or ch in _NAME_PUNCTUATION) for ch in name):
        raise ValueError("Clinic name can only use letters, numbers, spaces and & ' . , - ( ) /")
    return name


def validate_emergency_phone(value: str) -> str:
    cleaned = value.strip()
    if not _EMERGENCY_RE.fullmatch(cleaned):
        raise ValueError("Emergency hotline must be 2-15 digits, optionally starting with +.")
    return cleaned


def validate_clinic_phone(value: str, country_code: str | None) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    if not re.fullmatch(r"\+?[\d\s\-()]+", cleaned):
        raise ValueError("Phone number can only contain digits, spaces, dashes, brackets and a leading +.")
    region = country_code.upper() if isinstance(country_code, str) and len(country_code) == 2 else None
    try:
        parsed = phonenumbers.parse(cleaned, region)
    except NumberParseException as exc:
        raise ValueError("Enter a valid phone number for the clinic's country.") from exc
    if not phonenumbers.is_valid_number(parsed):
        raise ValueError("Enter a valid phone number for the clinic's country.")
    if region and phonenumbers.region_code_for_number(parsed) != region:
        raise ValueError(f"Phone number does not belong to the selected country ({region}).")
    return cleaned


PERSON_NAME_MAX = 120
_PERSON_PUNCTUATION = set(" .'-")


def validate_person_name(value: str) -> str:
    name = re.sub(r"\s+", " ", value).strip()
    if len(name) < 2:
        raise ValueError("Name must be at least 2 characters.")
    if len(name) > PERSON_NAME_MAX:
        raise ValueError(f"Name must be at most {PERSON_NAME_MAX} characters.")
    if not _is_name_char(name[0]):
        raise ValueError("Name must start with a letter.")
    if any(not (unicodedata.category(ch)[0] in {"L", "M"} or ch in _PERSON_PUNCTUATION) for ch in name):
        raise ValueError("Name can only use letters, spaces and . ' -")
    return name
