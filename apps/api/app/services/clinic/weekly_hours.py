from datetime import time
from typing import Any

from app.schemas.clinic_hours import ClinicHourItem

DEFAULT_WEEKLY_HOURS: dict[str, list[list[str]]] = {
    **{str(day): [["10:00", "13:00"], ["17:00", "21:00"]] for day in range(5)},
    "5": [["10:00", "13:00"]],
}


def _parse(value: Any) -> time | None:
    if not isinstance(value, str):
        return None
    try:
        return time.fromisoformat(value)
    except ValueError:
        return None


def windows_for_weekday(weekly_hours: dict | None, weekday: int) -> list[tuple[time, time]]:
    raw = (weekly_hours or {}).get(str(weekday)) or []
    windows: list[tuple[time, time]] = []
    for pair in raw:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        opens, closes = _parse(pair[0]), _parse(pair[1])
        if opens and closes and closes > opens:
            windows.append((opens, closes))
    return sorted(windows)


def weekly_hours_to_rows(weekly_hours: dict | None) -> list[dict[str, Any]]:
    return [
        {"weekday": weekday, "opens_at": opens.isoformat(), "closes_at": closes.isoformat()}
        for weekday in range(7)
        for opens, closes in windows_for_weekday(weekly_hours, weekday)
    ]


def items_to_weekly_hours(items: list[ClinicHourItem]) -> dict[str, list[list[str]]]:
    by_day: dict[int, list[tuple[time, time]]] = {}
    for item in items:
        by_day.setdefault(item.weekday, []).append((item.opens_at, item.closes_at))
    result: dict[str, list[list[str]]] = {}
    for weekday, windows in sorted(by_day.items()):
        windows.sort()
        for (_, prev_close), (next_open, _) in zip(windows, windows[1:], strict=False):
            if next_open < prev_close:
                raise ValueError(f"Opening hours overlap on weekday {weekday}.")
        result[str(weekday)] = [[o.strftime("%H:%M"), c.strftime("%H:%M")] for o, c in windows]
    return result
