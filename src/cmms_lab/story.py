"""Story finder: the findings that explain themselves when read together with the rest of the
export.

Nothing here names an asset, a craft or a date. Three kinds of story are looked for, each
picked from the findings by plain rules and told from what the data shows:

- PMs that stopped being done on time, then emergency work on the same asset: the CM002
  finding with the most emergencies, with the crew capacity of the PM's craft around the
  first missed PM and the share of later PMs that were still missed (rarely all of them).
- A fix that does not hold: the CM003 finding with the longest chain of one failure code,
  with the gaps between failures, the cause codes recorded and what happened after.
- A craft whose backlog grows: the CM004 finding with the most weeks above the limit, with
  the two halves of the window compared on capacity and incoming work.

Each story needs at least story.min_events events and carries the series for its chart.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from cmms_lab.detect import Finding
from cmms_lab.metrics import PMDue, capacity_median, month_of, months
from cmms_lab.model import monday
from cmms_lab.values import median, num, plural

if TYPE_CHECKING:
    from cmms_lab.analysis import Analysis

LOOKBACK_WEEKS = 8  # weeks of crew capacity read before a first missed PM


def _mean(xs: list[float]) -> float:
    return math.fsum(xs) / len(xs) if xs else 0.0


def _best(an: Analysis, rule: str) -> Finding | None:
    cands = [f for f in an.findings if f.rule == rule
             and f.events >= an.policy.story_min_events]
    return max(cands, key=lambda f: (f.events, f.hours, f.subject), default=None)


def _causes(f: Finding) -> str:
    return " Likely causes to check: " + "; ".join(f.causes) + "."


def run_start(dues: list[PMDue], last: date) -> date:
    """The earliest PM that was not on time such that, from it to `last`, at least half of
    the asset's PMs were not on time: where the run of missed PMs began."""
    bad = [d.due for d in dues if d.status != "on time" and d.due <= last]
    start = last
    for s in sorted(bad, reverse=True):
        span = [d for d in dues if s <= d.due <= last]
        if 2 * sum(1 for d in span if d.status != "on time") >= len(span):
            start = s
    return start


def pm_story(an: Analysis) -> dict[str, Any] | None:
    f = _best(an, "CM002")
    if not f:
        return None
    inp, pol, ctx = an.inputs, an.policy, an.ctx
    a = inp.assets[f.asset]
    dues = sorted((d for d in ctx.dues if d.asset == f.asset), key=lambda d: (d.due, d.task))
    d0 = run_start(dues, f.detail["missed_due"])
    span = [d for d in dues if d0 <= d.due <= f.detail["missed_due"]]
    bad = [d for d in span if d.status != "on time"]
    before = [d for d in dues if d.due < d0]
    craft = Counter(d.craft for d in bad).most_common(1)[0][0]
    med = capacity_median(inp, craft)
    wk0 = monday(d0)
    weeks = [w for w in inp.weeks if wk0 - timedelta(weeks=LOOKBACK_WEEKS - 1) <= w <= wk0]
    shares = [100 * inp.capacity(craft, w) / med for w in weeks] if med else []
    dips = [s for s in shares if s < pol.story_dip_pct]
    first_em = min(w.created_day for w in ctx.failures[f.asset]
                   if w.type == "EMERGENCY" and w.created_day > d0)
    text =(f"{f.asset} ({a.description}, {a.cls}, criticality {a.criticality}): PMs stopped "
            f"being done on time from the one due {d0}. {len(bad)} of the {len(span)} PMs due "
            f"from then to {f.detail['missed_due']} were missed or late")
    if before:
        on = sum(1 for d in before if d.status == "on time")
        text += f", against {on} of {len(before)} on time before"
    text += "."
    if shares:
        text += (f" {craft} crew capacity was below {num(pol.story_dip_pct, 0)}% of its median "
                 f"({num(med, 0)} available hours a week) in {len(dips)} of the "
                 f"{len(shares)} weeks up to {d0}, at its lowest {num(min(shares), 0)}%.")
    text += (f" Emergency work orders followed: the first on {first_em}, "
             f"{(first_em - d0).days} days after that first missed PM, and "
             f"{f.detail['after']} in the {pol.emergency_window_days} days after the PM due "
             f"{f.detail['missed_due']} against {num(f.detail['expected'])} expected at the "
             f"asset's own rate before. Labor on those emergencies: {num(f.hours)} hours."
             ) + _causes(f)
    labels = months(inp)
    due_n = dict.fromkeys(labels, 0)
    on_n = dict.fromkeys(labels, 0)
    em_n = dict.fromkeys(labels, 0)
    for d in dues:
        due_n[month_of(d.due)] += 1
        on_n[month_of(d.due)] += d.status == "on time"
    for w in ctx.failures[f.asset]:
        if w.type == "EMERGENCY":
            em_n[month_of(w.created_day)] += 1
    chart = {"title": "PMs due, PMs done on time and emergency work orders by month, count",
             "labels": labels, "unit": "",
             "series": [("PMs due", [float(due_n[m]) for m in labels]),
                        ("PMs done on time", [float(on_n[m]) for m in labels]),
                        ("Emergency work orders", [float(em_n[m]) for m in labels])],
             "what": "Each value is a count of work orders in the month: PMs by due date, "
                     "emergencies by the date they were raised."}
    return {"kind": "pm", "rule": f.rule, "subject": f.asset, "title": f.title,
            "first_day": d0, "last_day": f.last, "first_emergency": first_em,
            "missed_due": f.detail["missed_due"], "events": f.events, "checked": len(span),
            "missed": len(bad), "share_pct": 100 * len(bad) / len(span) if span else 0.0,
            "craft": craft, "dip_weeks": len(dips), "lowest_capacity_pct": min(shares, default=0),
            "text": text, "chart": chart}


def repeat_story(an: Analysis) -> dict[str, Any] | None:
    f = _best(an, "CM003")
    if not f:
        return None
    inp, pol, ctx = an.inputs, an.policy, an.ctx
    a = inp.assets[f.asset]
    code = f.detail["code"]
    first, last = f.first or inp.start, f.last or inp.end
    all_f = [w for w in ctx.failures[f.asset] if first <= w.created_day <= last]
    causes = Counter(c or "blank" for c in f.detail["causes"])
    gaps = f.detail["gaps"]
    text = (f"{f.asset} ({a.description}, {a.cls}, criticality {a.criticality}): {f.events} "
            f"failures coded {code} from {first} to {last}, median "
            f"{num(median([float(g) for g in gaps]), 0)} days apart (from {min(gaps)} to "
            f"{max(gaps)}). They are {f.events} of the {len(all_f)} failures on the asset in "
            f"that span. Each repair was closed and the failure came back: a fix that does "
            f"not hold. Cause codes recorded: "
            + ", ".join(f"{k} {v}" for k, v in sorted(causes.items(), key=lambda x: (-x[1], x[0])))
            + f". Labor on the chain: {num(f.hours)} hours.")
    later = [w for w in ctx.failures[f.asset] if w.failure_code == code
             and w.created_day > last]
    projects = [w for w in inp.wos.values() if w.asset == f.asset and w.type == "PROJECT"
                and w.completed and first <= w.completed.date()
                <= last + timedelta(days=pol.repeat_days)]
    if projects:
        p = min(projects, key=lambda w: (w.completed, w.wo))
        text += f" A project work order on the asset was completed on {p.completed.date()}."
    tail = (inp.end - last).days
    text += (f" No failure with this code in the {tail} days after the last one."
             if not later else f" {plural(len(later), 'later failure')} with this code came "
             f"more than {pol.repeat_days} days apart.") + _causes(f)
    chain = sorted((w for w in ctx.failures[f.asset] if w.wo in set(f.wos)),
                   key=lambda w: (w.created, w.wo))
    labels = [str(w.created_day) for w in chain]
    gap_series: list[float | None] = [None] + [float(g) for g in
                                               _gaps([w.created_day for w in chain])]
    chart = {"title": f"Days since the previous {code} failure, at each failure",
             "labels": labels, "unit": " d",
             "series": [("Days since the previous one", gap_series),
                        (f"Repeat window, {pol.repeat_days} days",
                         [float(pol.repeat_days)] * len(labels))],
             "what": "Each value is the number of days between one failure with this code "
                     "and the one before it on the same asset."}
    return {"kind": "repeat", "rule": f.rule, "subject": f.subject, "title": f.title,
            "first_day": first, "last_day": last, "events": f.events, "checked": len(all_f),
            "share_pct": 100 * f.events / len(all_f) if all_f else 0.0, "code": code,
            "text": text, "chart": chart}


def _gaps(days: list[date]) -> list[int]:
    return [(b - a).days for a, b in zip(days, days[1:], strict=False)]


def backlog_story(an: Analysis) -> dict[str, Any] | None:
    f = _best(an, "CM004")
    if not f:
        return None
    inp, pol, ctx = an.inputs, an.policy, an.ctx
    craft = f.subject
    rows = ctx.backlog[craft]
    half = len(rows) // 2
    split = rows[half]["week"]
    tw = [r["total_weeks"] or 0.0 for r in rows]
    cross = next(i for i, r in enumerate(rows) if r["week"] == f.first)
    after = tw[cross:]
    above = sum(1 for x in after if x > pol.backlog_max_weeks)
    cap1 = _mean([r["capacity"] for r in rows[:half]])
    cap2 = _mean([r["capacity"] for r in rows[half:]])
    wos = [w for w in inp.wos.values() if w.craft == craft
           and inp.start <= w.created_day <= inp.end]
    in1 = math.fsum(w.est_hours for w in wos if w.created_day < split) / half
    in2 = math.fsum(w.est_hours for w in wos if w.created_day >= split) / (len(rows) - half)
    proj2 = math.fsum(w.est_hours for w in wos if w.created_day >= split
                      and w.type == "PROJECT") / (len(rows) - half)
    peak = max(rows, key=lambda r: (r["total_weeks"] or 0, r["week"]))
    text = (f"{craft} backlog: a mean of {num(_mean(tw[:half]))} crew-weeks in the first half "
            f"of the window and {num(_mean(tw[half:]))} in the second (from the week of "
            f"{split}). It passed {num(pol.backlog_max_weeks)} crew-weeks in the week of "
            f"{f.first} and was above it at the end of {above} of the {len(after)} weeks "
            f"from then on, peaking at {num(peak['total_weeks'])} crew-weeks in the week of "
            f"{peak['week']}. Available {craft} hours went from {num(cap1, 0)} a week in the "
            f"first half to {num(cap2, 0)} in the second, while estimated hours of new {craft} "
            f"work went from {num(in1, 0)} a week to {num(in2, 0)} ({num(proj2, 0)} of them "
            f"project work). At the peak, {num(peak['ready_weeks'] or 0)} of the "
            f"{num(peak['total_weeks'])} crew-weeks were ready to schedule.") + _causes(f)
    labels = [r["week"].strftime("%m-%d") for r in rows]
    chart = {"title": f"{craft} backlog by week, crew-weeks", "labels": labels, "unit": "",
             "series": [("Total backlog", [r["total_weeks"] for r in rows]),
                        ("Ready backlog", [r["ready_weeks"] for r in rows]),
                        (f"Limit, {num(pol.backlog_max_weeks)} crew-weeks",
                         [float(pol.backlog_max_weeks)] * len(rows))],
             "what": "Each value is the remaining estimated hours of open work at the end of "
                     "the week divided by the craft's mean available hours a week."}
    return {"kind": "backlog", "rule": f.rule, "subject": craft, "title": f.title,
            "first_day": f.first, "last_day": f.last, "events": f.events,
            "checked": len(after), "share_pct": 100 * above / len(after) if after else 0.0,
            "first_half_weeks": _mean(tw[:half]), "second_half_weeks": _mean(tw[half:]),
            "text": text, "chart": chart}


def find_stories(an: Analysis) -> list[dict[str, Any]]:
    return [s for s in (pm_story(an), repeat_story(an), backlog_story(an)) if s]
