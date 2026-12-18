"""Turn the admin's editable workers table into Worker records (kept free of Streamlit so it's testable)."""

from __future__ import annotations

import calendar
import math
from dataclasses import replace

from .rotation import SHIFTS
from .storage import Department, Worker

WEEKDAYS = list(calendar.day_name)  # Monday first, matches date.weekday()
NO_DEPT = "No fire shift"
NO_SHIFT = "—"


def dept_label(d: Department) -> str:
    return f"{d.name} — {d.schedule}"


def to_rows(workers: list[Worker], departments: list[Department]) -> list[dict]:
    labels = {d.id: dept_label(d) for d in departments}
    return [{
        "id": w.id,
        "Name": w.name,
        "Department": labels.get(w.department_id, NO_DEPT),
        "Shift": w.shift or NO_SHIFT,
        "Only works": [WEEKDAYS[i] for i in w.available_weekdays],
        "Prefers": [WEEKDAYS[i] for i in w.preferred_weekdays],
        "Phone": w.phone,
        "Notes": w.notes,
    } for w in workers]


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and not v.strip())


def _days(v) -> list[int]:
    if isinstance(v, str):
        v = [v]
    elif v is None or isinstance(v, float):
        v = []
    return sorted({WEEKDAYS.index(x) for x in list(v) if x in WEEKDAYS})


def from_rows(rows: list[dict], workers: list[Worker],
              departments: list[Department]) -> tuple[list[Worker], list[str]]:
    """Return (workers that are new or changed, error messages). Nothing is saved if there are errors."""
    by_label = {dept_label(d): d.id for d in departments}
    old = {w.id: w for w in workers}
    out: list[Worker] = []
    errors: list[str] = []
    seen: dict[str, int] = {}
    for n, r in enumerate(rows, 1):
        wid = None if _blank(r.get("id")) else int(r["id"])
        name = "" if _blank(r.get("Name")) else str(r["Name"]).strip()
        if wid is None and all(_blank(r.get(c)) or r.get(c) in (NO_DEPT, NO_SHIFT, [])
                               for c in ("Name", "Department", "Shift", "Only works", "Prefers", "Phone", "Notes")):
            continue  # an empty new row
        who = name or f"row {n}"
        if not name:
            errors.append(f"Row {n}: enter a name.")
            continue
        if name.lower() in seen:
            errors.append(f"{name} is in the table twice.")
        seen[name.lower()] = n
        dept_txt = r.get("Department") or NO_DEPT
        dept_id = None if dept_txt == NO_DEPT else by_label.get(dept_txt)
        if dept_txt != NO_DEPT and dept_id is None:
            errors.append(f"{who}: unknown department {dept_txt!r}.")
            continue
        shift = r.get("Shift")
        shift = shift if shift in SHIFTS else None
        if dept_id is not None and shift is None:
            errors.append(f"{who}: pick shift A, B or C for {dept_txt}.")
            continue
        if dept_id is None:
            shift = None
        fields = dict(
            name=name, department_id=dept_id, shift=shift,
            available_weekdays=_days(r.get("Only works")), preferred_weekdays=_days(r.get("Prefers")),
            phone="" if _blank(r.get("Phone")) else str(r["Phone"]).strip(),
            notes="" if _blank(r.get("Notes")) else str(r["Notes"]).strip(),
        )
        if wid is None:
            out.append(Worker(None, **fields))
        elif wid in old:
            new = replace(old[wid], **fields)
            if new != old[wid]:
                out.append(new)
    return out, errors
