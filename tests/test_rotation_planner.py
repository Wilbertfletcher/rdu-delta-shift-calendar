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


def test_kelly_is_on_off_on_off_on_then_four_off():
    p = SCHEDULE_PATTERNS["24/24 Kelly (9-day)"]
    assert len(p) == 9
    a_days = duty_days("A", p, ANCHOR, ANCHOR, ANCHOR + timedelta(days=9))
    assert [(d - ANCHOR).days for d in a_days] == [0, 2, 7, 9]


def test_kelly_matches_printed_2027_calendars():
    # Shift letter for every day, transcribed from the department's printed
    # January, February and March 2027 calendars.
    printed = (
        "CABABCBCACABABCBCACABABCBCACABA"   # January
        "BCBCACABABCBCACABABCBCACABAB"      # February
        "CBCACABABCBCACABABCBCACABABCBCA"   # March
    )
    p = SCHEDULE_PATTERNS["24/24 Kelly (9-day)"]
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


def _on_days(name, shift, anchor, year, month):
    import calendar
    p = SCHEDULE_PATTERNS[name]
    last = calendar.monthrange(year, month)[1]
    return [d for d in range(1, last + 1) if shift_on_duty(date(year, month, d), p, anchor) == shift]


def test_5_6_matches_firehouse_calendar():
    # firehouse.com calendar, shift=1,-1,1,-1,1,-1,1,-1,1,-6 from 12/21/2026.
    assert _on_days("24/24 (5/6)", "A", date(2026, 12, 21), 2027, 1) == [5, 7, 9, 11, 13, 20, 22, 24, 26, 28]
    assert _on_days("24/24 (5/6)", "A", date(2026, 12, 21), 2027, 2)[:5] == [4, 6, 8, 10, 12]


def test_48_96_matches_firehouse_calendars():
    assert _on_days("48/96", "A", date(2026, 12, 27), 2027, 1) == [2, 3, 8, 9, 14, 15, 20, 21, 26, 27]
    assert _on_days("48/96", "B", date(2026, 12, 27), 2027, 1) == [4, 5, 10, 11, 16, 17, 22, 23, 28, 29]


def test_kelly_shifts_match_firehouse_calendars():
    a = date(2027, 1, 2)
    assert _on_days("24/24 Kelly (9-day)", "A", a, 2027, 1) == [2, 4, 9, 11, 13, 18, 20, 22, 27, 29, 31]
    assert _on_days("24/24 Kelly (9-day)", "B", a, 2027, 1) == [3, 5, 7, 12, 14, 16, 21, 23, 25, 30]
    assert _on_days("24/24 Kelly (9-day)", "C", a, 2027, 1) == [1, 6, 8, 10, 15, 17, 19, 24, 26, 28]


# Days each shift worker appears on the printed Jan-Mar 2027 calendars.
SHEET_DAYS = {
    "Reyes": "1-08 1-15 1-21 1-28 2-01 2-10 2-17 2-24 3-03 3-25 3-30",
    "Vonderhide": "1-01 1-14 1-21 2-04 2-08 2-19 2-24 3-01 3-12 3-18 3-30",
    "Kochies": "1-04 1-11 1-22 2-11 2-15 2-25 3-04 3-10 3-19 3-24 3-31",
    "Urbina": "1-06 1-28 2-04 2-11 2-15 2-25 3-04 3-10 3-17 3-24",
    "Killin": "1-07 1-11 1-20 1-27 2-03 2-12 2-26 3-08 3-17 3-26 3-29",
    "Smith": "1-04 1-13 1-20 1-27 2-05 2-19 3-06 3-11 3-15 3-22",
    "Quante": "1-08 1-15 1-18 1-29 2-17 2-22 3-03 3-11 3-15 3-26",
    "Bryant": "1-06 1-13 1-18 1-25 2-01 2-12 3-01 3-08 3-22 3-31",
    "Walsh": "1-16 1-22 1-29 2-03 2-10 2-18 2-22 3-05 3-12 3-18 3-25 3-29",
}


def test_seed_workers_are_off_fire_duty_on_their_printed_days(tmp_path):
    from pathlib import Path
    from rdu_delta.planner import worker_on_fire_duty
    s = Store(tmp_path / "s.db")
    s.import_json((Path(__file__).resolve().parent.parent / "seed" / "seed.json").read_text())
    depts = {d.id: d for d in s.list_departments()}
    workers = {w.name: w for w in s.list_workers()}
    for name, days in SHEET_DAYS.items():
        w = workers[name]
        assert w.on_fire_shift, name
        for md in days.split():
            m, d = map(int, md.split("-"))
            assert not worker_on_fire_duty(w, depts[w.department_id], date(2027, m, d)), (name, md)


def test_seed_loads_only_into_empty_database(tmp_path):
    from pathlib import Path
    seed = Path(__file__).resolve().parent.parent / "seed" / "seed.json"
    s = Store(tmp_path / "s.db")
    assert s.load_seed_if_empty(seed)
    assert len(s.list_workers()) == 15 and len(s.list_flight_days()) == 90 + 343
    s.delete_worker(s.list_workers()[0].id)
    assert not s.load_seed_if_empty(seed)  # never overwrites existing data
    assert len(s.list_workers()) == 14


def test_seed_weekend_crew(tmp_path):
    from collections import Counter
    from pathlib import Path
    s = Store(tmp_path / "s.db")
    s.import_json((Path(__file__).resolve().parent.parent / "seed" / "seed.json").read_text())
    fl = {d: f for d, f in s.list_flight_days().items() if d.year == 2027}  # 2026 is hand-written history
    plans = plan_days(sorted(fl), s.list_workers(), s.list_departments(), fl)
    sat = Counter(w.name for p in plans if p.needed and p.day.weekday() == 5 for w in p.assigned)
    sun = Counter(w.name for p in plans if p.needed and p.day.weekday() == 6 for w in p.assigned)
    assert set(sat) == {"Cates", "Kendili"}
    assert set(sun) == {"Fletcher", "Hash"}


def test_seed_2026_rosters_come_from_the_sheets(tmp_path):
    from pathlib import Path
    s = Store(tmp_path / "s.db")
    s.import_json((Path(__file__).resolve().parent.parent / "seed" / "seed.json").read_text())
    names = {w.id: w.name for w in s.list_workers()}
    ov = {d: [names[i] for i in ids] for d, ids in s.list_overrides().items() if d.year == 2026}
    assert len(ov) == 343
    assert ov[date(2026, 1, 1)] == ["Smith", "Vonderhide"]  # "Kenny" on the sheets
    assert ov[date(2026, 12, 4)] == ["Kochies"]  # Killin crossed out
    assert date(2026, 1, 6) not in ov  # Tuesday, no flights
    fl = s.list_flight_days()
    plans = plan_days(sorted(d for d in fl if d.year == 2026), s.list_workers(), s.list_departments(), fl,
                      overrides=s.list_overrides())
    assert all(p.edited for p in plans if p.needed)


def test_trade_swap_and_cover():
    from rdu_delta.planner import trade
    d1, d2 = date(2027, 1, 2), date(2027, 1, 3)
    rosters = {d1: [1, 2], d2: [3, 4]}
    assert trade(rosters, 1, d1, 3, d2) == {d1: [3, 2], d2: [1, 4]}   # Hash/Cates style swap
    assert trade(rosters, 2, d1, 5) == {d1: [1, 5]}                    # 5 covers 2
    for bad in [(1, d1, 2, None), (1, d1, 1, None), (3, d1, 4, None), (1, d1, 3, d1)]:
        with pytest.raises(ValueError):
            trade(rosters, *bad)


def test_hand_edit_changes_only_that_day():
    dept = Department(1, "Dept", "24/48", None, ANCHOR)
    ws = [Worker(i, n, None, None) for i, n in enumerate(["Ann", "Bob", "Cy", "Dee"], 1)]
    days = [ANCHOR + timedelta(days=i) for i in range(10)]
    fl = {d: FlightDay(d, True, 1) for d in days}
    before = {p.day: [w.name for w in p.assigned] for p in plan_days(days, ws, [dept], fl)}
    after = {p.day: ([w.name for w in p.assigned], p.edited)
             for p in plan_days(days, ws, [dept], fl, overrides={days[0]: [4]})}
    assert after[days[0]] == (["Dee"], True)
    assert all(after[d][0] == before[d] and not after[d][1] for d in days[1:])


def test_override_storage(tmp_path):
    s = Store(tmp_path / "o.db")
    s.save_department(Department(None, "D", "24/48", None, ANCHOR))
    s.save_worker(Worker(None, "Ann", None, None)); s.save_worker(Worker(None, "Bob", None, None))
    ann, bob = (w.id for w in s.list_workers())
    s.set_override(ANCHOR, [ann, bob, ann])
    assert s.list_overrides() == {ANCHOR: [ann, bob]}
    s2 = Store(tmp_path / "o2.db"); s2.import_json(s.export_json())
    assert s2.list_overrides() == {ANCHOR: [ann, bob]}
    s.delete_worker(ann)
    assert s.list_overrides() == {ANCHOR: [bob]}
    s.clear_override(ANCHOR)
    assert s.list_overrides() == {}


def test_admin_worker_table_edits(tmp_path):
    from pathlib import Path
    from rdu_delta import worker_table as wt
    s = Store(tmp_path / "s.db")
    s.import_json((Path(__file__).resolve().parent.parent / "seed" / "seed.json").read_text())
    workers, depts = s.list_workers(), s.list_departments()
    rows = wt.to_rows(workers, depts)
    assert wt.from_rows(rows, workers, depts) == ([], [])  # untouched table changes nothing
    d4896 = next(d for d in depts if d.schedule == "48/96")
    v = next(r for r in rows if r["Name"] == "Venegas")
    v.update(Department=wt.dept_label(d4896), Shift="C", Phone="555-0100")
    c = next(r for r in rows if r["Name"] == "Cates")
    c["Only works"] = ["Saturday"]
    rows.append({"id": float("nan"), "Name": "New Person", "Department": wt.NO_DEPT, "Shift": wt.NO_SHIFT,
                 "Only works": ["Sunday"], "Prefers": [], "Phone": None, "Notes": None})
    rows.append({"id": None, "Name": None, "Department": None, "Shift": None,
                 "Only works": [], "Prefers": [], "Phone": None, "Notes": None})  # blank row ignored
    changed, errors = wt.from_rows(rows, workers, depts)
    assert errors == []
    for w in changed:
        s.save_worker(w)
    by = {w.name: w for w in s.list_workers()}
    assert (by["Venegas"].department_id, by["Venegas"].shift, by["Venegas"].phone) == (d4896.id, "C", "555-0100")
    assert by["Cates"].available_weekdays == [5] and by["Cates"].preferred_weekdays == [5]
    assert by["New Person"].available_weekdays == [6] and not by["New Person"].on_fire_shift
    # A department without a shift, or a duplicate name, is refused.
    v["Shift"] = wt.NO_SHIFT
    rows[-2]["Name"] = "Cates"
    _, errors = wt.from_rows(rows, s.list_workers(), depts)
    assert len(errors) == 2
