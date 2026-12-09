from datetime import date, timedelta

import pytest

from rdu_delta.planner import plan_days
from rdu_delta.rotation import SCHEDULE_PATTERNS, duty_days, is_on_duty, shift_on_duty, validate_pattern
from rdu_delta.storage import Department, FlightDay, Store, Worker

ANCHOR = date(2026, 1, 1)


@pytest.mark.parametrize("name", list(SCHEDULE_PATTERNS))
def test_one_platoon_on_duty_each_day_and_equal_share(name):
    pattern = SCHEDULE_PATTERNS[name]
    start, end = ANCHOR, ANCHOR + timedelta(days=len(pattern) * 10 - 1)
    counts = {s: len(duty_days(s, pattern, ANCHOR, start, end)) for s in "ABC"}
    assert counts["A"] == counts["B"] == counts["C"]
    assert sum(counts.values()) == (end - start).days + 1


def test_24_48():
    p = SCHEDULE_PATTERNS["24/48"]
    assert [shift_on_duty(ANCHOR + timedelta(days=i), p, ANCHOR) for i in range(6)] == list("ABCABC")
    # Works before the anchor too.
    assert shift_on_duty(ANCHOR - timedelta(days=1), p, ANCHOR) == "C"


def test_48_96():
    p = SCHEDULE_PATTERNS["48/96"]
    a_days = duty_days("A", p, ANCHOR, ANCHOR, ANCHOR + timedelta(days=11))
    assert [(d - ANCHOR).days for d in a_days] == [0, 1, 6, 7]


def test_24_24_five_six_is_five_alternate_shifts_then_six_days_off():
    p = SCHEDULE_PATTERNS["24/24 (5/6)"]
    assert len(p) == 15
    for s in "ABC":
        days = duty_days(s, p, ANCHOR, ANCHOR, ANCHOR + timedelta(days=90))
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        # Gap 2 = 24 on / 24 off; gap 7 = 6 straight days off between shifts.
        assert sorted(set(gaps)) == [2, 7]
        # Every complete run between two 6-day breaks is exactly 5 shifts.
        breaks = [i for i, g in enumerate(gaps) if g == 7]
        assert len(breaks) >= 2
        assert all(b - a == 5 for a, b in zip(breaks, breaks[1:]))
    a_days = duty_days("A", p, ANCHOR, ANCHOR, ANCHOR + timedelta(days=16))
    assert [(d - ANCHOR).days for d in a_days] == [0, 2, 4, 6, 8, 15]


def test_rest_day_after():
    p = SCHEDULE_PATTERNS["24/48"]
    assert not is_on_duty(ANCHOR + timedelta(days=1), "A", p, ANCHOR)
    assert is_on_duty(ANCHOR + timedelta(days=1), "A", p, ANCHOR, rest_day_after=True)


def test_validate_pattern():
    assert validate_pattern(" ab c ") == "ABC"
    with pytest.raises(ValueError):
        validate_pattern("ABD")
    with pytest.raises(ValueError):
        validate_pattern("AABB")


def test_planner_prefers_then_balances():
    dept = Department(1, "Durham FD", "24/48", None, ANCHOR)
    w = [Worker(i, n, 1, s) for i, (n, s) in enumerate([("Ann", "A"), ("Bob", "B"), ("Cy", "C"), ("Dee", "C")], 1)]
    day = ANCHOR  # A shift on duty
    w[3].preferred_dates = [day]
    flights = {day: FlightDay(day, True, 2), day + timedelta(days=1): FlightDay(day + timedelta(days=1), False)}
    plans = plan_days([day, day + timedelta(days=1)], w, [dept], flights)
    first = plans[0]
    assert "Ann" not in [x.name for x in first.available]
    assert [x.name for x in first.assigned] == ["Dee", "Bob"]
    assert first.shortfall == 0
    assert plans[1].assigned == [] and not plans[1].needed


def test_store_roundtrip(tmp_path):
    s = Store(tmp_path / "t.db")
    s.save_department(Department(None, "Raleigh FD", "48/96", None, ANCHOR))
    d = s.list_departments()[0]
    s.save_worker(Worker(None, "Ann", d.id, "B", [0, 4], [date(2026, 2, 3)], [date(2026, 2, 5)]))
    s.save_flight_days([FlightDay(date(2026, 2, 3), True, 3, "DL123")])
    backup = s.export_json()
    s2 = Store(tmp_path / "u.db")
    s2.import_json(backup)
    w = s2.list_workers()[0]
    assert (w.name, w.shift, w.preferred_weekdays, w.preferred_dates) == ("Ann", "B", [0, 4], [date(2026, 2, 3)])
    assert s2.list_flight_days()[date(2026, 2, 3)].note == "DL123"
    with pytest.raises(ValueError):
        s2.delete_department(d.id)
