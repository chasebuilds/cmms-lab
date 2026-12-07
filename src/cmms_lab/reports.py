"""Text, JSON and CSV outputs, and the definitions, formulas and limits every output shares."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from cmms_lab import __version__
from cmms_lab.analysis import Analysis, rule_counts
from cmms_lab.detect import Finding
from cmms_lab.policy import THRESHOLD_KEYS, Policy
from cmms_lab.rules import DATA_RULES, REVIEW_RULES, RULES
from cmms_lab.values import fixed, num

MODELED = ("Metric definitions are modeled on common maintenance KPIs (e.g. SMRP-style "
           "definitions); this is not an implementation of any standard and nothing here "
           "claims compliance with one.")
DEDUP = ("Labor hours are never added across findings. A work order can sit in more than one "
         "finding (an emergency after a missed PM that is also a repeat failure, say); each "
         "finding shows the labor on its own work orders, and the headline counts each work "
         "order's labor once, over the union of every finding's work orders. The sum by "
         "finding and the overlap removed are shown beside it.")
FORMULAS = (
    ("PM grace window", "max(pm_grace_min_days, interval_days * pm_grace_pct / 100) days "
     "after the due date"),
    ("PM compliance", "PMs done by their due date plus the grace window / PMs due in the "
     "window whose grace window ended inside it"),
    ("Remaining hours", "max(estimated hours - labor hours logged so far, 0) for a work order "
     "open at the end of the week"),
    ("Backlog, crew-weeks", "sum of remaining hours of the craft's open work orders / mean "
     "available hours a week over the last capacity_avg_weeks weeks"),
    ("Ready backlog", "the same over work orders with a ready date on or before the week's "
     "end (planned, parts in hand)"),
    ("MTBF", "observed days / failures, with failures the corrective and emergency work "
     "orders created in the window and not cancelled; shown only from mtbf_min_failures "
     "failures"),
    ("MTTR", "mean of (completed - started) in hours over timed repairs, from the UTC offsets; "
     "shown only from mttr_min_repairs repairs"),
    ("Emergency share", "emergency labor hours / all labor hours"),
    ("Planned and reactive", "planned: labor on work orders with a scheduled date that are "
     "not emergencies; reactive: all other labor; ratio = planned / reactive"),
    ("Schedule compliance", "PM and corrective work orders scheduled in a week and done by "
     "the week's end / PM and corrective work orders scheduled in that week"),
    ("Repeat chain", "failures on one asset with one failure code, each within repeat_days of "
     "the one before"),
)
DEFINITIONS = (
    ("Work order", "one row of work_orders.csv: PM, corrective (CM), emergency or project"),
    ("Failure", "a corrective or emergency work order created in the window and not "
     "cancelled"),
    ("Done", "a work order's completion date; a closed work order without one counts on its "
     "closed date (and CM012 lists it); a cancelled one was not done"),
    ("PM due", "a due date from pm_schedule.csv (first_due plus whole intervals) inside the "
     "window, matched to its PM work order by task and due date; no work order means missed"),
    ("On time, late, missed", "done by the due date plus the grace window; done after it; not "
     "done at all"),
    ("Open", "created by the end of the day and not yet completed, closed or cancelled"),
    ("Crew-week", "one week of a craft's available hours for work orders, from crew.csv"),
    ("Ready", "a work order with a ready date: planned, with parts and access arranged"),
    ("Planned work", "a work order with a scheduled date that is not an emergency"),
    ("Reactive work", "emergencies and work done without a scheduled date (break-in work)"),
    ("Week", "Monday to Sunday by the local date written in the export"),
    ("Labor counted once", "a finding's labor hours are those of its work orders; the "
     "headline sums each work order once over all findings"),
    ("Story", "a finding the story finder explains with the rest of the export; it needs at "
     "least story.min_events events"),
)
LIMITS = (
    "Findings point at patterns in the export, not at people: labor is booked by craft and "
    "technicians appear only as ids in the input, never in a report.",
    "The export keeps only the last scheduled date of a work order, so a job that was "
    "rescheduled is judged against the week it was last scheduled for; schedule compliance "
    "can read better than the crew experienced it.",
    "Backlog rests on the estimates in the export: a stale or padded estimate moves "
    "crew-weeks as much as real work does.",
    "MTBF from a handful of failures says little, so it is shown only from mtbf_min_failures "
    "failures (too few failures otherwise); one year of data cannot show a slow trend.",
    "MTTR is the elapsed time from start to completion, waiting included; it is not wrench "
    "time.",
    "A failure code left blank drops the failure out of repeat-failure checks (CM009 lists "
    "them), and a code chosen loosely can make different problems look like one.",
    "Emergency rises after missed PMs (CM002) show timing, not cause: an asset can fail for "
    "reasons a PM would not have caught.",
    "Rows that cannot be read are left out and listed (CM013); nothing is filled in.",
)


def note(pol: Policy) -> str:
    lead = (f"All data is synthetic: {pol.organisation} and its assets are invented."
            if pol.synthetic else f"Data for {pol.organisation}.")
    return (f"{lead} This is a review queue for a maintenance manager: each finding lists "
            "likely causes to check, not a conclusion about the crew or anyone in it. "
            f"{MODELED} Thresholds are local policy examples, not standards.")


def _round(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _round(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_round(x) for x in v]
    if isinstance(v, float):
        return fixed(v, 3)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def opt_num(x: float | None, digits: int = 1, none: str = "too few failures") -> str:
    return none if x is None else num(x, digits)


def finding_dict(f: Finding, rank: int) -> dict[str, Any]:
    return {"rank": rank, "rule": f.rule, "severity": f.severity, "title": f.title,
            "subject": f.subject, "kind": f.kind, "asset": f.asset, "events": f.events,
            "first": f.first, "last": f.last, "labor_hours": f.hours,
            "work_orders": list(f.wos), "text": f.text, "likely_causes": list(f.causes),
            "detail": {k: v for k, v in f.detail.items() if k != "causes"}}


def findings_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["rank", "rule", "severity", "title", "subject", "kind", "events", "first",
                "last", "labor_hours", "work_orders", "detail", "likely_causes"])
    for k, f in enumerate(an.findings, 1):
        w.writerow([k, f.rule, f.severity, f.title, f.subject, f.kind, f.events, f.first or "",
                    f.last or "", num(f.hours, 2).replace(",", ""), len(f.wos), f.text,
                    "; ".join(f.causes)])
    return buf.getvalue()


def to_json(an: Analysis) -> str:
    counts = rule_counts(an)
    pol = an.policy
    t = an.totals
    data: dict[str, Any] = {
        "tool": "cmms-lab", "version": __version__, "note": note(pol),
        "organisation": pol.organisation, "synthetic": pol.synthetic, "policy": pol.name,
        "thresholds": {k: getattr(pol, k) for k in THRESHOLD_KEYS},
        "story_settings": {"min_events": pol.story_min_events, "dip_pct": pol.story_dip_pct},
        "method": {"modeled": MODELED, "dedup": DEDUP, "formulas": dict(FORMULAS),
                   "definitions": dict(DEFINITIONS), "limits": list(LIMITS)},
        "totals": {k: v for k, v in t.items() if k not in ("shared", "monthly_counts")},
        "rules": {r: {"severity": RULES[r].severity, "title": RULES[r].title,
                      "count": counts[r]} for r in RULES},
        "assets": an.assets,
        "classes": an.classes,
        "crafts": an.crafts,
        "backlog": an.ctx.backlog,
        "schedule": [{k: v for k, v in w.items() if k != "not_done"} for w in an.ctx.schedule],
        "monthly_labor": an.ctx.monthly,
        "monthly_counts": t["monthly_counts"],
        "findings": [finding_dict(f, k) for k, f in enumerate(an.findings, 1)],
        "stories": [{k: v for k, v in s.items() if k != "chart"} for s in an.stories],
        "rows_left_out": [{"file": i.file, "line": i.line, "rule": i.rule,
                           "subject": i.subject, "text": i.text} for i in an.issues],
    }
    return json.dumps(_round(data), indent=2, ensure_ascii=False) + "\n"


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]
    out = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    for r in cells:
        out.append("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())
    return out


def ratio_text(x: float | None) -> str:
    return "no reactive labor" if x is None else f"{num(x)} to 1"


def headline(an: Analysis) -> list[str]:
    t, pol = an.totals, an.policy
    bt = t["by_type"]
    lt = t["labor_by_type"]
    backlog = ", ".join(f"{c} {opt_num(v, 1, 'no capacity')}"
                        for c, v in t["end_total_weeks"].items())
    return [
        f"Window: {t['weeks']} weeks, {t['start']} to {t['end']}; {t['assets']} assets, "
        f"{t['tasks']} PM tasks, {t['crafts']} crafts.",
        f"Work orders created in the window: {t['work_orders']:,} (PM {bt['PM']}, corrective "
        f"{bt['CM']}, emergency {bt['EMERGENCY']}, project {bt['PROJECT']}); {t['rows_read']:,} "
        f"work order and labor rows read, {t['rows_left_out']} left out (CM013).",
        f"Labor hours: {num(t['labor_hours'])} on {t['labor_rows']:,} labor rows (PM "
        f"{num(lt['PM'])}, corrective {num(lt['CM'])}, emergency {num(lt['EMERGENCY'])}, "
        f"project {num(lt['PROJECT'])}).",
        f"PM compliance: {num(t['pm_compliance_pct'])}% ({t['pm_on_time']} of {t['pm_due']} "
        f"PMs due done by the due date plus the grace window of {num(pol.pm_grace_pct, 0)}% of "
        f"the interval, at least {num(pol.pm_grace_min_days, 0)} day; {t['pm_late']} late, "
        f"{t['pm_missed']} missed).",
        f"Schedule compliance: {num(t['schedule_compliance_pct'])}% ({t['scheduled_done']} of "
        f"{t['scheduled']} scheduled PM and corrective work orders done in their scheduled "
        "week).",
        f"Emergency share of labor: {num(t['emergency_pct'])}%; planned {num(t['planned_pct'])}%"
        f", reactive {num(t['reactive_pct'])}%, planned to reactive "
        f"{ratio_text(t['planned_to_reactive'])}.",
        f"Total backlog at the end, crew-weeks: {backlog}.",
        f"Findings to review: {t['review_findings']} (on {t['assets_with_findings']} assets, "
        f"plus craft, plant and priority findings), and {t['data_findings']} data-quality "
        "findings.",
        f"Labor hours in findings, counted once: {num(t['hours'])} (summed by finding "
        f"{num(t['hours_sum'])}, overlap removed {num(t['hours_overlap'])}: {t['wos_shared']} "
        f"work orders sit in more than one finding).",
    ]


def to_text(an: Analysis) -> str:
    counts = rule_counts(an)
    pol = an.policy
    out = [f"cmms-lab report, {pol.organisation}, cmms-lab {__version__}", "", *headline(an),
           "", DEDUP, "", "Stories found"]
    out += [f"- {s['text']}" for s in an.stories] or ["- No story found by the story finder."]
    out += ["", "Review queue (review findings first, then data quality)"]
    out += _table(["#", "Rule", "Subject", "Events", "First", "Last", "Labor h", "WOs"],
                  [[k, f.rule, f.subject, f.events, f.first or "", f.last or "",
                    num(f.hours), len(f.wos)] for k, f in enumerate(an.findings, 1)])
    out += ["", "Likely causes to check"]
    for k, f in enumerate(an.findings, 1):
        out.append(f"{k}. {f.subject}, {f.rule} {f.title}: {f.text}. "
                   f"Check: {'; '.join(f.causes)}.")
    out += ["", f"Assets (MTBF shown from {pol.mtbf_min_failures} failures, MTTR from "
                f"{pol.mttr_min_repairs} timed repairs)"]
    out += _table(["Asset", "Class", "Crit", "WOs", "PM comp.", "Failures", "MTBF d",
                   "MTTR h", "Findings"],
                  [[a["asset"], a["class"], a["criticality"], a["wos"],
                    "-" if a["pm_compliance_pct"] is None else f"{num(a['pm_compliance_pct'])}%",
                    a["failures"], opt_num(a["mtbf_days"]),
                    opt_num(a["mttr_hours"], 1, "too few repairs"), a["findings"]]
                   for a in an.assets])
    out += ["", "Asset classes (pooled)"]
    out += _table(["Class", "Assets", "Failures", "MTBF d", "MTTR h"],
                  [[c["class"], c["assets"], c["failures"], opt_num(c["mtbf_days"]),
                    opt_num(c["mttr_hours"], 1, "too few repairs")] for c in an.classes])
    out += ["", "Crafts"]
    out += _table(["Craft", "Labor h", "Median avail. h/wk", "End total crew-wk",
                   "End ready crew-wk", "Max total crew-wk"],
                  [[c["craft"], num(c["labor_hours"]), num(c["median_capacity"]),
                    opt_num(c["end_total_weeks"], 1, "-"), opt_num(c["end_ready_weeks"], 1, "-"),
                    opt_num(c["max_total_weeks"], 1, "-")] for c in an.crafts])
    out += ["", "Rules (definitions modeled on common maintenance KPIs)"]
    out += _table(["Rule", "Title", "Findings"],
                  [[r, RULES[r].title, counts[r]] for r in REVIEW_RULES + DATA_RULES])
    for i in an.issues:
        out.append(f"- {i.file} line {i.line}, {i.rule}: {i.text}")
    out += ["", "Formulas"] + [f"- {k}: {v}" for k, v in FORMULAS]
    out += ["", "Limits"] + [f"- {a}" for a in LIMITS]
    out += ["", note(pol), ""]
    return "\n".join(out)
