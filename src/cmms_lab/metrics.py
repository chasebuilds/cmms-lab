"""Maintenance metrics from the export, each a plain function of the inputs and the policy.

Definitions are modeled on common maintenance KPIs (e.g. SMRP-style definitions); none of
them is an implementation of a standard. Float sums use math.fsum so the numbers are the same
on every Python version.

- PM compliance: PMs due in the window whose grace window has passed, done by the due date
  plus the grace window (a share of the interval, never below a minimum).
- Backlog: remaining estimated hours (estimate less labor logged so far, never below zero) of
  the work orders open at the end of each week, by craft; ready backlog only counts work
  orders with a ready date by then. Crew-weeks divide by the craft's mean available hours
  over the last few weeks.
- MTBF: observed days over failures (corrective and emergency work orders), shown only from
  enough failures. MTTR: mean elapsed hours from start to completion, from the UTC offsets.
- Schedule compliance: scheduled work orders done in the week they were scheduled for.
- Emergency share: emergency labor hours over all labor hours. Planned: labor on work orders
  with a scheduled date that are not emergencies; reactive: the rest.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from cmms_lab.model import WO_TYPES, Inputs, WorkOrder, monday
from cmms_lab.policy import Policy
from cmms_lab.values import median

SCHEDULED_TYPES = ("PM", "CM")


@dataclass(frozen=True)
class PMDue:
    task: str
    asset: str
    craft: str
    due: date
    interval: int
    grace: float
    wo: str
    done: date | None
    status: str  # "on time", "late" or "missed"


def done_day(w: WorkOrder) -> date | None:
    """When the work was done: its completion; a closed work order without one counts on its
    closed date; a cancelled or open one was not done."""
    if w.status == "cancelled":
        return None
    if w.completed:
        return w.completed.date()
    return w.closed if w.status == "closed" else None


def pm_status(due: date, done: date | None, grace: float) -> str:
    if done is None:
        return "missed"
    return "on time" if (done - due).days <= grace else "late"


def pm_dues(inp: Inputs, pol: Policy) -> list[PMDue]:
    """Every PM due in the window whose grace window ends inside it, matched to its work
    order by task and due date. A due date with no work order is missed."""
    by_key: dict[tuple[str, date], list[WorkOrder]] = {}
    for w in inp.wos.values():
        if w.type == "PM" and w.due:
            by_key.setdefault((w.pm_task, w.due), []).append(w)
    out = []
    for t in sorted(inp.tasks.values(), key=lambda x: x.task):
        grace = pol.grace_days(t.interval)
        d = t.first_due
        while d <= inp.end:
            if d >= inp.start and (inp.end - d).days >= grace:
                cands = by_key.get((t.task, d), [])
                done = [x for x in cands if done_day(x)]
                pick = min(done, key=lambda x: (done_day(x), x.wo)) if done else (
                    cands[0] if cands else None)
                day = done_day(pick) if pick else None
                out.append(PMDue(t.task, t.asset, t.craft, d, t.interval, grace,
                                 pick.wo if pick else "", day, pm_status(d, day, grace)))
            d += timedelta(days=t.interval)
    return out


def compliance(dues: list[PMDue]) -> float | None:
    return 100 * sum(1 for d in dues if d.status == "on time") / len(dues) if dues else None


def mean_capacity(inp: Inputs, craft: str, week: date, n: int) -> float:
    weeks = [w for w in inp.weeks if w <= week][-n:]
    return math.fsum(inp.capacity(craft, w) for w in weeks) / len(weeks) if weeks else 0.0


def remaining(w: WorkOrder, d: date) -> float:
    return max(w.est_hours - w.hours_through(d), 0.0)


def weekly_backlog(inp: Inputs, pol: Policy) -> dict[str, list[dict[str, Any]]]:
    """For each craft and week: remaining estimated hours of the work orders open at the end
    of the week (total, ready and PM), and the same in crew-weeks."""
    out: dict[str, list[dict[str, Any]]] = {}
    for craft in inp.crafts:
        wos = [w for w in inp.wos.values() if w.craft == craft]
        rows = []
        for wk in inp.weeks:
            end = wk + timedelta(days=6)
            total, ready, pm = [], [], []
            for w in wos:
                if not w.open_on(end):
                    continue
                r = remaining(w, end)
                total.append(r)
                if w.ready and w.ready <= end:
                    ready.append(r)
                if w.type == "PM":
                    pm.append(r)
            cap = mean_capacity(inp, craft, wk, pol.capacity_avg_weeks)
            t, rd, p = math.fsum(total), math.fsum(ready), math.fsum(pm)
            rows.append({"week": wk, "open": len(total), "total_hours": t, "ready_hours": rd,
                         "pm_hours": p, "capacity": inp.capacity(craft, wk), "mean_capacity": cap,
                         "total_weeks": t / cap if cap else None,
                         "ready_weeks": rd / cap if cap else None,
                         "pm_weeks": p / cap if cap else None})
        out[craft] = rows
    return out


def in_window(inp: Inputs, d: date) -> bool:
    return inp.start <= d <= inp.end


def failures(inp: Inputs) -> dict[str, list[WorkOrder]]:
    """Corrective and emergency work orders created in the window, not cancelled, by asset."""
    out: dict[str, list[WorkOrder]] = {a: [] for a in inp.assets}
    for w in inp.wos.values():
        if w.corrective and w.status != "cancelled" and in_window(inp, w.created_day):
            out[w.asset].append(w)
    for v in out.values():
        v.sort(key=lambda w: (w.created, w.wo))
    return out


def observed_days(inp: Inputs, install_year: int) -> int:
    first = max(inp.start, date(install_year, 1, 1))
    return max((inp.end - first).days + 1, 0)


def mttr_of(wos: list[WorkOrder]) -> tuple[int, float | None]:
    times = [h for h in (w.repair_hours() for w in wos) if h is not None]
    return len(times), (math.fsum(times) / len(times) if times else None)


def reliability(inp: Inputs, pol: Policy) -> list[dict[str, Any]]:
    """Per asset: failures, MTBF in days (or None: too few failures), timed repairs, MTTR in
    hours (or None: too few timed repairs)."""
    fails = failures(inp)
    out = []
    for a in sorted(inp.assets.values(), key=lambda x: x.asset):
        f = fails[a.asset]
        days = observed_days(inp, a.install_year)
        n_rep, mttr = mttr_of(f)
        out.append({"asset": a.asset, "class": a.cls, "criticality": a.criticality,
                    "area": a.area, "failures": len(f),
                    "emergencies": sum(1 for w in f if w.type == "EMERGENCY"),
                    "observed_days": days,
                    "mtbf_days": days / len(f) if len(f) >= pol.mtbf_min_failures and days
                    else None,
                    "repairs": n_rep,
                    "mttr_hours": mttr if n_rep >= pol.mttr_min_repairs else None})
    return out


def class_reliability(inp: Inputs, pol: Policy) -> list[dict[str, Any]]:
    """Per asset class, pooled: observed asset-days over all failures, and the mean of every
    timed repair."""
    fails = failures(inp)
    out = []
    for cls in sorted({a.cls for a in inp.assets.values()}):
        members = [a for a in inp.assets.values() if a.cls == cls]
        f = [w for a in members for w in fails[a.asset]]
        days = sum(observed_days(inp, a.install_year) for a in members)
        n_rep, mttr = mttr_of(f)
        out.append({"class": cls, "assets": len(members), "failures": len(f),
                    "observed_days": days,
                    "mtbf_days": days / len(f) if len(f) >= pol.mtbf_min_failures and days
                    else None,
                    "repairs": n_rep,
                    "mttr_hours": mttr if n_rep >= pol.mttr_min_repairs else None})
    return out


def repeat_chains(inp: Inputs, pol: Policy) -> list[dict[str, Any]]:
    """Runs of failures on one asset with one failure code, each within repeat_days of the
    one before; runs of at least repeat_min_failures. Blank codes never chain."""
    fails = failures(inp)
    out = []
    for asset in sorted(fails):
        by_code: dict[str, list[WorkOrder]] = {}
        for w in fails[asset]:
            if w.failure_code:
                by_code.setdefault(w.failure_code, []).append(w)
        for code in sorted(by_code):
            seq = by_code[code]
            run = [seq[0]]
            for w in seq[1:]:
                if (w.created_day - run[-1].created_day).days <= pol.repeat_days:
                    run.append(w)
                    continue
                if len(run) >= pol.repeat_min_failures:
                    out.append(_chain(asset, code, run))
                run = [w]
            if len(run) >= pol.repeat_min_failures:
                out.append(_chain(asset, code, run))
    return out


def _chain(asset: str, code: str, run: list[WorkOrder]) -> dict[str, Any]:
    gaps = [(b.created_day - a.created_day).days for a, b in zip(run, run[1:], strict=False)]
    return {"asset": asset, "code": code, "wos": [w.wo for w in run],
            "days": [w.created_day for w in run], "gaps": gaps,
            "causes": [w.cause_code for w in run]}


def scheduled_done(w: WorkOrder, end: date) -> bool:
    d = done_day(w)
    return d is not None and d <= end


def schedule_weeks(inp: Inputs, pol: Policy) -> list[dict[str, Any]]:
    """Per week: PM and corrective work orders scheduled in that week and how many were done
    by the week's end. Emergencies are never scheduled work, and projects run over several
    weeks, so neither is judged."""
    by_week: dict[date, list[WorkOrder]] = {wk: [] for wk in inp.weeks}
    for w in inp.wos.values():
        if w.scheduled and w.type in SCHEDULED_TYPES and monday(w.scheduled) in by_week:
            by_week[monday(w.scheduled)].append(w)
    out = []
    for wk in inp.weeks:
        end = wk + timedelta(days=6)
        wos = sorted(by_week[wk], key=lambda w: w.wo)
        done = [w for w in wos if scheduled_done(w, end)]
        n = len(wos)
        out.append({"week": wk, "scheduled": n, "done": len(done),
                    "pct": 100 * len(done) / n if n else None,
                    "judged": n >= pol.schedule_min_wos,
                    "not_done": [w.wo for w in wos if w not in done]})
    return out


def planned(w: WorkOrder) -> bool:
    """Planned work: a scheduled date and not an emergency. Everything else is reactive."""
    return w.type != "EMERGENCY" and w.scheduled is not None


def month_of(d: date) -> str:
    return d.strftime("%Y-%m")


def months(inp: Inputs) -> list[str]:
    out, d = [], inp.start.replace(day=1)
    while d <= inp.end:
        out.append(month_of(d))
        d = (d + timedelta(days=32)).replace(day=1)
    return out


def monthly_labor(inp: Inputs) -> list[dict[str, Any]]:
    """Per month of labor dates: hours in all, by work type, emergency, planned, reactive."""
    acc: dict[str, dict[str, list[float]]] = {
        m: {k: [] for k in ("all", "emergency", "planned", "reactive", *WO_TYPES)}
        for m in months(inp)}
    for x in inp.labor:
        if not in_window(inp, x.day):
            continue
        w = inp.wos[x.wo]
        a = acc[month_of(x.day)]
        a["all"].append(x.hours)
        a[w.type].append(x.hours)
        a["planned" if planned(w) else "reactive"].append(x.hours)
        if w.type == "EMERGENCY":
            a["emergency"].append(x.hours)
    out = []
    for m, a in acc.items():
        s = {k: math.fsum(v) for k, v in a.items()}
        out.append({"month": m, "hours": s["all"], "emergency": s["emergency"],
                    "planned": s["planned"], "reactive": s["reactive"],
                    "by_type": {k: s[k] for k in WO_TYPES},
                    "emergency_pct": 100 * s["emergency"] / s["all"] if s["all"] else None})
    return out


def monthly_counts(inp: Inputs) -> dict[str, dict[str, int]]:
    """Work orders created per month, by type."""
    out = {m: dict.fromkeys(WO_TYPES, 0) for m in months(inp)}
    for w in inp.wos.values():
        if in_window(inp, w.created_day):
            out[month_of(w.created_day)][w.type] += 1
    return out


def open_past_target(inp: Inputs, pol: Policy) -> dict[int, list[tuple[WorkOrder, int]]]:
    """Work orders still open at the end of the data and older than their priority's
    target, oldest first, by priority."""
    out: dict[int, list[tuple[WorkOrder, int]]] = {}
    for w in inp.wos.values():
        if w.status == "cancelled" or not w.open_on(inp.end):
            continue
        age = (inp.end - w.created_day).days
        if age > pol.target_days(w.priority):
            out.setdefault(w.priority, []).append((w, age))
    for v in out.values():
        v.sort(key=lambda x: (-x[1], x[0].wo))
    return dict(sorted(out.items()))


def capacity_median(inp: Inputs, craft: str) -> float:
    return median([inp.capacity(craft, wk) for wk in inp.weeks])


def labor_by_craft(inp: Inputs) -> dict[str, float]:
    return {c: math.fsum(x.hours for x in inp.labor if x.craft == c and in_window(inp, x.day))
            for c in inp.crafts}
