"""Read a CMMS export folder: assets.csv, pm_schedule.csv, crew.csv, work_orders.csv and
labor.csv.

The three reference files must be right: any error stops the run with its line number. A work
order or labor row that cannot be read (a garbled date, an unknown asset, labor booked to a
work order that is not in the export) is left out and listed under CM013, so one bad line
does not stop a review. Problems that still leave a row readable (a missing failure code, a
missing completion date) are kept and reported by the data rules.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import TypeVar

from cmms_lab.model import (
    ASSET_COLUMNS,
    CREW_COLUMNS,
    CRITICALITY,
    LABOR_COLUMNS,
    PM_COLUMNS,
    STATUSES,
    WO_COLUMNS,
    WO_TYPES,
    Asset,
    Crew,
    Inputs,
    Issue,
    Labor,
    PMTask,
    WorkOrder,
)

FILES = ("assets.csv", "pm_schedule.csv", "crew.csv", "work_orders.csv", "labor.csv")
DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STAMP_RX = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)$")
ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
T = TypeVar("T")


class InputError(ValueError):
    pass


class RowError(ValueError):
    pass


def parse_date(s: str) -> date:
    s = s.strip()
    if not DATE_RX.match(s):
        raise RowError(f"not a date (YYYY-MM-DD): {s!r}")
    try:
        return date.fromisoformat(s)
    except ValueError as e:
        raise RowError(f"not a date: {s!r}") from e


def parse_stamp(s: str) -> datetime:
    """ISO 8601 with a UTC offset; the offset is required so elapsed time is real time."""
    s = s.strip()
    if not STAMP_RX.match(s):
        raise RowError(f"not a timestamp with a UTC offset: {s!r}")
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError as e:
        raise RowError(f"not a timestamp: {s!r}") from e


def opt(s: str | None, fn: Callable[[str], T]) -> T | None:
    s = (s or "").strip()
    return fn(s) if s else None


def parse_number(s: str, what: str, positive: bool = False) -> float:
    try:
        v = float(s.strip())
    except ValueError as e:
        raise RowError(f"{what} is not a number: {s!r}") from e
    if v != v or v in (float("inf"), float("-inf")):
        raise RowError(f"{what} is not a number: {s!r}")
    if v < 0 or (positive and v == 0):
        raise RowError(f"{what} out of range: {s!r}")
    return v


def parse_int(s: str, what: str) -> int:
    s = s.strip()
    if not re.fullmatch(r"\d+", s):
        raise RowError(f"{what} is not a whole number: {s!r}")
    return int(s)


def _rows(text: str, name: str, columns: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    text = text.lstrip("﻿")
    reader = csv.DictReader(io.StringIO(text))
    head = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in columns if c not in head]
    if missing:
        raise InputError(f"{name}: missing column {missing[0]}")
    reader.fieldnames = head
    out = []
    for row in reader:
        if not any((v or "").strip() for k, v in row.items() if k is not None):
            continue
        out.append((reader.line_num, {k: (row.get(k) or "") for k in columns}))
    return out


def _strict(name: str, line: int, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except RowError as e:
        raise InputError(f"{name} line {line}: {e}") from e


def load_assets(text: str) -> dict[str, Asset]:
    out: dict[str, Asset] = {}
    for line, r in _rows(text, "assets.csv", ASSET_COLUMNS):
        def make(r: dict[str, str] = r) -> Asset:
            a = r["asset"].strip()
            if not ID_RX.match(a):
                raise RowError(f"bad asset id {a!r}")
            if r["criticality"].strip() not in CRITICALITY:
                raise RowError(f"criticality must be A, B or C, got {r['criticality']!r}")
            if not r["class"].strip():
                raise RowError("class is blank")
            year = parse_int(r["install_year"], "install_year")
            if not 1900 <= year <= 2100:
                raise RowError(f"install_year out of range: {year}")
            return Asset(a, r["description"].strip(), r["class"].strip(),
                         r["criticality"].strip(), r["area"].strip(), year)
        a = _strict("assets.csv", line, make)
        if a.asset in out:
            raise InputError(f"assets.csv line {line}: duplicate asset {a.asset}")
        out[a.asset] = a
    if not out:
        raise InputError("assets.csv: no assets")
    return out


def load_crew(text: str) -> list[Crew]:
    out: list[Crew] = []
    seen: set[tuple[date, str]] = set()
    for line, r in _rows(text, "crew.csv", CREW_COLUMNS):
        def make(r: dict[str, str] = r) -> Crew:
            week = parse_date(r["week"])
            if week.weekday() != 0:
                raise RowError(f"week must be a Monday, got {week}")
            craft = r["craft"].strip()
            if not ID_RX.match(craft):
                raise RowError(f"bad craft {craft!r}")
            return Crew(week, craft, parse_int(r["technicians"], "technicians"),
                        parse_number(r["available_hours"], "available_hours"))
        c = _strict("crew.csv", line, make)
        if (c.week, c.craft) in seen:
            raise InputError(f"crew.csv line {line}: duplicate week and craft")
        seen.add((c.week, c.craft))
        out.append(c)
    if not out:
        raise InputError("crew.csv: no weeks")
    weeks = sorted({c.week for c in out})
    crafts = sorted({c.craft for c in out})
    for a, b in zip(weeks, weeks[1:], strict=False):
        if (b - a).days != 7:
            raise InputError(f"crew.csv: weeks must follow each other, {a} then {b}")
    for w in weeks:
        for k in crafts:
            if (w, k) not in seen:
                raise InputError(f"crew.csv: no row for {k} in the week of {w}")
    return sorted(out, key=lambda c: (c.week, c.craft))


def load_tasks(text: str, assets: dict[str, Asset], crafts: list[str]) -> dict[str, PMTask]:
    out: dict[str, PMTask] = {}
    for line, r in _rows(text, "pm_schedule.csv", PM_COLUMNS):
        def make(r: dict[str, str] = r) -> PMTask:
            t = r["task"].strip()
            if not ID_RX.match(t):
                raise RowError(f"bad task id {t!r}")
            if r["asset"].strip() not in assets:
                raise RowError(f"unknown asset {r['asset']!r}")
            if r["craft"].strip() not in crafts:
                raise RowError(f"craft {r['craft']!r} is not in crew.csv")
            interval = parse_int(r["interval_days"], "interval_days")
            if interval < 1:
                raise RowError("interval_days must be at least 1")
            return PMTask(t, r["asset"].strip(), r["description"].strip(), interval,
                          r["craft"].strip(), parse_number(r["est_hours"], "est_hours", True),
                          parse_date(r["first_due"]))
        p = _strict("pm_schedule.csv", line, make)
        if p.task in out:
            raise InputError(f"pm_schedule.csv line {line}: duplicate task {p.task}")
        out[p.task] = p
    return out


def load_wos(text: str, assets: dict[str, Asset], tasks: dict[str, PMTask],
             crafts: list[str], issues: list[Issue]) -> tuple[dict[str, WorkOrder], int]:
    out: dict[str, WorkOrder] = {}
    rows = _rows(text, "work_orders.csv", WO_COLUMNS)
    for line, r in rows:
        wo = r["wo"].strip()
        try:
            if not ID_RX.match(wo):
                raise RowError(f"bad work order id {wo!r}")
            if wo in out:
                raise RowError(f"duplicate work order {wo}; the later row is left out")
            if r["asset"].strip() not in assets:
                raise RowError(f"unknown asset {r['asset']!r}")
            kind = r["type"].strip().upper()
            if kind not in WO_TYPES:
                raise RowError(f"unknown type {r['type']!r}")
            pri = parse_int(r["priority"], "priority")
            if not 1 <= pri <= 4:
                raise RowError(f"priority must be 1 to 4, got {pri}")
            craft = r["craft"].strip()
            if craft not in crafts:
                raise RowError(f"craft {craft!r} is not in crew.csv")
            status = r["status"].strip().lower()
            if status not in STATUSES:
                raise RowError(f"unknown status {r['status']!r}")
            task = r["pm_task"].strip() if kind == "PM" else ""
            if kind == "PM" and task not in tasks:
                raise RowError(f"PM work order with unknown pm_task {r['pm_task']!r}")
            w = WorkOrder(
                wo=wo, asset=r["asset"].strip(), type=kind, priority=pri, craft=craft,
                est_hours=parse_number(r["est_hours"] or "0", "est_hours"),
                created=parse_stamp(r["created"]), ready=opt(r["ready"], parse_date),
                scheduled=opt(r["scheduled"], parse_date), started=opt(r["started"], parse_stamp),
                completed=opt(r["completed"], parse_stamp), closed=opt(r["closed"], parse_date),
                status=status, pm_task=task, due=opt(r["due"], parse_date) if task else None,
                failure_code=r["failure_code"].strip().upper(),
                cause_code=r["cause_code"].strip().upper(), line=line)
        except RowError as e:
            issues.append(Issue("work_orders.csv", line, "CM013", wo or "work_orders.csv",
                                str(e)))
            continue
        out[wo] = w
    return out, len(rows)


def load_labor(text: str, wos: dict[str, WorkOrder], crafts: list[str],
               issues: list[Issue]) -> tuple[list[Labor], int]:
    out: list[Labor] = []
    rows = _rows(text, "labor.csv", LABOR_COLUMNS)
    for line, r in rows:
        wo = r["wo"].strip()
        try:
            if wo not in wos:
                raise RowError(f"labor booked to work order {wo!r}, which is not in the export "
                               "or was left out")
            craft = r["craft"].strip()
            if craft not in crafts:
                raise RowError(f"craft {craft!r} is not in crew.csv")
            if not r["tech"].strip():
                raise RowError("tech is blank")
            x = Labor(wo, parse_date(r["date"]), craft, r["tech"].strip(),
                      parse_number(r["hours"], "hours"), line)
        except RowError as e:
            issues.append(Issue("labor.csv", line, "CM013", wo or "labor.csv", str(e)))
            continue
        out.append(x)
        wos[wo].labor.append(x)
    return out, len(rows)


def load_text(assets: str, pm_schedule: str, crew: str, work_orders: str,
              labor: str) -> Inputs:
    a = load_assets(assets)
    c = load_crew(crew)
    crafts = sorted({x.craft for x in c})
    t = load_tasks(pm_schedule, a, crafts)
    issues: list[Issue] = []
    w, nw = load_wos(work_orders, a, t, crafts, issues)
    lab, nl = load_labor(labor, w, crafts, issues)
    for x in w.values():
        x.labor.sort(key=lambda r: (r.day, r.line))
    return Inputs(a, t, c, dict(sorted(w.items())), lab, issues, nw + nl)


def load(folder: str | Path) -> Inputs:
    root = Path(folder)
    if not root.is_dir():
        raise InputError(f"not a folder: {root}")
    texts = []
    for name in FILES:
        p = root / name
        if not p.is_file():
            raise InputError(f"missing {name} in {root}")
        texts.append(p.read_text(encoding="utf-8-sig"))
    return load_text(*texts)
