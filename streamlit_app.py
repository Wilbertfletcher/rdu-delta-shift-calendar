"""RDU Delta Shift Calendar — Streamlit entry point.

Run locally:  streamlit run streamlit_app.py
"""

from __future__ import annotations

import calendar
import html
import os
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from rdu_delta.planner import DayPlan, plan_days, trade, worker_on_fire_duty, works_that_weekday
from rdu_delta.rotation import (
    SCHEDULE_DESCRIPTIONS,
    SCHEDULE_PATTERNS,
    SHIFTS,
    pattern_for,
    shift_on_duty,
    validate_pattern,
)
from rdu_delta.remote import GitHubFile, SyncStatus, attach
from rdu_delta.storage import Department, FlightDay, Store, Worker
from rdu_delta import worker_table

st.set_page_config(page_title="RDU Delta Shift Calendar", page_icon="✈️", layout="wide")

WEEKDAYS = list(calendar.day_name)  # Monday first, matches date.weekday()
SHORT_WEEKDAYS = [d[:3] for d in WEEKDAYS]
# Calendars start the week on Sunday, like the printed schedules.
WEEK_START = calendar.SUNDAY
HEADER_DAYS = SHORT_WEEKDAYS[WEEK_START:] + SHORT_WEEKDAYS[:WEEK_START]


SEED_FILE = Path(__file__).resolve().parent / "seed" / "seed.json"


def secret(name: str) -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:  # no secrets file at all
        pass
    return os.environ.get(name, "")


@st.cache_resource
def get_store() -> tuple[Store, SyncStatus | None]:
    s = Store()
    repo, token = secret("DATA_REPO"), secret("DATA_TOKEN")
    if repo and token:
        # Permanent storage: load the saved copy and save every change back to it.
        remote = GitHubFile(repo, token, secret("DATA_PATH") or "data.json",
                            secret("DATA_BRANCH") or "main")
        return s, attach(s, remote, SEED_FILE)
    # No permanent storage: Streamlit Cloud wipes the disk on restart, so start
    # again from the committed starting data.
    s.load_seed_if_empty(SEED_FILE)
    return s, None


store, sync = get_store()


def admin_password() -> str | None:
    try:
        if "ADMIN_PASSWORD" in st.secrets:
            return str(st.secrets["ADMIN_PASSWORD"])
    except Exception:  # no secrets.toml at all
        pass
    return os.environ.get("ADMIN_PASSWORD")


def year_plan(year: int, workers, departments, flights) -> dict[date, DayPlan]:
    """The roster for a whole year: hand-edited days as set, the rest suggested."""
    days = [date(year, 1, 1) + timedelta(days=i)
            for i in range((date(year + 1, 1, 1) - date(year, 1, 1)).days)]
    plans = plan_days(days, workers, departments, flights, rest_day_after(), store.list_overrides())
    return {p.day: p for p in plans}


def rest_day_after() -> bool:
    return store.get_setting("rest_day_after", "0") == "1"


def month_days(year: int, month: int) -> list[date]:
    n = calendar.monthrange(year, month)[1]
    return [date(year, month, d) for d in range(1, n + 1)]


def fmt(d: date) -> str:
    return d.strftime("%a %b %d, %Y")


# --------------------------------------------------------------------------- styles
st.markdown(
    """
<style>
table.cal {width:100%; border-collapse:collapse; table-layout:fixed;}
table.cal th {background:#1f3a5f; color:#fff; padding:6px; font-size:0.9rem;}
table.cal td {vertical-align:top; border:1px solid #c9d3df; height:120px; padding:4px;
              font-size:0.78rem; overflow:hidden;}
table.cal td.other {background:#f4f6f8;}
table.cal td.need {background:#fff4e0;}
table.cal td.full {background:#e5f5e8;}
table.cal td.none {background:#eef1f5; color:#7a8594;}
table.cal td.today {outline:3px solid #c8102e; outline-offset:-3px;}
.cal .num {font-weight:700; font-size:0.95rem;}
.cal .badge {display:inline-block; border-radius:8px; padding:0 6px; margin:1px 0;
             font-size:0.72rem; font-weight:600;}
.cal .b-need {background:#c8102e; color:#fff;}
.cal .b-ok {background:#2e7d32; color:#fff;}
.cal .b-none {background:#7a8594; color:#fff;}
.cal .b-fd {background:#1f3a5f; color:#fff;}
.cal .name {display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.cal .pref {font-weight:700;}
.cal .short {color:#c8102e; font-weight:700;}
.yr {display:flex; flex-wrap:wrap; gap:14px;}
.yr table.mini {width:245px; border-collapse:collapse; font-size:0.82rem; table-layout:fixed;}
.yr table.mini caption {font-weight:700; padding:4px 0; color:#1f3a5f;}
.yr table.mini th {color:#55606e; font-weight:600; padding:2px 0;}
.yr table.mini td {text-align:center; padding:3px 0; border:1px solid #fff; border-radius:4px;}
.yr td.need {background:#ffd9a8;}
.yr td.full {background:#cdebd3;}
.yr td.none {background:#e6e9ee; color:#8a94a3;}
.yr td.fd {color:#c8102e; font-weight:800;}
.yr td.mine {background:#1f3a5f; color:#fff; font-weight:800;}
.yr td.today {outline:2px solid #c8102e; outline-offset:-2px;}
.bd {background:#fff; border-radius:12px; overflow:hidden; border:1px solid #dfe5ee;}
.bd .hd {background:#132c4a; color:#fff; padding:12px 14px;}
.bd .hd b {font-size:1.1rem; display:block;}
.bd .hd span {font-size:0.72rem; letter-spacing:.06em; color:#cfe0f5; font-weight:700;}
.bd table {width:100%; border-collapse:separate; border-spacing:0; font-size:0.85rem;}
.bd th {color:#34557a; font-size:0.7rem; letter-spacing:.05em; text-align:center; padding:8px 4px;
        border-bottom:1px solid #dfe5ee;}
.bd th:first-child, .bd td:first-child {text-align:left; padding-left:12px;}
.bd td {text-align:center; padding:6px 4px; color:#1d2b3a; border:0 !important;}
.bd th {border:0 !important; border-bottom:1px solid #dfe5ee !important;}
.bd tr {border:0 !important;}
.bd tr:nth-child(even) td {background:#edf3fa;}
.bd td.tot {font-weight:800; color:#16436f;}
.bd tr.me td {background:#ffe9b3 !important; font-weight:700;}
.bd tr.all td {background:#132c4a !important; color:#fff; font-weight:800;}
.legend span {display:inline-block; padding:1px 8px; border-radius:4px; margin:2px 6px 2px 0;
              font-size:0.8rem;}
</style>
""",
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------- calendar
def render_calendar(year: int, month: int, plans: dict[date, DayPlan],
                    focus: Worker | None, focus_dept: Department | None) -> str:
    today = date.today()
    rows = ["<table class='cal'><tr>" + "".join(f"<th>{d}</th>" for d in HEADER_DAYS) + "</tr>"]
    for week in calendar.Calendar(firstweekday=WEEK_START).monthdatescalendar(year, month):
        cells = []
        for d in week:
            if d.month != month:
                cells.append(f"<td class='other'><span class='num'>{d.day}</span></td>")
                continue
            p = plans[d]
            cls, body = [], [f"<span class='num'>{d.day}</span><br>"]
            if p.flight is None:
                pass
            elif p.needed:
                cls.append("full" if p.shortfall == 0 else "need")
                label = f"✈ Need {p.workers_needed}" + (" ✎" if p.edited else "")
                body.append(f"<span class='badge {'b-ok' if p.shortfall == 0 else 'b-need'}'>{label}</span><br>")
            else:
                cls.append("none")
                body.append("<span class='badge b-none'>No flights</span><br>")
            if focus and focus_dept:
                if worker_on_fire_duty(focus, focus_dept, d, rest_day_after()):
                    body.append(f"<span class='badge b-fd'>🚒 {focus.shift} shift</span><br>")
            if p.flight and p.flight.note:
                body.append(f"<span class='name'><i>{html.escape(p.flight.note)}</i></span>")
            if p.needed:
                for w in p.assigned:
                    star = "★ " if w in p.preferred else ""
                    me = " style='color:#c8102e'" if focus and w.id == focus.id else ""
                    body.append(f"<span class='name{' pref' if star else ''}'{me}>{star}{html.escape(w.name)}</span>")
                if p.shortfall:
                    body.append(f"<span class='name short'>Short {p.shortfall}</span>")
            if d == today:
                cls.append("today")
            cells.append(f"<td class='{' '.join(cls)}'>{''.join(body)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    rows.append("</table>")
    return "".join(rows)


def render_year(year: int, plans: dict[date, DayPlan],
                focus: Worker | None, focus_dept: Department | None) -> str:
    """Twelve small month grids, like a printed yearly shift calendar."""
    today = date.today()
    out = ["<div class='yr'>"]
    for month in range(1, 13):
        rows = [f"<table class='mini'><caption>{calendar.month_name[month]}</caption><tr>"
                + "".join(f"<th>{d[:2]}</th>" for d in HEADER_DAYS) + "</tr>"]
        for week in calendar.Calendar(firstweekday=WEEK_START).monthdatescalendar(year, month):
            cells = []
            for d in week:
                if d.month != month:
                    cells.append("<td></td>")
                    continue
                p = plans[d]
                cls, tip = [], [d.strftime("%a %b %d")]
                if p.needed:
                    cls.append("full" if p.shortfall == 0 else "need")
                    tip.append(f"Flights, need {p.workers_needed}: "
                               + (", ".join(w.name for w in p.assigned) or "nobody available"))
                elif p.flight is not None:
                    cls.append("none")
                    tip.append("No flights")
                if focus:
                    if worker_on_fire_duty(focus, focus_dept, d, rest_day_after()):
                        cls.append("fd")
                        tip.append(f"{focus.name}: fire duty")
                    if focus in p.assigned:
                        cls.append("mine")
                        tip.append(f"{focus.name}: Delta")
                if d == today:
                    cls.append("today")
                cells.append(f"<td class='{' '.join(cls)}' title='{html.escape(' · '.join(tip), quote=True)}'>"
                             f"{d.day}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        rows.append("</table>")
        out.append("".join(rows))
    out.append("</div>")
    return "".join(out)


def render_breakdown(year: int, plans: dict[date, DayPlan], workers: list[Worker],
                     focus: Worker | None) -> str:
    """Per-person count of suggested Delta days: one column per month with flights, plus the year."""
    months = sorted({d.month for d, p in plans.items() if p.needed})
    counts = {w.id: {m: 0 for m in months} for w in workers}
    for d, p in plans.items():
        for w in p.assigned:
            counts[w.id][d.month] += 1
    rows = sorted(workers, key=lambda w: (-sum(counts[w.id].values()), w.name.lower()))
    head = "".join(f"<th>{calendar.month_abbr[m].upper()}</th>" for m in months)
    body = []
    for w in rows:
        c = counts[w.id]
        cls = " class='me'" if focus and w.id == focus.id else ""
        body.append(f"<tr{cls}><td>{html.escape(w.name)}</td>"
                    + "".join(f"<td>{c[m]}</td>" for m in months)
                    + f"<td class='tot'>{sum(c.values())}</td></tr>")
    month_tot = {m: sum(counts[w.id][m] for w in workers) for m in months}
    body.append("<tr class='all'><td>All shifts</td>"
                + "".join(f"<td>{month_tot[m]}</td>" for m in months)
                + f"<td>{sum(month_tot.values())}</td></tr>")
    span = (f"{calendar.month_name[months[0]].upper()}–{calendar.month_name[months[-1]].upper()} {year}"
            if len(months) > 1 else f"{calendar.month_name[months[0]].upper()} {year}")
    return (f"<div class='bd'><div class='hd'><b>Delta shift breakdown</b>"
            f"<span>{span} / {len(workers)} PEOPLE</span></div>"
            f"<table><tr><th>NAME</th>{head}<th>TOTAL</th></tr>{''.join(body)}</table></div>")


def page_calendar() -> None:
    st.title("✈️ RDU Delta Shift Calendar")
    departments = store.list_departments()
    workers = store.list_workers()
    flights = store.list_flight_days()
    depts = {d.id: d for d in departments}

    today = date.today()
    view = st.radio("View", ["Month", "Year"], horizontal=True, label_visibility="collapsed")
    c1, c2, c3 = st.columns([1, 1, 2])
    year = int(c1.number_input("Year", min_value=2000, max_value=2100, value=today.year, step=1))
    month = None
    if view == "Month":
        month = c2.selectbox("Month", range(1, 13), index=today.month - 1,
                             format_func=lambda m: calendar.month_name[m])
    names = ["Everyone"] + [w.name for w in workers]
    who = c3.selectbox("Highlight a worker (shows their fire-department duty days)", names)
    focus = next((w for w in workers if w.name == who), None)
    focus_dept = depts.get(focus.department_id) if focus else None

    # One roster for the whole year, so month and year views always agree.
    year_plans = year_plan(year, workers, departments, flights)

    has_flights = any(p.needed for p in year_plans.values())
    left, right = st.columns([3, 2] if view == "Year" else [5, 2]) if has_flights else (st.container(), None)
    with left:
        if view == "Year":
            st.markdown(
                "<div class='legend'><span style='background:#ffd9a8'>Flights – short</span>"
                "<span style='background:#cdebd3'>Flights – staffed</span>"
                "<span style='background:#e6e9ee'>No flights</span>"
                + ("<span style='color:#c8102e;font-weight:800'>Red number = fire duty</span>"
                   "<span style='background:#1f3a5f;color:#fff'>Your Delta day</span>" if focus else "")
                + "</div>",
                unsafe_allow_html=True,
            )
            st.markdown(render_year(year, year_plans, focus, focus_dept), unsafe_allow_html=True)
            st.caption("Tap or hover over a day to see who's working. Pick a worker above to see "
                       "their fire-duty days and Delta days for the whole year.")
            plans = year_plans
            period = str(year)
        else:
            plans = {d: p for d, p in year_plans.items() if d.month == month}
            period = f"{calendar.month_name[month]} {year}"
            st.markdown(render_calendar(year, int(month), plans, focus, focus_dept), unsafe_allow_html=True)
            st.caption(
                "Orange = flights need workers (still short) · Green = fully staffed · Grey = no flights · "
                "★ = worker asked for this day · ✎ = roster changed by hand (trade) · "
            "🚒 = highlighted worker is on fire-department duty. "
                "Names are the suggested roster: people off fire duty, preferred days first, "
                "then spread evenly."
            )

    if right is not None:
        with right:
            st.markdown(render_breakdown(year, year_plans, workers, focus), unsafe_allow_html=True)
            st.caption(f"Delta days each person is on the suggested roster in {year}. "
                       "One roster listing = one shift.")

    needed = [p for p in plans.values() if p.needed]
    if not needed:
        st.info(f"No flight days that need workers have been entered for {period} yet.")
        return
    st.subheader("Roster for flight days")
    table = pd.DataFrame(
        {
            "Date": [fmt(p.day) for p in needed],
            "Needed": [p.workers_needed for p in needed],
            "Suggested workers": [", ".join(w.name for w in p.assigned) for p in needed],
            "Short": [p.shortfall for p in needed],
            "Others available": [
                ", ".join(w.name for w in p.available if w not in p.assigned) for p in needed
            ],
            "Note": [p.flight.note for p in needed],
        }
    )
    st.dataframe(table, hide_index=True, width="stretch")
    st.download_button(
        "Download roster (CSV)", table.to_csv(index=False).encode(),
        file_name=f"rdu_delta_roster_{period.replace(' ', '_')}.csv", mime="text/csv",
    )

    if focus:
        mine = [p for p in plans.values() if focus in p.assigned]
        st.success(f"{focus.name}: suggested for {len(mine)} Delta day(s) in {period} — "
                   + (", ".join(p.day.strftime("%b %d") for p in mine) or "none"))


# --------------------------------------------------------------------------- breakdown
def page_breakdown() -> None:
    st.title("📊 Shift breakdown")
    departments = store.list_departments()
    workers = store.list_workers()
    flights = store.list_flight_days()
    c1, c2 = st.columns([1, 2])
    year = int(c1.number_input("Year", min_value=2000, max_value=2100,
                               value=date.today().year, step=1, key="bd_year"))
    who = c2.selectbox("Highlight a worker", ["Everyone"] + [w.name for w in workers], key="bd_who")
    focus = next((w for w in workers if w.name == who), None)

    plans = year_plan(year, workers, departments, flights)
    if not any(p.needed for p in plans.values()):
        st.info(f"No flight days that need workers have been entered for {year} yet.")
        return
    st.markdown(render_breakdown(year, plans, workers, focus), unsafe_allow_html=True)
    st.caption(f"Delta days each person is on the suggested roster in {year}. "
               "One roster listing = one shift.")

    months = sorted({d.month for d, p in plans.items() if p.needed})
    rows = []
    for w in workers:
        per = {calendar.month_abbr[m]: sum(1 for d, p in plans.items() if d.month == m and w in p.assigned)
               for m in months}
        rows.append({"Name": w.name, **per, "Total": sum(per.values())})
    df = pd.DataFrame(rows).sort_values(["Total", "Name"], ascending=[False, True])
    st.download_button("Download breakdown (CSV)", df.to_csv(index=False).encode(),
                       file_name=f"rdu_delta_breakdown_{year}.csv", mime="text/csv")


# --------------------------------------------------------------------------- worker sign-up
def page_worker() -> None:
    st.title("👤 Worker sign-up")
    departments = store.list_departments()
    workers = store.list_workers()
    flights = store.list_flight_days()

    choice = st.selectbox("Update an existing entry, or add yourself",
                          ["➕ I'm new"] + [w.name for w in workers])
    existing = next((w for w in workers if w.name == choice), None)
    k = f"w{existing.id if existing else 'new'}"  # fresh widget state per worker

    name = st.text_input("Your name", value=existing.name if existing else "", key=f"{k}_name")
    dept_names = {d.id: d.name for d in departments}
    dept_ids: list[int | None] = [d.id for d in departments] + [None]
    current = existing.department_id if existing else (dept_ids[0] if departments else None)
    dept_id = st.selectbox(
        "Fire department", dept_ids,
        index=dept_ids.index(current) if current in dept_ids else 0,
        format_func=lambda i: dept_names[i] if i is not None else "Not on a fire shift",
        key=f"{k}_dept",
        help="Don't see your department? Ask the administrator to add it.",
    )
    dept = next((d for d in departments if d.id == dept_id), None)
    if dept:
        st.caption(f"Schedule: **{dept.schedule}** — {SCHEDULE_DESCRIPTIONS.get(dept.schedule, '')}")
        shift = st.radio("Your fire-department shift", SHIFTS, horizontal=True,
                         index=SHIFTS.index(existing.shift) if existing and existing.shift else 0,
                         key=f"{k}_shift")
    else:
        shift = None
        st.caption("No fire shift — you'll be scheduled only on the days you pick below.")

    only_days = st.multiselect(
        "Days of the week you're AVAILABLE (leave empty if any day)",
        range(7), default=existing.available_weekdays if existing else [],
        format_func=lambda i: WEEKDAYS[i], key=f"{k}_av",
        help="E.g. Saturday and Sunday for weekend-only. You won't be scheduled on other days.",
    )
    weekdays = st.multiselect(
        "Days of the week you prefer to work at Delta",
        range(7), default=existing.preferred_weekdays if existing else [],
        format_func=lambda i: WEEKDAYS[i], key=f"{k}_wd",
    )

    # Specific flight days this worker could actually work.
    probe = Worker(None, name, dept_id, shift, available_weekdays=list(only_days))
    horizon = date.today() + timedelta(days=180)
    upcoming = [d for d, f in flights.items() if f.needed and date.today() <= d <= horizon]
    open_days = [d for d in upcoming if works_that_weekday(probe, d)
                 and not worker_on_fire_duty(probe, dept, d, rest_day_after())]
    prev_pref = [d for d in (existing.preferred_dates if existing else []) if d in open_days]
    prev_block = [d for d in (existing.unavailable_dates if existing else []) if d in open_days]
    st.markdown(f"**Upcoming flight days you can work** ({len(open_days)} in the next 6 months)")
    if not open_days:
        st.caption("None entered yet — check back after the administrator adds flight days.")
    pref_dates = st.multiselect("Flight days I'd like to work", open_days, default=prev_pref,
                                format_func=fmt, key=f"{k}_pd")
    block_dates = st.multiselect("Flight days I can NOT work", open_days, default=prev_block,
                                 format_func=fmt, key=f"{k}_bd")
    phone = st.text_input("Phone (optional)", value=existing.phone if existing else "", key=f"{k}_ph")
    notes = st.text_area("Notes for the scheduler (optional)",
                         value=existing.notes if existing else "", key=f"{k}_nt")

    clash = set(pref_dates) & set(block_dates)
    if st.button("Save", type="primary"):
        if not name.strip():
            st.error("Please enter your name.")
        elif clash:
            st.error("A day can't be both preferred and unavailable: " + ", ".join(fmt(d) for d in sorted(clash)))
        elif any(w.name.lower() == name.strip().lower() and (not existing or w.id != existing.id) for w in workers):
            st.error("That name is already signed up — pick it from the list above to update it.")
        else:
            # Keep past-dated choices; replace only the window shown on screen.
            old_pref = [d for d in (existing.preferred_dates if existing else []) if d not in open_days]
            old_block = [d for d in (existing.unavailable_dates if existing else []) if d not in open_days]
            store.save_worker(Worker(
                existing.id if existing else None, name, dept_id, shift, list(weekdays),
                old_pref + list(pref_dates), old_block + list(block_dates), phone, notes,
                list(only_days),
            ))
            st.success(f"Saved, {name.strip()}!")
            st.rerun()

    if dept is None:
        return
    # Preview of this worker's next fire-department duty days.
    pattern = pattern_for(dept.schedule, dept.custom_pattern)
    nxt = [date.today() + timedelta(days=i) for i in range(21)]
    st.markdown("**Your next 3 weeks** (🚒 = fire duty)")
    st.markdown(
        " ".join(
            f"`{d.strftime('%a %m/%d')}{' 🚒' if shift_on_duty(d, pattern, dept.anchor_date) == shift else ''}`"
            for d in nxt
        )
    )


# --------------------------------------------------------------------------- admin
def admin_flight_days() -> None:
    st.subheader("Flight days")
    st.caption("Mark which days flights come in and need workers, and which days they don't.")
    with st.form("flights"):
        c1, c2 = st.columns(2)
        start = c1.date_input("From", value=date.today())
        end = c2.date_input("To (same as From for a single day)", value=date.today())
        only = st.multiselect("Only these weekdays (leave empty for every day in the range)",
                              range(7), format_func=lambda i: WEEKDAYS[i])
        status = st.radio("Status", ["Flights — workers needed", "No flights — no workers needed"],
                          horizontal=True)
        c3, c4 = st.columns([1, 3])
        count = c3.number_input("Workers needed", min_value=1, max_value=50, value=2)
        note = c4.text_input("Note (e.g. flight number, report time)")
        if st.form_submit_button("Save days", type="primary"):
            if end < start:
                st.error("'To' is before 'From'.")
            else:
                needed = status.startswith("Flights")
                days, d = [], start
                while d <= end:
                    if not only or d.weekday() in only:
                        days.append(FlightDay(d, needed, int(count), note))
                    d += timedelta(days=1)
                store.save_flight_days(days)
                st.success(f"Saved {len(days)} day(s).")

    flights = store.list_flight_days()
    if not flights:
        return
    show_past = st.checkbox("Show past days")
    rows = [f for d, f in sorted(flights.items()) if show_past or d >= date.today()]
    df = pd.DataFrame({
        "Date": [f.day for f in rows],
        "Weekday": [WEEKDAYS[f.day.weekday()] for f in rows],
        "Status": ["Workers needed" if f.needed else "No flights" for f in rows],
        "Workers needed": [f.workers_needed for f in rows],
        "Note": [f.note for f in rows],
    })
    st.dataframe(df, hide_index=True, width="stretch")
    remove = st.multiselect("Remove days", [f.day for f in rows], format_func=fmt)
    if remove and st.button("Remove selected days"):
        store.delete_flight_days(remove)
        st.rerun()


def admin_roster() -> None:
    st.subheader("Edit roster")
    st.caption(
        "Remove someone, add someone, or record a trade. A changed day keeps your roster "
        "instead of the suggestion and shows ✎ on the calendar. Other days are not affected."
    )
    departments, workers, flights = store.list_departments(), store.list_workers(), store.list_flight_days()
    depts = {d.id: d for d in departments}
    by_id = {w.id: w for w in workers}
    needed_days = sorted(d for d, f in flights.items() if f.needed)
    if not needed_days or not workers:
        st.info("Add flight days and workers first.")
        return
    plans: dict[date, DayPlan] = {}
    for y in sorted({d.year for d in needed_days}):
        plans.update(year_plan(y, workers, departments, flights))
    rosters = {d: [w.id for w in plans[d].assigned] for d in needed_days}

    def conflict(w: Worker, d: date) -> str:
        if worker_on_fire_duty(w, depts.get(w.department_id), d, rest_day_after()):
            return "on fire duty"
        if not works_that_weekday(w, d):
            return f"doesn't work {WEEKDAYS[d.weekday()]}s"
        if d in w.unavailable_dates:
            return "marked this day unavailable"
        return ""

    def save(changes: dict[date, list[int]]) -> None:
        for d, ids in changes.items():
            store.set_override(d, ids)

    upcoming = next((d for d in needed_days if d >= date.today()), needed_days[0])
    t_day, t_trade, t_list = st.tabs(["Change a day", "Trade shifts", "All changes"])

    with t_day:
        day = st.selectbox("Day", needed_days, index=needed_days.index(upcoming), format_func=fmt,
                           key="ed_day")
        p = plans[day]
        st.markdown(f"**{fmt(day)}** · needs {p.workers_needed} · "
                    + ("changed by hand ✎" if p.edited else "suggested"))
        for w in p.assigned:
            c1, c2 = st.columns([4, 1])
            why = conflict(w, day)
            c1.markdown(f"• **{html.escape(w.name)}**" + (f"  ⚠️ {why}" if why else ""))
            if c2.button("Remove", key=f"rm_{day}_{w.id}"):
                save({day: [i for i in rosters[day] if i != w.id]})
                st.rerun()
        if p.shortfall:
            st.warning(f"Short {p.shortfall} {'person' if p.shortfall == 1 else 'people'}.")
        others = sorted((w for w in workers if w not in p.assigned),
                        key=lambda w: (bool(conflict(w, day)), w.name.lower()))
        c1, c2 = st.columns([4, 1])
        add = c1.selectbox(
            "Add someone", [None] + [w.id for w in others], key=f"add_{day}",
            format_func=lambda i: "— pick a person —" if i is None else
            by_id[i].name + (f"  (⚠️ {conflict(by_id[i], day)})" if conflict(by_id[i], day) else ""),
        )
        c2.write("")
        c2.write("")
        if c2.button("Add", disabled=add is None, key=f"addbtn_{day}"):
            save({day: rosters[day] + [add]})
            st.rerun()
        if p.edited and st.button("Undo changes to this day (back to the suggestion)", key=f"undo_{day}"):
            store.clear_override(day)
            st.rerun()

    with t_trade:
        st.caption("Each person works the other's day. If someone is only covering, leave the "
                   "last box as \"none, just covering\". A warning shows if the trade puts someone "
                   "on a day they normally can't work, but you can still save it.")
        on_roster = [w.id for w in workers if any(w.id in r for r in rosters.values())]
        if not on_roster:
            st.info("Nobody is on the roster yet.")
        else:
            a = st.selectbox("Person giving up a day", on_roster, format_func=lambda i: by_id[i].name,
                             key="tr_a")
            a_days = [d for d in needed_days if a in rosters[d]]
            a_day = st.selectbox(f"{by_id[a].name}'s day", a_days, format_func=fmt,
                                 index=next((i for i, d in enumerate(a_days) if d >= date.today()), 0),
                                 key=f"tr_aday_{a}")
            b = st.selectbox("Person taking that day", [w.id for w in workers if w.id != a],
                             format_func=lambda i: by_id[i].name, key=f"tr_b_{a}")
            b_days = [None] + [d for d in needed_days if b in rosters[d] and d != a_day]
            b_day = st.selectbox(
                f"{by_id[b].name}'s day that {by_id[a].name} works in return", b_days,
                format_func=lambda d: "— none, just covering —" if d is None else fmt(d),
                key=f"tr_bday_{a}_{b}",
            )
            warn = []
            if conflict(by_id[b], a_day):
                warn.append(f"{by_id[b].name} — {conflict(by_id[b], a_day)} on {fmt(a_day)}.")
            if b_day and conflict(by_id[a], b_day):
                warn.append(f"{by_id[a].name} — {conflict(by_id[a], b_day)} on {fmt(b_day)}.")
            for w_ in warn:
                st.warning(w_)
            label = (f"Swap: {by_id[b].name} works {a_day:%b %d}, {by_id[a].name} works {b_day:%b %d}"
                     if b_day else f"{by_id[b].name} covers {by_id[a].name} on {a_day:%b %d}")
            if st.button(label, type="primary"):
                try:
                    save(trade(rosters, a, a_day, b, b_day))
                    st.success("Trade saved.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

    with t_list:
        edited = sorted(d for d in store.list_overrides() if d in plans)
        if not edited:
            st.info("No days have been changed by hand.")
        else:
            st.dataframe(pd.DataFrame({
                "Date": [fmt(d) for d in edited],
                "Working": [", ".join(w.name for w in plans[d].assigned) for d in edited],
                "Short": [plans[d].shortfall for d in edited],
            }), hide_index=True, width="stretch")
            undo = st.multiselect("Undo changes on these days", edited, format_func=fmt)
            if undo and st.button("Undo selected"):
                for d in undo:
                    store.clear_override(d)
                st.rerun()


def admin_departments() -> None:
    st.subheader("Fire departments")
    st.caption(
        "Each department has a rotation (24/48, 48/96, 24/24 on the 5/6, or custom) and an "
        "anchor date: a day when **A shift starts** the rotation. Check the 14-day preview "
        "against your real department calendar."
    )
    departments = store.list_departments()
    people = store.list_workers()
    if departments:
        st.dataframe(pd.DataFrame([{
            "Department": d.name, "Schedule": d.schedule,
            **{f"{s} shift": ", ".join(w.name for w in people if w.department_id == d.id and w.shift == s)
               for s in SHIFTS},
        } for d in departments]), hide_index=True, width="stretch")
        st.caption("To move a person to another department or shift, use the Workers tab.")
    options = ["➕ New department"] + [d.name for d in departments]
    choice = st.selectbox("Department", options)
    existing = next((d for d in departments if d.name == choice), None)
    k = f"d{existing.id if existing else 'new'}"
    schedules = list(SCHEDULE_PATTERNS) + ["Custom"]

    name = st.text_input("Department name", value=existing.name if existing else "", key=f"{k}_n")
    schedule = st.selectbox("Schedule", schedules,
                            index=schedules.index(existing.schedule) if existing else 0, key=f"{k}_s")
    st.caption(SCHEDULE_DESCRIPTIONS[schedule])
    custom = None
    if schedule == "Custom":
        custom = st.text_input("Pattern (one letter per day, one full cycle)",
                               value=(existing.custom_pattern or "") if existing else "ABC", key=f"{k}_p")
    anchor = st.date_input("Anchor date — a day A shift begins the cycle",
                           value=existing.anchor_date if existing else date.today(), key=f"{k}_a")

    try:
        pattern = pattern_for(schedule, custom)
        ok = True
    except ValueError as e:
        st.error(str(e))
        ok = False
    if ok:
        prev = [date.today() + timedelta(days=i) for i in range(14)]
        st.dataframe(pd.DataFrame(
            {d.strftime("%a %m/%d"): [shift_on_duty(d, pattern, anchor)] for d in prev},
            index=["On duty"],
        ), width="stretch")

    c1, c2 = st.columns(2)
    if c1.button("Save department", type="primary", disabled=not ok):
        if not name.strip():
            st.error("Enter a department name.")
        elif any(d.name.lower() == name.strip().lower() and (not existing or d.id != existing.id)
                 for d in departments):
            st.error("A department with that name already exists.")
        else:
            store.save_department(Department(
                existing.id if existing else None, name, schedule,
                validate_pattern(custom) if schedule == "Custom" else None, anchor,
            ))
            st.success("Saved.")
            st.rerun()
    if existing and c2.button("Delete department"):
        try:
            store.delete_department(existing.id)
            st.rerun()
        except ValueError as e:
            st.error(str(e))


def admin_workers() -> None:
    st.subheader("Workers")
    st.caption(
        "Click any cell to change it — name, fire department (with its schedule), shift, the days "
        "they can work, phone or notes — then press **Save changes**. Add someone in the empty row "
        "at the bottom. Need a schedule that isn't listed? Add a department on the Fire departments tab."
    )
    workers = store.list_workers()
    departments = store.list_departments()
    for msg in st.session_state.pop("workers_saved", []):
        if msg.startswith("⚠"):
            st.warning(msg)
        else:
            st.success(msg)

    df = pd.DataFrame(worker_table.to_rows(workers, departments),
                      columns=["id", "Name", "Department", "Shift", "Only works", "Prefers", "Phone", "Notes"])
    weekday_opts = list(WEEKDAYS)
    edited = st.data_editor(
        df, key=f"workers_table_{st.session_state.get('workers_rev', 0)}",
        num_rows="add", hide_index=True, width="stretch", height=35 * (len(df) + 2) + 3,
        column_order=["Name", "Department", "Shift", "Only works", "Prefers", "Phone", "Notes"],
        column_config={
            "Name": st.column_config.TextColumn(required=True),
            "Department": st.column_config.SelectboxColumn(
                "Fire department (schedule)", width="large", required=True,
                options=[worker_table.dept_label(d) for d in departments] + [worker_table.NO_DEPT]),
            "Shift": st.column_config.SelectboxColumn(
                options=list(SHIFTS) + [worker_table.NO_SHIFT], width="small", required=True,
                help="A, B or C. Use — for people not on a fire shift."),
            "Only works": st.column_config.MultiselectColumn(
                "Only works (empty = any day)", options=weekday_opts),
            "Prefers": st.column_config.MultiselectColumn("Prefers these days", options=weekday_opts),
        },
    )
    if st.button("Save changes", type="primary", key="save_workers"):
        changed, errors = worker_table.from_rows(edited.to_dict("records"), workers, departments)
        if errors:
            for e in errors:
                st.error(e)
            st.caption("Nothing was saved — fix the rows above and press Save again.")
        elif not changed:
            st.info("No changes to save.")
        else:
            by_id = {d.id: d for d in departments}
            overrides = store.list_overrides()
            msgs = []
            for w in changed:
                store.save_worker(w)
                if w.id is None:
                    continue
                clashes = [d for d, ids in overrides.items() if d >= date.today() and w.id in ids and (
                    worker_on_fire_duty(w, by_id.get(w.department_id), d, rest_day_after())
                    or not works_that_weekday(w, d))]
                if clashes:
                    msgs.append(f"⚠ {w.name} is still on the roster for {len(clashes)} hand-set day(s) that "
                                "clash with the new setting: " + ", ".join(fmt(d) for d in clashes[:8])
                                + (" …" if len(clashes) > 8 else "") + ". Fix them on the ✏️ Edit roster tab.")
            msgs.insert(0, "Saved: " + ", ".join(w.name for w in changed) + ".")
            st.session_state["workers_saved"] = msgs
            # New key = fresh table showing what was saved.
            st.session_state["workers_rev"] = st.session_state.get("workers_rev", 0) + 1
            st.rerun()

    with st.expander("Preferred / can't-work dates (workers set these on the sign-up page)"):
        st.dataframe(pd.DataFrame({
            "Name": [w.name for w in workers],
            "Preferred dates": [", ".join(d.strftime("%m/%d") for d in w.preferred_dates if d >= date.today())
                                for w in workers],
            "Can't work": [", ".join(d.strftime("%m/%d") for d in w.unavailable_dates if d >= date.today())
                           for w in workers],
        }), hide_index=True, width="stretch")

    st.divider()
    gone = st.selectbox("Remove a worker", ["—"] + [w.name for w in workers])
    if gone != "—" and st.button(f"Remove {gone}"):
        store.delete_worker(next(w.id for w in workers if w.name == gone))
        st.rerun()


def admin_settings() -> None:
    st.subheader("Settings")
    rest = st.toggle(
        "Treat the day after a fire shift as unavailable (24-hour shifts end the next morning)",
        value=rest_day_after(),
    )
    if rest != rest_day_after():
        store.set_setting("rest_day_after", "1" if rest else "0")
        st.rerun()

    st.subheader("Data storage")
    if sync is None:
        st.warning(
            "Permanent storage is **not set up**: changes are lost whenever the app restarts. "
            "Follow \"Keep data permanently\" in the README to fix this."
        )
    elif sync.error:
        st.error(sync.error)
    else:
        when = sync.last_saved.strftime("%b %d at %I:%M %p") if sync.last_saved else "not yet this session"
        st.success(f"Saving every change to the private GitHub repo **{sync.where}**. Last saved: {when}.")

    st.subheader("Backup & restore")
    st.caption(
        "A backup is a single file with everything in the app. With permanent storage set up "
        "you don't need it day to day, but it's handy before big changes."
    )
    st.download_button("Download backup (JSON)", store.export_json().encode(),
                       file_name=f"rdu_delta_backup_{date.today()}.json", mime="application/json")
    if SEED_FILE.is_file() and st.button("Replace ALL data with the starting data from GitHub"):
        store.import_json(SEED_FILE.read_text())
        st.success("Starting data loaded.")
        st.rerun()
    up = st.file_uploader("Restore from a backup", type="json")
    if up is not None and st.button("Replace ALL data with this backup", type="primary"):
        try:
            store.import_json(up.getvalue().decode())
            st.success("Restored.")
            st.rerun()
        except Exception as e:  # malformed file
            st.error(f"Could not restore: {e}")


def page_admin() -> None:
    st.title("🔐 Administrator")
    expected = admin_password()
    if not expected:
        st.error(
            "No admin password is configured. Set `ADMIN_PASSWORD` in Streamlit secrets "
            "(app Settings → Secrets on Streamlit Cloud, or `.streamlit/secrets.toml` locally)."
        )
        return
    if not st.session_state.get("is_admin"):
        pw = st.text_input("Admin password", type="password")
        if st.button("Log in"):
            if pw == expected:
                st.session_state["is_admin"] = True
                st.rerun()
            else:
                st.error("Wrong password.")
        return
    if st.sidebar.button("Log out of admin"):
        st.session_state["is_admin"] = False
        st.rerun()
    t0, t1, t2, t3, t4 = st.tabs(["✏️ Edit roster", "Flight days", "Fire departments", "Workers",
                                  "Settings & backup"])
    with t0:
        admin_roster()
    with t1:
        admin_flight_days()
    with t2:
        admin_departments()
    with t3:
        admin_workers()
    with t4:
        admin_settings()


if sync is not None and sync.error and st.session_state.get("is_admin"):
    st.sidebar.error("⚠️ Data is not being saved. See Admin → Settings & backup.")

PAGES = {"📅 Calendar": page_calendar, "📊 Shift breakdown": page_breakdown,
         "👤 Worker sign-up": page_worker, "🔐 Admin": page_admin}
st.sidebar.title("RDU Delta")
PAGES[st.sidebar.radio("Go to", list(PAGES))]()
