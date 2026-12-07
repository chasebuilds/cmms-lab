"""The rules. Each one reads the metrics and returns findings: one rule on one subject (an
asset, a craft, the plant, a priority or a file), with the work orders it counts, the period
it covers and a sentence of what the data shows.

Nothing here names an asset, a craft or a date from the demo: every rule is plain code over
whatever export it is given.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from cmms_lab.metrics import (
    PMDue,
    compliance,
    failures,
    monthly_labor,
    open_past_target,
    pm_dues,
    repeat_chains,
    schedule_weeks,
    weekly_backlog,
)
from cmms_lab.model import Inputs, WorkOrder
from cmms_lab.policy import Policy
from cmms_lab.rules import RULES
from cmms_lab.values import join, median, num, plural

SHOW = 8  # work order ids printed in a data-quality finding before "and N more"


@dataclass
class Finding:
    rule: str
    subject: str
    kind: str  # asset, craft, plant, priority or file
    asset: str = ""
    wos: tuple[str, ...] = ()
    events: int = 0
    first: date | None = None
    last: date | None = None
    text: str = ""
    detail: dict[str, Any] = field(default_factory=dict)
    hours: float = 0.0

    @property
    def title(self) -> str:
        return RULES[self.rule].title

    @property
    def severity(self) -> str:
        return RULES[self.rule].severity

    @property
    def causes(self) -> tuple[str, ...]:
        return RULES[self.rule].causes


@dataclass
class Context:
    dues: list[PMDue]
    backlog: dict[str, list[dict[str, Any]]]
    schedule: list[dict[str, Any]]
    monthly: list[dict[str, Any]]
    chains: list[dict[str, Any]]
    failures: dict[str, list[WorkOrder]]
    open_late: dict[int, list[tuple[WorkOrder, int]]]


def context(inp: Inputs, pol: Policy) -> Context:
    return Context(pm_dues(inp, pol), weekly_backlog(inp, pol), schedule_weeks(inp, pol),
                   monthly_labor(inp), repeat_chains(inp, pol), failures(inp),
                   open_past_target(inp, pol))


def _ids(wos: list[str]) -> str:
    shown = ", ".join(wos[:SHOW])
    return shown + (f" and {len(wos) - SHOW} more" if len(wos) > SHOW else "")


def cm001(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    out = []
    for asset in sorted(inp.assets):
        dues = [d for d in ctx.dues if d.asset == asset]
        pct = compliance(dues)
        if len(dues) < pol.pm_min_due or pct is None or pct >= pol.pm_compliance_min_pct:
            continue
        bad = sorted((d for d in dues if d.status != "on time"), key=lambda d: (d.due, d.task))
        late = sum(1 for d in bad if d.status == "late")
        windows = []
        for t in sorted({(d.task, d.interval, d.grace) for d in dues}):
            windows.append(f"{t[0]} every {t[1]} days, {num(t[2])} days")
        text = (f"{len(bad)} of {len(dues)} PMs due were not done on time ({late} late, "
                f"{len(bad) - late} missed): PM compliance {num(pct)}% against a target of "
                f"{num(pol.pm_compliance_min_pct, 0)}%. Not on time from the PM due "
                f"{bad[0].due} to the one due {bad[-1].due}. On time means done by the due date "
                f"plus the grace window ({num(pol.pm_grace_pct, 0)}% of the interval, at least "
                f"{num(pol.pm_grace_min_days, 0)} day): {'; '.join(windows)}")
        out.append(Finding("CM001", asset, "asset", asset,
                           tuple(sorted({d.wo for d in bad if d.wo})), len(bad), bad[0].due,
                           bad[-1].due, text,
                           {"due": len(dues), "late": late, "missed": len(bad) - late,
                            "compliance_pct": pct}))
    return out


def cm002(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    out = []
    win = pol.emergency_window_days
    for asset in sorted(inp.assets):
        ems = [w for w in ctx.failures[asset] if w.type == "EMERGENCY"]
        bad = sorted({d.due for d in ctx.dues if d.asset == asset and d.status != "on time"})
        best = None
        for d in bad:
            after = [w for w in ems if d < w.created_day <= d + timedelta(days=win)]
            before = [w for w in ems if w.created_day <= d]
            days_before = (d - inp.start).days + 1
            expected = len(before) * win / days_before
            if len(after) >= pol.emergency_after_min and \
                    len(after) >= pol.emergency_rise_ratio * expected:
                if best is None or len(after) > len(best[1]):
                    best = (d, after, len(before), days_before, expected)
        if not best:
            continue
        d, after, nb, days_before, expected = best
        lag = (after[0].created_day - d).days
        text = (f"{len(after)} emergency work orders in the {win} days after the PM due {d} "
                f"was missed or late, against {num(expected)} expected at the asset's own rate "
                f"before it ({plural(nb, 'emergency', 'emergencies')} in {days_before} days). "
                f"The first came on {after[0].created_day}, {lag} days after that due date")
        out.append(Finding("CM002", asset, "asset", asset, tuple(w.wo for w in after),
                           len(after), d, after[-1].created_day, text,
                           {"missed_due": d, "after": len(after), "before": nb,
                            "days_before": days_before, "expected": expected, "lag_days": lag}))
    return out


def cm003(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for c in ctx.chains:
        grouped.setdefault((c["asset"], c["code"]), []).append(c)
    out = []
    for (asset, code), chains in sorted(grouped.items()):
        wos = [w for c in chains for w in c["wos"]]
        days = [d for c in chains for d in c["days"]]
        gaps = [g for c in chains for g in c["gaps"]]
        text = (f"{len(wos)} failures coded {code}, each within {pol.repeat_days} days of the "
                f"one before, in {plural(len(chains), 'chain')}, from {days[0]} to {days[-1]}; "
                f"median {num(median([float(g) for g in gaps]), 0)} days apart. The repairs "
                "closed and the same failure came back")
        out.append(Finding("CM003", f"{asset} {code}", "asset", asset, tuple(wos), len(wos),
                           days[0], days[-1], text,
                           {"code": code, "chains": len(chains), "gaps": gaps,
                            "causes": [x for c in chains for x in c["causes"]]}))
    return out


def runs(flags: list[bool]) -> list[tuple[int, int]]:
    """(start, length) of each run of True."""
    out, i = [], 0
    while i < len(flags):
        if flags[i]:
            j = i
            while j < len(flags) and flags[j]:
                j += 1
            out.append((i, j - i))
            i = j
        else:
            i += 1
    return out


def cm004(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    out = []
    for craft, rows in sorted(ctx.backlog.items()):
        flags = [r["total_weeks"] is not None and r["total_weeks"] > pol.backlog_max_weeks
                 for r in rows]
        long = [(s, n) for s, n in runs(flags) if n >= pol.backlog_min_run]
        if not long:
            continue
        above = sum(flags)
        s0, n0 = max(long, key=lambda x: (x[1], -x[0]))
        peak = max(rows, key=lambda r: (r["total_weeks"] or 0, r["week"]))
        first = rows[long[0][0]]["week"]
        last_run = long[-1]
        last = rows[last_run[0] + last_run[1] - 1]["week"] + timedelta(days=6)
        text = (f"Total backlog above {num(pol.backlog_max_weeks)} crew-weeks at the end of "
                f"{above} of {len(rows)} weeks; the longest run is {n0} weeks from the week of "
                f"{rows[s0]['week']}. Peak {num(peak['total_weeks'])} crew-weeks "
                f"({num(peak['total_hours'], 0)} estimated hours over a mean "
                f"{num(peak['mean_capacity'], 0)} available hours a week) in the week of "
                f"{peak['week']}, of which ready backlog {num(peak['ready_weeks'] or 0)} "
                "crew-weeks")
        out.append(Finding("CM004", craft, "craft", "", (), above, first, last, text,
                           {"weeks_above": above, "longest_run": n0,
                            "peak_weeks": peak["total_weeks"], "peak_week": peak["week"]}))
    return out


def cm005(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    judged = [m for m in ctx.monthly if m["hours"] >= pol.emergency_share_min_hours]
    hot = [m for m in judged if m["emergency_pct"] > pol.emergency_share_max_pct]
    if not hot:
        return []
    names = {m["month"] for m in hot}
    wos = sorted({x.wo for x in inp.labor if x.day.strftime("%Y-%m") in names
                  and inp.wos[x.wo].type == "EMERGENCY"})
    alls = math.fsum(m["hours"] for m in ctx.monthly)
    em = math.fsum(m["emergency"] for m in ctx.monthly)
    shown = [m["month"] + " " + num(m["emergency_pct"]) + "%" for m in hot]
    text = (f"Emergency share of labor hours above {num(pol.emergency_share_max_pct, 0)}% in "
            f"{plural(len(hot), 'month')} of {len(judged)} judged (months with at least "
            f"{num(pol.emergency_share_min_hours, 0)} labor hours): {join(shown)}. Over the "
            f"whole window it is {num(100 * em / alls if alls else 0)}%")
    ids = set(wos)
    first = min((x.day for x in inp.labor if x.wo in ids), default=None)
    last = max((x.day for x in inp.labor if x.wo in ids), default=None)
    return [Finding("CM005", "plant", "plant", "", tuple(wos), len(hot), first, last, text,
                    {"months": [m["month"] for m in hot]})]


def cm006(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    judged = [w for w in ctx.schedule if w["judged"]]
    low = [w for w in judged if w["pct"] < pol.schedule_compliance_min_pct]
    if len(low) < pol.schedule_min_weeks:
        return []
    wos = sorted({x for w in low for x in w["not_done"]})
    n = sum(w["scheduled"] for w in ctx.schedule)
    done = sum(w["done"] for w in ctx.schedule)
    shown = [f"week of {w['week']} {num(w['pct'], 0)}%" for w in low[:10]]
    more = f" and {len(low) - 10} more" if len(low) > 10 else ""
    text = (f"Schedule compliance below {num(pol.schedule_compliance_min_pct, 0)}% in "
            f"{len(low)} of {len(judged)} judged weeks (weeks with at least "
            f"{pol.schedule_min_wos} scheduled work orders): {', '.join(shown)}{more}. Over "
            f"the window {num(100 * done / n if n else 0)}% of scheduled work orders were done "
            "in their scheduled week")
    return [Finding("CM006", "plant", "plant", "", tuple(wos), len(low), low[0]["week"],
                    low[-1]["week"] + timedelta(days=6), text,
                    {"weeks": [w["week"] for w in low]})]


def cm007(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    out = []
    for pri, items in ctx.open_late.items():
        crafts: dict[str, int] = {}
        for w, _ in items:
            crafts[w.craft] = crafts.get(w.craft, 0) + 1
        oldest, age = items[0]
        text = (f"{plural(len(items), 'work order')} open past the {pol.target_days(pri)}-day "
                f"target for priority {pri} at the end of the data ({inp.end}); the oldest is "
                f"{oldest.wo} on {oldest.asset}, {age} days old. By craft: "
                + ", ".join(f"{k} {v}" for k, v in sorted(crafts.items())))
        days = sorted(w.created_day for w, _ in items)
        out.append(Finding("CM007", f"priority {pri}", "priority", "",
                           tuple(sorted(w.wo for w, _ in items)), len(items), days[0], days[-1],
                           text, {"priority": pri, "by_craft": crafts}))
    return out


def _data(rule: str, wos: list[WorkOrder], what: str, extra: str = "") -> list[Finding]:
    if not wos:
        return []
    ids = sorted(w.wo for w in wos)
    days = sorted(w.created_day for w in wos)
    text = f"{plural(len(ids), 'work order')} {what}: {_ids(ids)}{extra}"
    return [Finding(rule, "work_orders.csv", "file", "", tuple(ids), len(ids), days[0], days[-1],
                    text)]


def data_rules(inp: Inputs, pol: Policy, ctx: Context) -> list[Finding]:
    wos = list(inp.wos.values())
    out = _data("CM008", [w for w in wos if w.completed and w.completed < w.created],
                "completed before they were created")
    out += _data("CM009", [w for w in wos if w.corrective and w.status == "closed"
                           and not w.failure_code], "closed as corrective work with no failure "
                 "code, so they drop out of repeat-failure checks")
    out += _data("CM010", [w for w in wos if w.corrective and w.status == "closed"
                           and w.completed and not w.hours], "closed as completed corrective "
                 "work with no labor hours booked")
    lag = [w for w in wos if w.status == "closed" and w.closed and w.last_labor
           and (w.closed - w.last_labor).days > pol.close_lag_days]
    lags = [float((w.closed - w.last_labor).days) for w in lag  # type: ignore[operator]
            if w.closed and w.last_labor]
    out += _data("CM011", lag, f"closed more than {pol.close_lag_days} days after the last "
                 "labor on them",
                 f"; median lag {num(median(lags), 0)} days, longest {num(max(lags), 0)}"
                 if lags else "")
    out += _data("CM012", [w for w in wos if w.status == "closed" and not w.completed],
                 "closed with no completion date; repair time cannot be measured and their "
                 "closed date stands in for the completion")
    by_file: dict[str, list[int]] = {}
    for i in inp.issues:
        by_file.setdefault(i.file, []).append(i.line)
    for f, lines in sorted(by_file.items()):
        texts = [f"line {i.line}: {i.text}" for i in inp.issues if i.file == f]
        out.append(Finding("CM013", f, "file", "", (), len(lines), None, None,
                           f"{plural(len(lines), 'row')} left out: " + "; ".join(texts[:SHOW])
                           + (f" and {len(texts) - SHOW} more" if len(texts) > SHOW else "")))
    return out


DETECTORS = (cm001, cm002, cm003, cm004, cm005, cm006, cm007, data_rules)


def detect(inp: Inputs, pol: Policy) -> tuple[Context, list[Finding]]:
    ctx = context(inp, pol)
    out: list[Finding] = []
    for fn in DETECTORS:
        out += fn(inp, pol, ctx)
    for f in out:
        f.hours = math.fsum(inp.wos[w].hours for w in f.wos)
    return ctx, out
