import pytest
from pydantic import ValidationError

from app.api.v1.org.organization import OrgSettingsUpdate
from app.core.profile_validation import (
    validate_clinic_name,
    validate_clinic_phone,
    validate_emergency_phone,
)


@pytest.mark.parametrize(
    "name",
    ["City Care Clinic", "Dr. Rao's Clinic & Lab (Main)", "श्री क्लिनिक", "Clinic 24/7"],
)
def test_clinic_name_accepts_real_names(name):
    assert validate_clinic_name(name) == name


@pytest.mark.parametrize("name", ["", "A", "-Clinic", "<script>", "Clinic; DROP", "Care 😀 Clinic", "x" * 81])
def test_clinic_name_rejects_invalid(name):
    with pytest.raises(ValueError):
        validate_clinic_name(name)


def test_clinic_name_collapses_whitespace():
    assert validate_clinic_name("  City   Care  ") == "City Care"


@pytest.mark.parametrize(
    ("phone", "country"),
    [("+91 9876543210", "IN"), ("9876543210", "IN"), ("+1 212 555 0199", "US"), ("+12125550199", None)],
)
def test_clinic_phone_accepts_valid(phone, country):
    assert validate_clinic_phone(phone, country) == phone.strip()


@pytest.mark.parametrize(
    ("phone", "country"),
    [("+91 12345", "IN"), ("98765abc43210", "IN"), ("+1 212 555 0199", "IN"), ("9876543210", "US")],
)
def test_clinic_phone_rejects_invalid(phone, country):
    with pytest.raises(ValueError):
        validate_clinic_phone(phone, country)


def test_clinic_phone_allows_empty():
    assert validate_clinic_phone("  ", "IN") == ""


@pytest.mark.parametrize("value", ["102", "911", "112", "+44999"])
def test_emergency_phone_accepts_short_codes(value):
    assert validate_emergency_phone(value) == value


@pytest.mark.parametrize("value", ["1", "", "10-2", "call 911", "1" * 16])
def test_emergency_phone_rejects_invalid(value):
    with pytest.raises(ValueError):
        validate_emergency_phone(value)


def test_settings_update_rejects_bad_name():
    with pytest.raises(ValidationError):
        OrgSettingsUpdate(name="<b>Clinic</b>")


def test_settings_update_normalizes_name():
    assert OrgSettingsUpdate(name="  Apex   Clinic ").name == "Apex Clinic"


@pytest.mark.parametrize("name", ["Dr. Priya Patel", "Rohan O'Neil", "श्रीनिवास राव", "Anne-Marie"])
def test_person_name_accepts_real_names(name):
    from app.core.profile_validation import validate_person_name

    assert validate_person_name(name) == name


@pytest.mark.parametrize("name", ["", "A", "Dr <b>", "R2D2", "x" * 121])
def test_person_name_rejects_invalid(name):
    from app.core.profile_validation import validate_person_name

    with pytest.raises(ValueError):
        validate_person_name(name)
