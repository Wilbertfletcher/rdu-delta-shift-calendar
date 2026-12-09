"""SQLite storage for departments, workers, flight days and settings."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "rdu_delta.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    schedule TEXT NOT NULL,
    custom_pattern TEXT,
    anchor_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    department_id INTEGER REFERENCES departments(id),   -- NULL = not on a fire shift
    shift TEXT CHECK (shift IN ('A', 'B', 'C')),
    preferred_weekdays TEXT NOT NULL DEFAULT '[]',
    preferred_dates TEXT NOT NULL DEFAULT '[]',
    unavailable_dates TEXT NOT NULL DEFAULT '[]',
    phone TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    available_weekdays TEXT NOT NULL DEFAULT '[]'      -- empty = any day
);
CREATE TABLE IF NOT EXISTS flight_days (
    day TEXT PRIMARY KEY,
    needed INTEGER NOT NULL,
    workers_needed INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS roster_overrides (
    day TEXT PRIMARY KEY,
    worker_ids TEXT NOT NULL DEFAULT '[]'   -- hand-set roster for this day (trades, removals)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


@dataclass
class Department:
    id: int | None
    name: str
    schedule: str
    custom_pattern: str | None
    anchor_date: date


@dataclass
class Worker:
    id: int | None
    name: str
    department_id: int | None   # None = not on a fire shift (e.g. weekend-only)
    shift: str | None
    preferred_weekdays: list[int] = field(default_factory=list)  # 0 = Monday
    preferred_dates: list[date] = field(default_factory=list)
    unavailable_dates: list[date] = field(default_factory=list)
    phone: str = ""
    notes: str = ""
    available_weekdays: list[int] = field(default_factory=list)  # only these days; empty = any

    @property
    def on_fire_shift(self) -> bool:
        return self.department_id is not None


@dataclass
class FlightDay:
    day: date
    needed: bool
    workers_needed: int = 0
    note: str = ""


def _dates_to_json(days: list[date]) -> str:
    return json.dumps(sorted(d.isoformat() for d in days))


def _dates_from_json(text: str) -> list[date]:
    return [date.fromisoformat(s) for s in json.loads(text or "[]")]


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("RDU_DB_PATH") or DEFAULT_DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.on_change = None  # called after any change is committed (e.g. to save remotely)
        with self._conn() as c:
            c.executescript(SCHEMA)
            self._migrate(c)

    @staticmethod
    def _migrate(c: sqlite3.Connection) -> None:
        """Upgrade a database made before workers could be off-shift / day-limited."""
        cols = {r["name"] for r in c.execute("PRAGMA table_info(workers)")}
        if "available_weekdays" in cols:
            return
        old_cols = ", ".join(sorted(cols))
        c.execute("ALTER TABLE workers RENAME TO workers_old")
        c.executescript(SCHEMA)  # recreates workers with the new columns/constraints
        c.execute(f"INSERT INTO workers ({old_cols}) SELECT {old_cols} FROM workers_old")
        c.execute("DROP TABLE workers_old")

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
            changed = conn.total_changes > 0
        finally:
            conn.close()
        if changed and self.on_change:
            self.on_change()

    # ---- departments -------------------------------------------------------
    def list_departments(self) -> list[Department]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM departments ORDER BY name").fetchall()
        return [
            Department(r["id"], r["name"], r["schedule"], r["custom_pattern"],
                       date.fromisoformat(r["anchor_date"]))
            for r in rows
        ]

    def save_department(self, d: Department) -> None:
        with self._conn() as c:
            if d.id is None:
                c.execute(
                    "INSERT INTO departments (name, schedule, custom_pattern, anchor_date) "
                    "VALUES (?, ?, ?, ?)",
                    (d.name.strip(), d.schedule, d.custom_pattern, d.anchor_date.isoformat()),
                )
            else:
                c.execute(
                    "UPDATE departments SET name=?, schedule=?, custom_pattern=?, anchor_date=? "
                    "WHERE id=?",
                    (d.name.strip(), d.schedule, d.custom_pattern, d.anchor_date.isoformat(), d.id),
                )

    def delete_department(self, dept_id: int) -> None:
        with self._conn() as c:
            n = c.execute("SELECT COUNT(*) FROM workers WHERE department_id=?", (dept_id,)).fetchone()[0]
            if n:
                raise ValueError(f"{n} worker(s) still belong to this department.")
            c.execute("DELETE FROM departments WHERE id=?", (dept_id,))

    # ---- workers -----------------------------------------------------------
    def list_workers(self) -> list[Worker]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM workers ORDER BY name").fetchall()
        return [
            Worker(
                r["id"], r["name"], r["department_id"], r["shift"],
                json.loads(r["preferred_weekdays"] or "[]"),
                _dates_from_json(r["preferred_dates"]),
                _dates_from_json(r["unavailable_dates"]),
                r["phone"], r["notes"],
                json.loads(r["available_weekdays"] or "[]"),
            )
            for r in rows
        ]

    def save_worker(self, w: Worker) -> None:
        dept, shift = (w.department_id, w.shift) if w.department_id is not None else (None, None)
        values = (
            w.name.strip(), dept, shift,
            json.dumps(sorted(set(w.preferred_weekdays))),
            _dates_to_json(w.preferred_dates), _dates_to_json(w.unavailable_dates),
            w.phone.strip(), w.notes.strip(), json.dumps(sorted(set(w.available_weekdays))),
        )
        with self._conn() as c:
            if w.id is None:
                c.execute(
                    "INSERT INTO workers (name, department_id, shift, preferred_weekdays, "
                    "preferred_dates, unavailable_dates, phone, notes, available_weekdays) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    values,
                )
            else:
                c.execute(
                    "UPDATE workers SET name=?, department_id=?, shift=?, preferred_weekdays=?, "
                    "preferred_dates=?, unavailable_dates=?, phone=?, notes=?, available_weekdays=? "
                    "WHERE id=?",
                    (*values, w.id),
                )

    def delete_worker(self, worker_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM workers WHERE id=?", (worker_id,))
            # Take them off any hand-edited days too.
            for r in c.execute("SELECT * FROM roster_overrides").fetchall():
                ids = [i for i in json.loads(r["worker_ids"]) if i != worker_id]
                c.execute("UPDATE roster_overrides SET worker_ids=? WHERE day=?", (json.dumps(ids), r["day"]))

    # ---- flight days -------------------------------------------------------
    def list_flight_days(self) -> dict[date, FlightDay]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM flight_days ORDER BY day").fetchall()
        return {
            date.fromisoformat(r["day"]): FlightDay(
                date.fromisoformat(r["day"]), bool(r["needed"]), r["workers_needed"], r["note"]
            )
            for r in rows
        }

    def save_flight_days(self, days: list[FlightDay]) -> None:
        with self._conn() as c:
            c.executemany(
                "INSERT INTO flight_days (day, needed, workers_needed, note) VALUES (?,?,?,?) "
                "ON CONFLICT(day) DO UPDATE SET needed=excluded.needed, "
                "workers_needed=excluded.workers_needed, note=excluded.note",
                [(d.day.isoformat(), int(d.needed), d.workers_needed if d.needed else 0, d.note)
                 for d in days],
            )

    def delete_flight_days(self, days: list[date]) -> None:
        with self._conn() as c:
            c.executemany("DELETE FROM flight_days WHERE day=?", [(d.isoformat(),) for d in days])

    # ---- hand-edited rosters (trades, removals) -----------------------------
    def list_overrides(self) -> dict[date, list[int]]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM roster_overrides ORDER BY day").fetchall()
        return {date.fromisoformat(r["day"]): json.loads(r["worker_ids"]) for r in rows}

    def set_override(self, day: date, worker_ids: list[int]) -> None:
        ids = list(dict.fromkeys(worker_ids))  # keep order, drop repeats
        with self._conn() as c:
            c.execute(
                "INSERT INTO roster_overrides (day, worker_ids) VALUES (?, ?) "
                "ON CONFLICT(day) DO UPDATE SET worker_ids=excluded.worker_ids",
                (day.isoformat(), json.dumps(ids)),
            )

    def clear_override(self, day: date) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM roster_overrides WHERE day=?", (day.isoformat(),))

    # ---- settings ----------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        with self._conn() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def is_empty(self) -> bool:
        with self._conn() as c:
            return all(
                c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
                for t in ("departments", "workers", "flight_days")
            )

    def load_seed_if_empty(self, seed_path: str | Path) -> bool:
        """Load starting data when the database is empty (e.g. after a cloud restart)."""
        seed_path = Path(seed_path)
        if not seed_path.is_file() or not self.is_empty():
            return False
        self.import_json(seed_path.read_text())
        return True

    # ---- backup / restore --------------------------------------------------
    def export_json(self) -> str:
        with self._conn() as c:
            data = {
                t: [dict(r) for r in c.execute(f"SELECT * FROM {t}").fetchall()]
                for t in ("departments", "workers", "flight_days", "roster_overrides", "settings")
            }
        return json.dumps(data, indent=2)

    def import_json(self, text: str) -> None:
        """Replace all data with a backup produced by :meth:`export_json`."""
        data = json.loads(text)
        with self._conn() as c:
            for t in ("roster_overrides", "workers", "flight_days", "settings", "departments"):
                c.execute(f"DELETE FROM {t}")
            for t in ("departments", "workers", "flight_days", "roster_overrides", "settings"):
                allowed = {r["name"] for r in c.execute(f"PRAGMA table_info({t})")}
                for row in data.get(t, []):
                    # Only known column names ever reach the SQL text.
                    row = {k: v for k, v in row.items() if k in allowed}
                    if not row:
                        continue
                    cols = ", ".join(row)
                    marks = ", ".join("?" for _ in row)
                    c.execute(f"INSERT INTO {t} ({cols}) VALUES ({marks})", tuple(row.values()))

