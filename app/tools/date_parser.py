"""Deterministic parsing for common local-language relative task dates."""

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
_DAY_COUNTS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "oru": 1,
    "rendu": 2,
    "irandu": 2,
    "moonru": 3,
    "ஒரு": 1,
    "ஒன்று": 1,
    "இரண்டு": 2,
    "மூன்று": 3,
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "ایک": 1,
    "دو": 2,
    "تین": 3,
}
_DAY_WORDS = (
    "day",
    "days",
    "naal",
    "நாள்",
    "நாட்",
    "दिन",
    "دن",
)
_DEFAULT_DUE_TIME = time(23, 59)


def parse_due_date(
    expression: str,
    *,
    timezone_name: str = "Asia/Kolkata",
    now: datetime | None = None,
) -> datetime | None:
    try:
        local_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown timezone: {timezone_name}") from exc

    if now is None:
        local_now = datetime.now(local_zone)
    elif now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    else:
        local_now = now.astimezone(local_zone)

    text = expression.strip().casefold()
    if not text:
        return None

    due_time = _parse_time(text) or _DEFAULT_DUE_TIME
    explicit_date = _parse_explicit_date(text, due_time, local_zone)
    if explicit_date is not None:
        return explicit_date.astimezone(timezone.utc)

    today = local_now.date()
    target_date: date | None = None

    if any(term in text for term in ("day after tomorrow", "நாளை மறுநாள்")):
        target_date = today + timedelta(days=2)
    elif any(term in text for term in ("tomorrow", "நாளை", "நாளைக்கு", "naalai", "naale", "nalai", "कल", "کل")):
        target_date = today + timedelta(days=1)
    elif any(term in text for term in ("today", "இன்று", "இன்னைக்கு", "innaiku", "indru", "आज", "آج")):
        target_date = today
    else:
        target_date = _parse_day_offset(text, today)

    if target_date is None:
        target_date = _parse_next_weekday(text, today)

    if target_date is None and any(
        term in text
        for term in (
            "this weekend",
            "weekend",
            "வார இறுதி",
            "सप्ताहांत",
            "ہفتے کے آخر",
        )
    ):
        days_until_saturday = (5 - local_now.weekday()) % 7
        target_date = (
            today
            if local_now.weekday() == 6
            else today + timedelta(days=days_until_saturday)
        )

    if target_date is None:
        return None
    local_due = datetime.combine(target_date, due_time, tzinfo=local_zone)
    return local_due.astimezone(timezone.utc)


def _parse_day_offset(text: str, today: date) -> date | None:
    for word, count in _DAY_COUNTS.items():
        if re.search(
            rf"(?:in\s+)?{re.escape(word)}\s+(?:{'|'.join(_DAY_WORDS)})",
            text,
        ):
            return today + timedelta(days=count)

    number_match = re.search(
        r"(?:in\s+)?(?P<count>\d+)\s*(?:days?|naal|நாள்|நாட்|दिन|دن)",
        text,
    )
    if number_match:
        count = int(number_match.group("count"))
        if 1 <= count <= 365:
            return today + timedelta(days=count)
    return None


def _parse_next_weekday(text: str, today: date) -> date | None:
    match = re.search(
        r"\bnext\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        text,
    )
    if match is None:
        return None
    weekday = _WEEKDAYS[match.group(1)]
    days_ahead = (weekday - today.weekday()) % 7 or 7
    return today + timedelta(days=days_ahead)


def _parse_time(text: str) -> time | None:
    twelve_hour = re.search(
        r"\b(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text
    )
    if twelve_hour:
        hour = int(twelve_hour.group(1)) % 12
        if twelve_hour.group(3) == "pm":
            hour += 12
        minute = int(twelve_hour.group(2) or 0)
        if minute < 60:
            return time(hour, minute)

    twenty_four_hour = re.search(r"\bat\s+(\d{1,2}):(\d{2})\b", text)
    if twenty_four_hour:
        hour = int(twenty_four_hour.group(1))
        minute = int(twenty_four_hour.group(2))
        if hour < 24 and minute < 60:
            return time(hour, minute)
    return None


def _parse_explicit_date(
    text: str, due_time: time, local_zone: ZoneInfo
) -> datetime | None:
    iso_match = re.search(
        r"\b\d{4}-\d{2}-\d{2}(?:[tT ][0-9:.+-]+(?:[zZ]|[+-]\d{2}:\d{2})?)?\b",
        text,
    )
    if iso_match is None:
        return None
    value = iso_match.group(0).replace("Z", "+00:00").replace("z", "+00:00")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if "t" not in value.casefold() and not re.search(
        r"\s\d{1,2}:\d{2}", value
    ):
        parsed = datetime.combine(parsed.date(), due_time)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=local_zone)
    return parsed
