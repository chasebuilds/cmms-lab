"""A small clean plant for the tests: three assets, two crafts, twenty weeks from a Monday.

The default world fires no rule: every PM is done on its due date, a few corrective jobs are
done in the week they were scheduled for, each with its own failure code, labor is booked on
every completed job, and nothing is left open. Tests change one thing and look for one
finding:

    w = World()
    w.done("W1", "A1", day(10), kind="EMERGENCY", code="BEARING")
    an = w.run()
"""

import csv
import io
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import lru_cache

from cmms_lab.analysis import analyze
from cmms_lab.loader import load_text
from cmms_lab.model import ASSET_COLUMNS, CREW_COLUMNS, LABOR_COLUMNS, PM_COLUMNS, WO_COLUMNS
from cmms_lab.policy import default_policy, demo_policy_toml, parse_policy

POLICY = default_policy()
START = date(2026, 1, 5)  # a Monday
WEEKS = 20
SPRING = date(2026, 3, 8)  # the daylight saving change inside the default window
ASSETS = (("A1", "Test pump", "pump", "A", "Area 1", 2015),
          ("A2", "Test conveyor", "conveyor", "B", "Area 1", 2015),
          ("A3", "Test fan", "fan", "C", "Area 2", 2015))
TASKS = (("PM-A1", "A1", "Inspect pump", 14, "MECH", 2.0, START + timedelta(days=2)),
         ("PM-A2", "A2", "Inspect conveyor", 14, "MECH", 2.0, START + timedelta(days=3)),
         ("PM-A3", "A3", "Inspect fan", 28, "ELEC", 1.0, START + timedelta(days=1)))
CREW = {"MECH": (2, 48.0), "ELEC": (2, 48.0)}


def day(n, start=START):
    return start + timedelta(days=n)


def offset(d):
    return "-05:00" if d >= SPRING else "-06:00"


def stamp(d, hour=8.0, off=None):
    t = datetime(d.year, d.month, d.day) + timedelta(minutes=round(hour * 60))
    return f"{t:%Y-%m-%dT%H:%M}{off or offset(d)}"


def _csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


class World:
    def __init__(self, weeks=WEEKS, start=START, assets=ASSETS, tasks=TASKS, crew=None,
                 pms=True):
        self.start, self.weeks = start, weeks
        self.end = start + timedelta(days=7 * weeks - 1)
        self.assets = list(assets)
        self.tasks = list(tasks)
        self.crew = dict(crew or CREW)
        self.capacity: dict[tuple[date, str], float] = {}
        self.wos: list[dict] = []
        self.labor: list[tuple] = []
        self.extra_wo_lines: list[str] = []
        self.extra_labor_lines: list[str] = []
        if pms:
            for t in self.tasks:
                self.pm_series(t[0])
            self.done("CM-1", "A1", day(9, start), code="SEAL-LEAK", hours=3.0)
            self.done("CM-2", "A2", day(30, start), code="ROLLER", hours=2.0)
            self.done("CM-3", "A3", day(60, start), code="BEARING", hours=1.5, craft="ELEC")

    # building blocks
    def pm_series(self, task, skip=(), late=None, until=None):
        """PM work orders for every due date of a task; due dates in `skip` get a cancelled
        work order, `late` maps a due date index to the days after due it was done."""
        t = next(x for x in self.tasks if x[0] == task)
        _, asset, _, interval, craft, est, first = t
        k, due = 0, first
        late = late or {}
        while due <= (until or self.end):
            wid = f"{task}-{k}"
            if k in skip:
                self.add(wid, asset, "PM", created=stamp(due - timedelta(days=3), 6),
                         craft=craft, est=est, pm_task=task, due=due, scheduled=due,
                         status="cancelled", closed=due + timedelta(days=interval // 2))
            else:
                done = due + timedelta(days=late.get(k, 0))
                self.done(wid, asset, done, kind="PM", craft=craft, hours=est, pm_task=task,
                          due=due, scheduled=due, created=stamp(due - timedelta(days=3), 6))
            k += 1
            due += timedelta(days=interval)

    def add(self, wid, asset, kind="CM", priority=None, craft="MECH", est=2.0, created=None,
            ready=None, scheduled=None, started=None, completed=None, closed=None,
            status="open", pm_task="", due=None, code="", cause=""):
        row = {"wo": wid, "asset": asset, "type": kind,
               "priority": priority or (1 if kind == "EMERGENCY" else 3), "craft": craft,
               "est_hours": f"{est:.1f}", "created": created or stamp(self.start, 7),
               "ready": ready or "", "scheduled": scheduled or "", "started": started or "",
               "completed": completed or "", "closed": closed or "", "status": status,
               "pm_task": pm_task, "due": due or "", "failure_code": code, "cause_code": cause}
        self.wos.append(row)
        return row

    def done(self, wid, asset, d, kind="CM", hours=2.0, craft="MECH", code="", cause="WEAR",
             scheduled=None, created=None, priority=None, pm_task="", due=None, est=None,
             start_hour=9.0, labor=True, close_lag=0, tech="T01"):
        """A work order done on day d: created that morning (unless given), started at
        start_hour, completed `hours` later, closed after close_lag days, labor booked."""
        if scheduled is None and kind not in ("EMERGENCY",):
            scheduled = d
        row = self.add(wid, asset, kind, priority=priority, craft=craft,
                       est=hours if est is None else est,
                       created=created or stamp(d, 6), ready=d.isoformat(),
                       scheduled=scheduled or None,
                       started=stamp(d, start_hour), completed=stamp(d, start_hour + hours),
                       closed=d + timedelta(days=close_lag), status="closed", pm_task=pm_task,
                       due=due, code=code if kind in ("CM", "EMERGENCY") else "",
                       cause=cause if kind in ("CM", "EMERGENCY") else "")
        if labor and hours:
            self.labor.append((wid, d.isoformat(), craft, tech, f"{hours:.2f}"))
        return row

    def book(self, wid, d, hours, craft="MECH", tech="T01"):
        self.labor.append((wid, d.isoformat(), craft, tech, f"{hours:.2f}"))

    def drop(self, wid):
        self.wos = [r for r in self.wos if r["wo"] != wid]
        self.labor = [x for x in self.labor if x[0] != wid]

    def set_capacity(self, week, craft, hours):
        self.capacity[(week, craft)] = hours

    # texts
    def assets_text(self):
        return _csv(ASSET_COLUMNS, self.assets)

    def tasks_text(self):
        return _csv(PM_COLUMNS, [(*t[:5], f"{t[5]:.1f}", t[6].isoformat()) for t in self.tasks])

    def crew_text(self):
        rows = []
        for k in range(self.weeks):
            wk = self.start + timedelta(weeks=k)
            for craft, (n, hours) in self.crew.items():
                rows.append((wk.isoformat(), craft, n,
                             f"{self.capacity.get((wk, craft), hours):.1f}"))
        return _csv(CREW_COLUMNS, rows)

    def wo_text(self):
        rows = [tuple(str(r[c]) if not hasattr(r[c], "isoformat") else r[c].isoformat()
                      for c in WO_COLUMNS) for r in self.wos]
        text = _csv(WO_COLUMNS, rows)
        return text + "".join(line + "\n" for line in self.extra_wo_lines)

    def labor_text(self):
        return _csv(LABOR_COLUMNS, self.labor) + "".join(
            line + "\n" for line in self.extra_labor_lines)

    def texts(self):
        return (self.assets_text(), self.tasks_text(), self.crew_text(), self.wo_text(),
                self.labor_text())

    def inputs(self):
        return load_text(*self.texts())

    def run(self, policy=POLICY):
        return analyze(self.inputs(), policy)

    def write(self, folder):
        from cmms_lab.loader import FILES

        folder.mkdir(parents=True, exist_ok=True)
        for name, text in zip(FILES, self.texts(), strict=True):
            (folder / name).write_text(text, encoding="utf-8")
        return folder


def policy(**kw):
    return replace(default_policy(), **kw)


def rules_of(an):
    return sorted({f.rule for f in an.findings})


def finding(an, rule, subject=None):
    return next(f for f in an.findings if f.rule == rule
                and (subject is None or f.subject == subject))


def has(an, rule, subject=None):
    return any(f.rule == rule and (subject is None or f.subject == subject)
               for f in an.findings)


@lru_cache(maxsize=2)
def demo_run(seed=None):
    """The demo generated and analyzed once per seed for the whole session, with the demo's
    own policy (synthetic, named organisation)."""
    from cmms_lab import demo

    d = demo.generate(demo.SEED if seed is None else seed)
    pol = parse_policy(demo_policy_toml(demo.ORG))
    return d, analyze(load_text(*d.texts()), pol)
