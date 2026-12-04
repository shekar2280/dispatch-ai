import re
from difflib import SequenceMatcher

PLACEHOLDER_NAME_TOKENS = frozenset(
    {
        "unknown",
        "caller",
        "patient",
        "customer",
        "user",
        "test",
        "testing",
        "none",
        "null",
        "nil",
        "sir",
        "madam",
        "maam",
        "mam",
        "me",
        "myself",
        "self",
        "name",
        "firstname",
        "lastname",
        "first",
        "last",
        "someone",
        "somebody",
        "anonymous",
        "guest",
        "mr",
        "mrs",
        "ms",
        "miss",
        "dr",
        "doctor",
        "ji",
        "bhai",
        "behen",
        "didi",
        "uncle",
        "aunty",
        "aunt",
        "xyz",
        "abc",
    }
)


def phonetic_name_key(value: str) -> str:
    text = re.sub(r"[^a-z]", "", value.casefold())
    text = text.replace("ph", "f").replace("oo", "u").replace("ee", "i").replace("aa", "a")
    text = text.replace("y", "i")
    text = re.sub(r"([bcdfghjklmnpqrstvwxyz])h", r"\1", text)
    return re.sub(r"(.)\1+", r"\1", text)


def _clean_alpha(value: str) -> str:
    return re.sub(r"[^a-z]", "", (value or "").casefold())


def is_placeholder_name(first: str, last: str) -> bool:
    if (first or "").strip().casefold() in {"n/a", "n.a.", "n.a"} or (last or "").strip().casefold() in {
        "n/a",
        "n.a.",
        "n.a",
    }:
        return True
    cf = _clean_alpha(first)
    cl = _clean_alpha(last)
    if not cf or not cl:
        return True
    if len(cf) < 2 or len(cl) < 2:
        return True
    return cf in PLACEHOLDER_NAME_TOKENS or cl in PLACEHOLDER_NAME_TOKENS


def names_match(spoken_full: str, saved_full: str) -> bool:
    spoken_norm = " ".join((spoken_full or "").casefold().split())
    saved_norm = " ".join((saved_full or "").casefold().split())
    if not spoken_norm or not saved_norm:
        return False
    if spoken_norm == saved_norm:
        return True
    sk = phonetic_name_key(spoken_norm)
    vk = phonetic_name_key(saved_norm)
    if not sk or not vk:
        return False
    if sk == vk:
        return True
    return SequenceMatcher(None, sk, vk).ratio() >= 0.80
