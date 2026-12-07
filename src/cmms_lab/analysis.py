"""Findings in review order, per-asset and per-craft summaries, headline totals and stories.

Labor hours are never added across findings. A work order can sit in several findings (an
emergency after a missed PM that is also a repeat failure with no failure code); each finding
shows the labor on its own work orders, and the headline counts each work order's labor once
over the union of every finding's work orders. The sum by finding and the overlap removed are
shown beside it, so nothing is double counted and nothing is hidden.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from cmms_lab.detect import Context, Finding, detect
from cmms_lab.metrics import (
    capacity_median,
    class_reliability,
    compliance,
    in_window,
    labor_by_craft,
    monthly_counts,
    planned,
    reliability,
)
from cmms_lab.model import WO_TYPES, Inputs
from cmms_lab.policy import Policy
from cmms_lab.rules import DATA_RULES, REVIEW_RULES, RULES

KIND_RANK = {"plant": 0, "craft": 1, "priority": 2, "asset": 3, "file": 4}
CRIT_RANK = {"A": 0, "B": 1, "C": 2}


@dataclass
class Analysis:
    inputs: Inputs
    policy: Policy
    ctx: Context
    findings: list[Finding]
    assets: list[dict[str, Any]]
    classes: list[dict[str, Any]]
    crafts: list[dict[str, Any]]
    totals: dict[str, Any]
    stories: list[dict[str, Any]]

    @property
    def issues(self) -> list:
        return self.inputs.issues


def order(inp: Inputs, f: Finding) -> tuple:
    """Review findings before data findings; then plant-wide, craft and priority findings;
    then assets by criticality; then more events first."""
    crit = CRIT_RANK.get(inp.assets[f.asset].criticality, 3) if f.asset else 0
    return (RULES[f.rule].severity != "review", KIND_RANK[f.kind], crit, -f.events, f.rule,
            f.subject)


def labor_overlap(inp: Inputs, findings: list[Finding]) -> dict[str, Any]:
    """Labor hours summed by finding, deduplicated over the union of work orders, and the
    overlap: the work orders counted in more than one finding."""
    seen: dict[str, int] = {}
    for f in findings:
        for w in f.wos:
            seen[w] = seen.get(w, 0) + 1
    by_finding = math.fsum(f.hours for f in findings)
    dedup = math.fsum(inp.wos[w].hours for w in sorted(seen))
    shared = sorted(w for w, n in seen.items() if n > 1)
    return {"hours_sum": by_finding, "hours": dedup, "hours_overlap": by_finding - dedup,
            "wos_in_findings": len(seen), "wos_shared": len(shared), "shared": shared}


def asset_rows(an_inp: Inputs, pol: Policy, ctx: Context,
               findings: list[Finding]) -> list[dict[str, Any]]:
    rel = {r["asset"]: r for r in reliability(an_inp, pol)}
    out = []
    for a in sorted(an_inp.assets.values(), key=lambda x: x.asset):
        wos = [w for w in an_inp.wos.values() if w.asset == a.asset
               and in_window(an_inp, w.created_day)]
        dues = [d for d in ctx.dues if d.asset == a.asset]
        r = rel[a.asset]
        out.append({**r, "description": a.description,
                    "wos": len(wos), "by_type": {k: sum(1 for w in wos if w.type == k)
                                                 for k in WO_TYPES},
                    "labor_hours": math.fsum(w.hours for w in wos),
                    "pm_due": len(dues), "pm_compliance_pct": compliance(dues),
                    "findings": sum(1 for f in findings if f.asset == a.asset)})
    return out


def craft_rows(inp: Inputs, pol: Policy, ctx: Context) -> list[dict[str, Any]]:
    hours = labor_by_craft(inp)
    out = []
    for c in inp.crafts:
        rows = ctx.backlog[c]
        last = rows[-1]
        half = len(rows) // 2
        caps = [r["capacity"] for r in rows]
        tw = [r["total_weeks"] for r in rows if r["total_weeks"] is not None]
        out.append({"craft": c, "labor_hours": hours[c],
                    "capacity_hours": math.fsum(caps),
                    "median_capacity": capacity_median(inp, c),
                    "first_half_capacity": math.fsum(caps[:half]) / half if half else 0.0,
                    "second_half_capacity": math.fsum(caps[half:]) / (len(caps) - half),
                    "end_total_weeks": last["total_weeks"], "end_ready_weeks": last["ready_weeks"],
                    "end_pm_weeks": last["pm_weeks"], "end_total_hours": last["total_hours"],
                    "end_ready_hours": last["ready_hours"], "end_open": last["open"],
                    "max_total_weeks": max(tw) if tw else None,
                    "mean_total_weeks": math.fsum(tw) / len(tw) if tw else None})
    return out


def totals_of(inp: Inputs, pol: Policy, ctx: Context, findings: list[Finding],
              assets: list[dict[str, Any]]) -> dict[str, Any]:
    wos = [w for w in inp.wos.values() if in_window(inp, w.created_day)]
    labor = [x for x in inp.labor if in_window(inp, x.day)]
    hours = math.fsum(x.hours for x in labor)
    em = math.fsum(x.hours for x in labor if inp.wos[x.wo].type == "EMERGENCY")
    plan = math.fsum(x.hours for x in labor if planned(inp.wos[x.wo]))
    react = hours - plan
    sched_n = sum(w["scheduled"] for w in ctx.schedule)
    sched_done = sum(w["done"] for w in ctx.schedule)
    on_time = sum(1 for d in ctx.dues if d.status == "on time")
    late = sum(1 for d in ctx.dues if d.status == "late")
    review = [f for f in findings if f.severity == "review"]
    data = [f for f in findings if f.severity == "data"]
    counts = {r: sum(1 for f in findings if f.rule == r) for r in REVIEW_RULES + DATA_RULES}
    end_backlog = {c: ctx.backlog[c][-1] for c in inp.crafts}
    return {
        "start": inp.start.isoformat(), "end": inp.end.isoformat(), "days": inp.days,
        "weeks": len(inp.weeks), "assets": len(inp.assets), "tasks": len(inp.tasks),
        "crafts": len(inp.crafts), "rows_read": inp.rows_read,
        "rows_left_out": len(inp.issues), "work_orders": len(wos),
        "by_type": {k: sum(1 for w in wos if w.type == k) for k in WO_TYPES},
        "open_at_end": sum(1 for w in inp.wos.values() if w.status != "cancelled"
                           and w.open_on(inp.end)),
        "labor_rows": len(labor), "labor_hours": hours,
        "labor_by_type": {k: math.fsum(x.hours for x in labor if inp.wos[x.wo].type == k)
                          for k in WO_TYPES},
        "emergency_pct": 100 * em / hours if hours else 0.0,
        "planned_pct": 100 * plan / hours if hours else 0.0,
        "reactive_pct": 100 * react / hours if hours else 0.0,
        "planned_to_reactive": plan / react if react else None,
        "pm_due": len(ctx.dues), "pm_on_time": on_time, "pm_late": late,
        "pm_missed": len(ctx.dues) - on_time - late,
        "pm_compliance_pct": compliance(ctx.dues) or 0.0,
        "scheduled": sched_n, "scheduled_done": sched_done,
        "schedule_compliance_pct": 100 * sched_done / sched_n if sched_n else 0.0,
        "end_total_weeks": {c: r["total_weeks"] for c, r in end_backlog.items()},
        "end_ready_weeks": {c: r["ready_weeks"] for c, r in end_backlog.items()},
        "end_total_hours": {c: r["total_hours"] for c, r in end_backlog.items()},
        "failures": sum(r["failures"] for r in assets),
        "assets_with_mtbf": sum(1 for r in assets if r["mtbf_days"] is not None),
        "review_findings": len(review), "data_findings": len(data),
        "assets_with_findings": len({f.asset for f in review if f.asset}),
        "rule_counts": counts,
        **labor_overlap(inp, findings),
    }


def analyze(inp: Inputs, pol: Policy) -> Analysis:
    from cmms_lab.story import find_stories

    ctx, findings = detect(inp, pol)
    findings.sort(key=lambda f: order(inp, f))
    assets = asset_rows(inp, pol, ctx, findings)
    an = Analysis(inp, pol, ctx, findings, assets, class_reliability(inp, pol),
                  craft_rows(inp, pol, ctx), totals_of(inp, pol, ctx, findings, assets), [])
    an.totals["monthly_counts"] = monthly_counts(inp)
    an.stories = find_stories(an)
    return an


def rule_counts(an: Analysis) -> dict[str, int]:
    return an.totals["rule_counts"]
