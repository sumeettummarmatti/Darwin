"""Reading a leave request written the way people type ("need leave tmrw", "off from 4th to 6th jan").

Plain code, no model. The result says whether the dates were clear. When they were not, nothing may be booked:
the caller shows what was understood and asks. An unread date must never quietly become tomorrow.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Callable

WEEKDAYS = {"mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1, "wed": 2, "weds": 2, "wednesday": 2, "thu": 3, "thur": 3,
            "thurs": 3, "thursday": 3, "fri": 4, "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6}
MONTHS = {name: i + 1 for i, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DATES = re.compile(
    r"(?P<iso>\d{4}-\d{2}-\d{2})"
    rf"|(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?\s+(?P<m1>{_MONTH})\b"
    rf"|\b(?P<m2>{_MONTH})\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b"
    r"|\b(?P<d3>\d{1,2})[/.](?P<m3>\d{1,2})(?:[/.]\d{2,4})?\b"
    r"|\b(?P<d4>\d{1,2})(?:st|nd|rd|th)\b")
# Words that make a length or a day uncertain. The request is then shown back, never booked.
_UNSURE = re.compile(r"\b(half|hours?|few|couple|some days|weeks?|months?|after|till|until|or|maybe|not|except|yesterday|last)\b")


def plain(text: str, words: dict[str, str]) -> str:
    """The message in lower case, with the short forms and Hinglish words listed in the policy file spelled out."""
    return re.sub(r"[a-z]+", lambda m: words.get(m.group(0), m.group(0)), text.lower())


def _next_date(day: int, month: int | None, today: date) -> date | None:
    """The next such date. A day with no month means this month, or the next one if it has passed."""
    for step in range(13):
        year, at = today.year + (today.month - 1 + step) // 12, (today.month - 1 + step) % 12 + 1
        if month and at != month:
            continue
        try:
            found = date(year, at, day)
        except ValueError:
            continue
        if found >= today:
            return found
    return None


def _written_dates(text: str, today: date) -> tuple[list[date], bool]:
    matches = list(_DATES.finditer(text))
    month = next((MONTHS[m["m1"][:3]] for m in matches if m["m1"]), None)     # "4th to 6th jan": both are in January
    found: list[date] = []
    for m in matches:
        try:
            if m["iso"]:
                at: date | None = date.fromisoformat(m["iso"])
            elif m["d1"]:
                at = _next_date(int(m["d1"]), MONTHS[m["m1"][:3]], today)
            elif m["d2"]:
                at = _next_date(int(m["d2"]), MONTHS[m["m2"][:3]], today)
            elif m["d3"]:
                at = _next_date(int(m["d3"]), int(m["m3"]), today)
            else:
                at = _next_date(int(m["d4"]), month, today)
        except ValueError:
            at = None
        if at is None:
            return found, False
        found.append(at)
    return found, True


def read_leave(text: str, today: date, words: dict[str, str] | None = None,
               is_off: Callable[[date], Any] = lambda d: d.weekday() >= 5) -> dict[str, Any]:
    """Type, first day and length, and ``clear``: whether the dates were all understood. ``is_off`` says which days need no leave."""
    said = plain(text, words or {})
    leave_type = "sick" if "sick" in said else "earned" if ("earned" in said or "vacation" in said) else "casual"
    count = re.search(r"\b(\d+|" + "|".join(NUMBERS) + r")\s+(?:working\s+)?(?:days?\b|(?:\w+\s+)?leaves?\b)", said)
    days = (int(count.group(1)) if count.group(1).isdigit() else NUMBERS[count.group(1)]) if count else 1
    clear = not _UNSURE.search(said) and days > 0

    dates, readable = _written_dates(said, today)
    named = [WEEKDAYS[w] for w in re.findall(r"[a-z]+", said) if w in WEEKDAYS]
    clear = clear and readable
    if dates:
        start = dates[0]
        if len(dates) == 2 and dates[1] > start and re.search(r"\bto\b|-", said):
            span = [start + timedelta(days=i) for i in range((dates[1] - start).days + 1)]
            days = sum(1 for d in span if not is_off(d)) or 1
            clear = False       # days off in between change the count, so the person checks it
        elif len(dates) > 1:
            clear = False
    elif named:
        start = today + timedelta(days=(named[0] - today.weekday()) % 7 or 7)
        if len(named) > 1:
            in_a_row = all(b - a == 1 for a, b in zip(named, named[1:]))
            days = len(named)
            clear = clear and in_a_row and " to " not in said
    elif "today" in said:
        start = today
        clear = clear and "tomorrow" not in said
    else:
        start = today + timedelta(days=1)
        clear = clear and "tomorrow" in said
    return {"leave_type": leave_type, "days": days, "start_date": start.isoformat(), "clear": clear and start >= today}
