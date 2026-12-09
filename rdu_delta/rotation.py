"""Fire-department platoon rotations (A / B / C shifts).

Every rotation is a repeating string of shift letters, one letter per calendar
day, saying which platoon is on duty that day. A department fixes the rotation
to the calendar with an *anchor date*: the day the pattern's first letter falls on.
"""

from __future__ import annotations

from datetime import date, timedelta

SHIFTS = ("A", "B", "C")

# Each pattern covers one full cycle; every platoon works exactly 1/3 of the days.
SCHEDULE_PATTERNS: dict[str, str] = {
    # 24 on / 48 off: A, B, C, A, B, C ...
    "24/48": "ABC",
    # 48 on / 96 off: two days on, four days off.
    "48/96": "AABBCC",
    # 24 on / 24 off x5 shifts, then 6 days off (15-day cycle). Verified against a
    # firehouse.com 5/6 calendar (tests: test_5_6_matches_firehouse_calendar).
    "24/24 (5/6)": "ABABACACACBCBCB",
    # 24 on / 24 off / 24 on / 24 off / 24 on, then 4 days off (9-day cycle). Verified
    # against the printed Jan-Mar 2027 calendars (tests: test_kelly_matches_printed_...).
    "24/24 Kelly (9-day)": "ABABCBCAC",
}

SCHEDULE_DESCRIPTIONS: dict[str, str] = {
    "24/48": "24 hours on, 48 hours off (3-day cycle).",
    "48/96": "48 hours on, 96 hours off (6-day cycle).",
    "24/24 (5/6)": "5 shifts of 24 on / 24 off, then 6 straight days off (15-day cycle).",
    "24/24 Kelly (9-day)": (
        "24 on / 24 off / 24 on / 24 off / 24 on, then 4 days off (9-day cycle)."
    ),
    "Custom": "Type one letter (A, B or C) per day for one full cycle.",
}


def validate_pattern(pattern: str) -> str:
    """Return the cleaned pattern, or raise ValueError explaining what is wrong."""
    cleaned = "".join(pattern.split()).upper()
    if not cleaned:
        raise ValueError("Pattern is empty.")
    bad = sorted(set(cleaned) - set(SHIFTS))
    if bad:
        raise ValueError(f"Pattern may only contain A, B and C (found: {', '.join(bad)}).")
    missing = [s for s in SHIFTS if s not in cleaned]
    if missing:
        raise ValueError(f"Pattern never puts shift {', '.join(missing)} on duty.")
    return cleaned


def pattern_for(schedule: str, custom_pattern: str | None = None) -> str:
    if schedule in SCHEDULE_PATTERNS:
        return SCHEDULE_PATTERNS[schedule]
    return validate_pattern(custom_pattern or "")


def shift_on_duty(day: date, pattern: str, anchor: date) -> str:
    """Which platoon is on duty on ``day``."""
    return pattern[(day - anchor).days % len(pattern)]


def is_on_duty(
    day: date, shift: str, pattern: str, anchor: date, rest_day_after: bool = False
) -> bool:
    """True if ``shift`` is at the fire station on ``day``.

    With ``rest_day_after`` a worker is also treated as unavailable on the day
    after a fire shift (a 24-hour shift usually ends the next morning).
    """
    if shift_on_duty(day, pattern, anchor) == shift:
        return True
    return rest_day_after and shift_on_duty(day - timedelta(days=1), pattern, anchor) == shift


def duty_days(shift: str, pattern: str, anchor: date, start: date, end: date) -> list[date]:
    """All days in [start, end] on which ``shift`` is on duty."""
    days, d = [], start
    while d <= end:
        if shift_on_duty(d, pattern, anchor) == shift:
            days.append(d)
        d += timedelta(days=1)
    return days
