"""Who can work at Delta on which day, and a suggested roster."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from .rotation import is_on_duty, pattern_for
from .storage import Department, FlightDay, Worker


@dataclass
class DayPlan:
    day: date
    flight: FlightDay | None
    available: list[Worker] = field(default_factory=list)   # off fire duty, not blocked
    preferred: list[Worker] = field(default_factory=list)   # available AND prefer this day
    on_fire_duty: list[Worker] = field(default_factory=list)
    assigned: list[Worker] = field(default_factory=list)
    edited: bool = False   # roster set by hand (trade / removal) instead of suggested

    @property
    def needed(self) -> bool:
        return bool(self.flight and self.flight.needed)

    @property
    def workers_needed(self) -> int:
        return self.flight.workers_needed if self.needed else 0

    @property
    def shortfall(self) -> int:
        return max(0, self.workers_needed - len(self.assigned))


def prefers(worker: Worker, day: date) -> bool:
    return day in worker.preferred_dates or day.weekday() in worker.preferred_weekdays


def works_that_weekday(worker: Worker, day: date) -> bool:
    return not worker.available_weekdays or day.weekday() in worker.available_weekdays


def worker_on_fire_duty(
    worker: Worker, dept: Department | None, day: date, rest_day_after: bool = False
) -> bool:
    if dept is None or not worker.on_fire_shift:
        return False
    pattern = pattern_for(dept.schedule, dept.custom_pattern)
    return is_on_duty(day, worker.shift, pattern, dept.anchor_date, rest_day_after)


def plan_days(
    days: list[date],
    workers: list[Worker],
    departments: list[Department],
    flight_days: dict[date, FlightDay],
    rest_day_after: bool = False,
    overrides: dict[date, list[int]] | None = None,
) -> list[DayPlan]:
    """Availability for each day, plus a suggested roster for days that need workers.

    Suggestion order for each flight day: workers who prefer that day first,
    then whoever has been given the fewest Delta days so far in the period,
    then name — so the load is spread evenly and preferences are honoured first.
    A day in ``overrides`` (worker ids, set by hand for trades) uses that roster as is.
    """
    overrides = overrides or {}
    by_id = {w.id: w for w in workers}
    depts = {d.id: d for d in departments}
    load: Counter[int] = Counter()
    plans = []
    for day in sorted(days):
        plan = DayPlan(day, flight_days.get(day))
        for w in workers:
            dept = depts.get(w.department_id)
            if w.on_fire_shift and dept is None:
                continue  # department was deleted
            if not works_that_weekday(w, day):
                continue
            if worker_on_fire_duty(w, dept, day, rest_day_after):
                plan.on_fire_duty.append(w)
            elif day not in w.unavailable_dates:
                plan.available.append(w)
                if prefers(w, day):
                    plan.preferred.append(w)
        if plan.needed:
            ranked = sorted(plan.available, key=lambda w: (not prefers(w, day), load[w.id], w.name.lower()))
            suggested = ranked[: plan.workers_needed]
            # Spread days using the suggestion even on hand-edited days, so a trade
            # changes only the days traded and never reshuffles later suggestions.
            load.update(w.id for w in suggested)
            if day in overrides:
                plan.assigned = [by_id[i] for i in overrides[day] if i in by_id]
                plan.edited = True
            else:
                plan.assigned = suggested
        plans.append(plan)
    return plans


def trade(
    rosters: dict[date, list[int]], a: int, a_day: date, b: int, b_day: date | None = None
) -> dict[date, list[int]]:
    """Rosters for the days that change when worker ``a`` trades with worker ``b``.

    With ``b_day``: a swap — ``b`` works ``a_day`` and ``a`` works ``b_day``.
    Without it: ``b`` simply covers ``a``'s day.
    Raises ValueError if the trade doesn't make sense.
    """
    day_a = list(rosters.get(a_day, []))
    if a not in day_a:
        raise ValueError("The first person isn't on the roster that day.")
    if a == b:
        raise ValueError("Pick two different people.")
    if b in day_a:
        raise ValueError("The second person is already working that day.")
    day_a[day_a.index(a)] = b
    if b_day is None:
        return {a_day: day_a}
    if b_day == a_day:
        raise ValueError("Pick two different days to swap.")
    day_b = list(rosters.get(b_day, []))
    if b not in day_b:
        raise ValueError("The second person isn't on the roster on their day.")
    if a in day_b:
        raise ValueError("The first person is already working the second day.")
    day_b[day_b.index(b)] = a
    return {a_day: day_a, b_day: day_b}
