import json
from pathlib import Path

_RESOURCE_PATH = Path(__file__).resolve().parent.parent.parent / "resources" / "emergency_numbers.json"

try:
    with open(_RESOURCE_PATH, encoding="utf-8") as _f:
        _EMERGENCY_TABLE = json.load(_f)
except Exception:
    _EMERGENCY_TABLE = {}


_DEPENDENCY_SOVEREIGN = {
    "AC": "GB",
    "AI": "GB",
    "BM": "GB",
    "FK": "GB",
    "GG": "GB",
    "GI": "GB",
    "GS": "GB",
    "IM": "GB",
    "IO": "GB",
    "JE": "GB",
    "KY": "GB",
    "MS": "GB",
    "PN": "GB",
    "SH": "GB",
    "TA": "GB",
    "TC": "GB",
    "VG": "GB",
    "AS": "US",
    "GU": "US",
    "MP": "US",
    "PR": "US",
    "UM": "US",
    "VI": "US",
    "BL": "FR",
    "GF": "FR",
    "GP": "FR",
    "MF": "FR",
    "MQ": "FR",
    "NC": "FR",
    "PF": "FR",
    "PM": "FR",
    "RE": "FR",
    "TF": "FR",
    "WF": "FR",
    "YT": "FR",
    "AW": "NL",
    "BQ": "NL",
    "CW": "NL",
    "SX": "NL",
    "FO": "DK",
    "GL": "DK",
    "AX": "FI",
    "BV": "NO",
    "SJ": "NO",
    "CC": "AU",
    "CX": "AU",
    "HM": "AU",
    "NF": "AU",
    "CK": "NZ",
    "NU": "NZ",
    "TK": "NZ",
    "EH": "MA",
    "VA": "IT",
}


def _table_lookup(code: str) -> str:
    entry = _EMERGENCY_TABLE.get(code)
    if entry and isinstance(entry, dict):
        number = entry.get("ambulance") or entry.get("police") or entry.get("fire")
        if number:
            return str(number)
    return ""


def resolve_emergency_phone(configured_phone: str | None, country_code: str | None) -> str:
    if configured_phone and str(configured_phone).strip():
        return str(configured_phone).strip()
    code = (country_code or "").strip().upper()
    direct = _table_lookup(code)
    if direct:
        return direct
    sovereign = _DEPENDENCY_SOVEREIGN.get(code)
    if sovereign:
        return _table_lookup(sovereign)
    return ""
