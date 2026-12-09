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


def test_24_24_five_six_is_on_off_on_off_on_then_four_off():
    p = SCHEDULE_PATTERNS["24/24 (5/6)"]
    assert len(p) == 9
    a_days = duty_days("A", p, ANCHOR, ANCHOR, ANCHOR + timedelta(days=9))
    assert [(d - ANCHOR).days for d in a_days] == [0, 2, 7, 9]


def test_5_6_matches_printed_2027_calendars():
    # Shift letter for every day, transcribed from the department's printed
    # January, February and March 2027 calendars.
    printed = (
        "CABABCBCACABABCBCACABABCBCACABA"   # January
        "BCBCACABABCBCACABABCBCACABAB"      # February
        "CBCACABABCBCACABABCBCACABABCBCA"   # March
    )
    p = SCHEDULE_PATTERNS["24/24 (5/6)"]
    anchor = date(2027, 1, 2)
    got = "".join(shift_on_duty(date(2027, 1, 1) + timedelta(days=i), p, anchor) for i in range(90))
    assert got == printed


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


def test_weekend_only_worker_without_fire_shift():
    dept = Department(1, "Dept", "24/48", None, ANCHOR)
    sat, mon = date(2027, 1, 2), date(2027, 1, 4)
    wk = Worker(1, "Hash", None, None, available_weekdays=[5, 6])
    flights = {d: FlightDay(d, True, 1) for d in (sat, mon)}
    by_day = {p.day: p for p in plan_days([sat, mon], [wk], [dept], flights)}
    assert [w.name for w in by_day[sat].assigned] == ["Hash"]
    assert by_day[mon].assigned == [] and by_day[mon].shortfall == 1


def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE departments (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
            schedule TEXT NOT NULL, custom_pattern TEXT, anchor_date TEXT NOT NULL);
        CREATE TABLE workers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
            department_id INTEGER NOT NULL REFERENCES departments(id),
            shift TEXT NOT NULL CHECK (shift IN ('A','B','C')),
            preferred_weekdays TEXT NOT NULL DEFAULT '[]', preferred_dates TEXT NOT NULL DEFAULT '[]',
            unavailable_dates TEXT NOT NULL DEFAULT '[]', phone TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '');
        INSERT INTO departments VALUES (1, 'Old FD', '24/48', NULL, '2026-01-01');
        INSERT INTO workers (name, department_id, shift) VALUES ('Ann', 1, 'B');
    """)
    c.commit(); c.close()
    s = Store(path)
    assert [(w.name, w.shift, w.available_weekdays) for w in s.list_workers()] == [("Ann", "B", [])]
    s.save_worker(Worker(None, "Fletcher", None, None, available_weekdays=[6]))
    assert {w.name: w.on_fire_shift for w in s.list_workers()} == {"Ann": True, "Fletcher": False}


# Days each 5/6 worker appears on the printed Jan-Mar 2027 calendars.
SHEET_DAYS = {
    ("Reyes", "A"): "1-08 1-15 1-21 1-28 2-01 2-10 2-17 2-24 3-03 3-25 3-30",
    ("Vonderhide", "A"): "1-01 1-14 1-21 2-04 2-08 2-19 2-24 3-01 3-12 3-18 3-30",
    ("Kochies", "B"): "1-04 1-11 1-22 2-11 2-15 2-25 3-04 3-10 3-19 3-24 3-31",
    ("Urbina", "B"): "1-06 1-28 2-04 2-11 2-15 2-25 3-04 3-10 3-17 3-24",
    ("Killin", "C"): "1-07 1-11 1-20 1-27 2-03 2-12 2-26 3-08 3-17 3-26 3-29",
    ("Smith", "C"): "1-04 1-13 1-20 1-27 2-05 2-19 3-06 3-11 3-15 3-22",
}


@pytest.mark.parametrize("who,shift", list(SHEET_DAYS))
def test_5_6_workers_are_off_duty_on_their_printed_days(who, shift):
    p = SCHEDULE_PATTERNS["24/24 (5/6)"]
    for md in SHEET_DAYS[(who, shift)].split():
        m, d = map(int, md.split("-"))
        assert shift_on_duty(date(2027, m, d), p, date(2027, 1, 2)) != shift, (who, md)


def test_seed_loads_only_into_empty_database(tmp_path):
    from pathlib import Path
    seed = Path(__file__).resolve().parent.parent / "seed" / "seed.json"
    s = Store(tmp_path / "s.db")
    assert s.load_seed_if_empty(seed)
    assert len(s.list_workers()) == 14 and len(s.list_flight_days()) == 90
    s.delete_worker(s.list_workers()[0].id)
    assert not s.load_seed_if_empty(seed)  # never overwrites existing data
    assert len(s.list_workers()) == 13
