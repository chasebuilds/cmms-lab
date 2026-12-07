"""Seeded generator for the synthetic demo: Synthetic Manufacturing Plant (fictional).

Fifty-six weeks of a CMMS export, 2025-09-01 to 2026-09-27, for a made-up plant with 32
assets, three crafts (MECH, ELEC, INST) and eleven technicians known only as T01 to T11.
Times carry their UTC offset and both daylight saving changes (2025-11-02 and 2026-03-08)
fall inside the window; one emergency repair runs across each of them.

The plant is simulated week by week. PM work orders are raised a week before they fall due.
Corrective and emergency work arrives at random, faster on an asset whose PMs are overdue
(each PM task's overdue time raises the asset's failure rate). Each craft's available hours
come from crew.csv: holidays, a plant shutdown week, random absences and two staffing
changes. A planner fills each week with due PMs, then ready corrective work by priority, then
project hours, keeping some capacity back for emergencies; jobs slip when the week runs out
of hours or by chance, and a PM that slips too far is cancelled when the next one is raised.

The stories are planted as behaviour, not answers. Two MECH technicians are out from
DIP_FROM to DIP_TO, and while the crew is short and catching up the PMs on PUMP (a pump in a
pit that needs two people and a lockout) are mostly put off; its failure rate climbs with
the overdue time. REPEAT_ASSET fails with REPEAT_CODE every few weeks from REPEAT_FROM until a
project replaces the worn part. One electrician leaves on ELEC_LEAVES and project work lands
on the ELEC craft in the second half. The detection code and the story finder in story.py
have to find all three from the files.

Messiness is planted too: failure codes left blank, a few closed work orders without a
completion date, completed corrective work with no labor booked, work orders closed weeks
after the work, a few raised after the work was done, two garbled rows and two bad labor
rows.
"""

from __future__ import annotations

import csv
import io
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from cmms_lab.model import ASSET_COLUMNS, CREW_COLUMNS, LABOR_COLUMNS, PM_COLUMNS, WO_COLUMNS

SEED = 20260927
ORG = "Synthetic Manufacturing Plant (fictional)"
START = date(2025, 9, 1)
WEEKS = 56
END = START + timedelta(days=7 * WEEKS - 1)
STD, SUMMER = -360, -300  # UTC offsets in minutes
FALL_BACK_UTC = datetime(2025, 11, 2, 7, 0)  # 02:00 summer time becomes 01:00 standard
SPRING_UTC = datetime(2026, 3, 8, 8, 0)  # 02:00 standard becomes 03:00 summer time
DST_DAYS = (date(2025, 11, 2), date(2026, 3, 8))
HOURS_PER_TECH = 24.0  # hours a week each technician has for work orders (after rounds,
# meetings, training and shop time)
PM_LEAD_DAYS = 7  # PM work orders are raised this many days ahead, or half the interval

# Planted stories (behaviour; story.py and detect.py never see these names).
PUMP = "P-104"
DIP_FROM, DIP_TO = date(2026, 1, 12), date(2026, 2, 22)
DIP_OUT = ("T03", "T05")
PUMP_SKIP_TO = date(2026, 3, 22)  # the pump's PMs stay mostly put off until the crew catches up
PUMP_SKIP = 0.85
PUMP_DUTY = 1.5  # the pump runs hard: its emergency rate is this many times its class's
REPEAT_ASSET, REPEAT_CODE = "CV-203", "BELT-TRACK"
REPEAT_FROM, REPEAT_TO = date(2025, 11, 10), date(2026, 5, 8)
REPEAT_FIX_CREATED = date(2026, 4, 20)
ELEC_LEAVES = date(2026, 4, 13)
ELEC_LEAVER = "T09"

TECHS = {"MECH": ("T01", "T02", "T03", "T04", "T05", "T06"), "ELEC": ("T07", "T08", "T09"),
         "INST": ("T10", "T11")}
HOLIDAYS = (date(2025, 9, 1), date(2025, 11, 27), date(2025, 11, 28), date(2025, 12, 24),
            date(2025, 12, 25), date(2025, 12, 31), date(2026, 1, 1), date(2026, 5, 25),
            date(2026, 7, 3), date(2026, 9, 7))
SHUTDOWN = date(2026, 7, 6)  # plant shutdown week: production stops, maintenance works
CONTRACTORS = ("C01", "C02")  # contract electricians brought in for the shutdown and the week after

ASSETS = (
    ("P-101", "Process water pump 1", "pump", "A", "Utilities", 2012),
    ("P-102", "Process water pump 2", "pump", "A", "Utilities", 2012),
    ("P-103", "Slurry transfer pump", "pump", "B", "Mixing", 2016),
    ("P-104", "Batch feed pump", "pump", "A", "Mixing", 2014),
    ("P-105", "Cooling water pump", "pump", "B", "Utilities", 2018),
    ("P-106", "Sump pump", "pump", "C", "Warehouse", 2010),
    ("CV-201", "Infeed conveyor", "conveyor", "B", "Packaging", 2015),
    ("CV-202", "Transfer conveyor", "conveyor", "B", "Packaging", 2015),
    ("CV-203", "Case conveyor", "conveyor", "A", "Packaging", 2017),
    ("CV-204", "Palletizer conveyor", "conveyor", "B", "Packaging", 2019),
    ("CV-205", "Return conveyor", "conveyor", "C", "Warehouse", 2011),
    ("AC-301", "Air compressor 1", "compressor", "A", "Utilities", 2013),
    ("AC-302", "Air compressor 2", "compressor", "B", "Utilities", 2020),
    ("MX-401", "Batch mixer 1", "mixer", "A", "Mixing", 2014),
    ("MX-402", "Batch mixer 2", "mixer", "A", "Mixing", 2014),
    ("MX-403", "Premix tank agitator", "mixer", "B", "Mixing", 2019),
    ("PR-501", "Forming press 1", "press", "A", "Press shop", 2016),
    ("PR-502", "Forming press 2", "press", "A", "Press shop", 2016),
    ("PR-503", "Trim press", "press", "B", "Press shop", 2021),
    ("CH-601", "Process chiller 1", "chiller", "B", "Utilities", 2017),
    ("CH-602", "Process chiller 2", "chiller", "B", "Utilities", 2017),
    ("BL-701", "Steam boiler", "boiler", "A", "Utilities", 2009),
    ("SG-801", "Main switchgear", "switchgear", "A", "Utilities", 2008),
    ("MCC-802", "Motor control centre, mixing", "mcc", "B", "Mixing", 2014),
    ("MCC-803", "Motor control centre, packaging", "mcc", "B", "Packaging", 2015),
    ("FN-901", "Exhaust fan 1", "fan", "C", "Press shop", 2012),
    ("FN-902", "Exhaust fan 2", "fan", "C", "Press shop", 2012),
    ("FN-903", "Warehouse fan", "fan", "C", "Warehouse", 2018),
    ("DC-951", "Dust collector", "dust collector", "B", "Mixing", 2016),
    ("LT-961", "Lighting panel, plant floor", "lighting", "C", "Packaging", 2010),
    ("LT-962", "Lighting panel, warehouse", "lighting", "C", "Warehouse", 2010),
    ("CP-971", "Battery charger bank", "charger", "C", "Warehouse", 2020),
)

# class: (corrective a year, emergencies a year, share of corrective work by craft, codes)
CLASSES: dict[str, tuple[float, float, tuple[tuple[str, float], ...], tuple[str, ...]]] = {
    "pump": (4.0, 0.8, (("MECH", 0.85), ("ELEC", 0.1), ("INST", 0.05)),
             ("SEAL-LEAK", "BEARING", "CAVITATION", "COUPLING", "MOTOR-TRIP", "VIBRATION",
              "IMPELLER")),
    "conveyor": (4.0, 0.8, (("MECH", 0.7), ("ELEC", 0.25), ("INST", 0.05)),
                 ("BELT-TRACK", "BELT-WEAR", "ROLLER", "GEARBOX", "SENSOR", "MOTOR-TRIP",
                  "CHAIN", "JAM")),
    "compressor": (3.0, 0.8, (("MECH", 0.75), ("ELEC", 0.2), ("INST", 0.05)),
                   ("AIR-LEAK", "OVERHEAT", "VALVE", "MOTOR-TRIP", "DRAIN", "OIL-LEAK")),
    "mixer": (3.5, 0.6, (("MECH", 0.8), ("ELEC", 0.15), ("INST", 0.05)),
              ("SEAL-LEAK", "GEARBOX", "BEARING", "AGITATOR", "COUPLING", "MOTOR-TRIP")),
    "press": (4.5, 0.8, (("MECH", 0.55), ("ELEC", 0.15), ("INST", 0.3)),
              ("HYDRAULIC-LEAK", "SENSOR", "GUARD", "CONTROL-FAULT", "DIE", "PUMP",
               "VALVE")),
    "chiller": (2.5, 0.4, (("MECH", 0.6), ("ELEC", 0.1), ("INST", 0.3)),
                ("REFRIGERANT", "CONTROL-FAULT", "PUMP", "FAN", "SENSOR")),
    "boiler": (3.0, 0.6, (("MECH", 0.6), ("ELEC", 0.1), ("INST", 0.3)),
               ("BURNER", "CONTROL-FAULT", "WATER-TREAT", "FEED-PUMP", "SAFETY-VALVE",
                "SENSOR")),
    "switchgear": (2.0, 0.4, (("ELEC", 1.0),), ("BREAKER-TRIP", "HOT-JOINT", "RELAY",
                                                "METER", "CONTROL-FAULT")),
    "mcc": (3.0, 0.5, (("ELEC", 0.95), ("INST", 0.05)), ("OVERLOAD", "CONTACTOR", "HOT-JOINT",
                                                          "DRIVE-FAULT", "FUSE", "CONTROL-FAULT")),
    "fan": (2.0, 0.2, (("MECH", 0.7), ("ELEC", 0.3)), ("BELT-WEAR", "BEARING", "VIBRATION",
                                                        "MOTOR-TRIP")),
    "dust collector": (3.0, 0.3, (("MECH", 0.8), ("ELEC", 0.2)), ("FILTER", "VALVE",
                                                                   "MOTOR-TRIP", "DUCT",
                                                                   "ROTARY-VALVE")),
    "lighting": (2.5, 0.1, (("ELEC", 1.0),), ("LAMP", "CIRCUIT", "BALLAST", "FIXTURE",
                                               "SENSOR")),
    "charger": (2.0, 0.2, (("ELEC", 1.0),), ("CHARGER-FAULT", "CIRCUIT", "CABLE", "FUSE")),
}
CAUSES = ("WEAR", "MISALIGNMENT", "LUBRICATION", "CONTAMINATION", "OPERATION", "ELECTRICAL",
          "DESIGN", "UNKNOWN")
# class: PM tasks as (suffix, description, interval days, craft, estimated hours)
PM_TASKS: dict[str, tuple[tuple[str, str, int, str, float], ...]] = {
    "pump": (("INSP", "Inspect seals and vibration", 14, "MECH", 1.0),
             ("LUBE", "Lubricate bearings", 30, "MECH", 1.5),
             ("ALGN", "Check alignment", 90, "MECH", 3.0)),
    "conveyor": (("INSP", "Inspect belt and tracking", 14, "MECH", 1.5),
                 ("LUBE", "Lubricate bearings and chain", 30, "MECH", 1.5),
                 ("ELEC", "Check motor and sensors", 90, "ELEC", 2.0)),
    "compressor": (("SERV", "Service filters and drains", 30, "MECH", 2.0),
                   ("OVHL", "Valve and cooler check", 180, "MECH", 8.0),
                   ("ELEC", "Check motor starter", 90, "ELEC", 1.5)),
    "mixer": (("INSP", "Inspect seals and gearbox", 30, "MECH", 2.0),
              ("OIL", "Change gearbox oil", 180, "MECH", 4.0)),
    "press": (("HYD", "Check hydraulics", 30, "MECH", 2.0),
              ("SAFE", "Test guards and interlocks", 30, "INST", 1.5),
              ("CAL", "Calibrate sensors", 90, "INST", 3.0)),
    "chiller": (("INSP", "Check refrigerant and pumps", 30, "MECH", 2.0),
                ("CTRL", "Check controls", 90, "INST", 2.0)),
    "boiler": (("WEEK", "Weekly boiler checks", 7, "MECH", 1.0),
               ("BURN", "Burner service", 90, "MECH", 6.0),
               ("CTRL", "Test controls and trips", 30, "INST", 2.0)),
    "switchgear": (("IR", "Infrared scan", 90, "ELEC", 3.0),
                   ("SERV", "Breaker service", 180, "ELEC", 8.0)),
    "mcc": (("IR", "Infrared scan", 90, "ELEC", 2.0),
            ("INSP", "Inspect starters", 60, "ELEC", 2.0)),
    "fan": (("INSP", "Inspect belts and bearings", 60, "MECH", 1.0),),
    "dust collector": (("FILT", "Check filters and valves", 30, "MECH", 1.5),),
    "lighting": (("INSP", "Inspect lighting circuits", 90, "ELEC", 1.5),),
    "charger": (("INSP", "Inspect chargers", 60, "ELEC", 1.0),),
}
# planted projects: (asset, craft, created, estimated hours)
PROJECTS = (
    ("MX-402", "MECH", date(2025, 10, 6), 40.0),
    ("SG-801", "ELEC", date(2025, 10, 20), 30.0),
    ("AC-302", "MECH", date(2025, 12, 1), 24.0),
    ("PR-503", "INST", date(2026, 2, 2), 20.0),
    ("MCC-802", "ELEC", date(2026, 3, 23), 80.0),
    ("LT-961", "ELEC", date(2026, 4, 20), 60.0),
    ("MCC-803", "ELEC", date(2026, 5, 11), 70.0),
    ("SG-801", "ELEC", date(2026, 6, 1), 80.0),
    ("CV-204", "ELEC", date(2026, 7, 6), 60.0),
    ("BL-701", "MECH", date(2026, 6, 15), 48.0),
    ("CP-971", "ELEC", date(2026, 8, 3), 40.0),
)
UNREADABLE = 2  # work order rows garbled in the export
DROP_FCODE = 0.05  # share of closed corrective work orders with no failure code
NO_COMPLETION = 4
NO_LABOR = 5
RAISED_AFTER = 3
LATE_CLOSE = 0.03
WEAR_FROM = 1.5  # a PM task adds wear once this many intervals have passed since it was done
WEAR_RATE = 0.04  # wear added a day for each interval past that
K_OVERDUE = 1.0  # failure rate multiplier per unit of wear
H_MAX = 6.0
PM_RELIEF = 0.7  # share of wear left after a PM
REPAIR_RELIEF = 0.6  # share of wear left after a repair
CM_SCALE, EM_SCALE, PM_HOURS = 2.5, 3.0, 2.0  # workload knobs over the class table


def offset_of(utc: datetime) -> int:
    return STD if FALL_BACK_UTC <= utc < SPRING_UTC else SUMMER


def to_utc(local: datetime) -> datetime:
    """Local wall time to UTC. The repeated hour on the fall-back night is read as standard
    time; a time in the skipped spring hour lands an hour later."""
    std = datetime(2025, 11, 2, 1, 0) <= local < datetime(2026, 3, 8, 3, 0)
    return local - timedelta(minutes=STD if std else SUMMER)


def local_of(utc: datetime) -> datetime:
    return utc + timedelta(minutes=offset_of(utc))


def iso(utc: datetime) -> str:
    off = offset_of(utc)
    sign = "-" if off < 0 else "+"
    return f"{local_of(utc):%Y-%m-%dT%H:%M}{sign}{abs(off) // 60:02d}:{abs(off) % 60:02d}"


def at(d: date, hour: float) -> datetime:
    """UTC of a local time on day d, hour as a fraction."""
    return to_utc(datetime(d.year, d.month, d.day) + timedelta(minutes=round(hour * 60)))


def quarter(x: float) -> float:
    return max(0.25, round(x * 4) / 4)


@dataclass
class Demo:
    assets: str
    pm_schedule: str
    crew: str
    work_orders: str
    labor: str

    def texts(self) -> tuple[str, str, str, str, str]:
        return self.assets, self.pm_schedule, self.crew, self.work_orders, self.labor


def _csv(header: tuple[str, ...], rows: list[tuple]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def crew_roster(rng: random.Random) -> dict[tuple[date, str], list[str]]:
    """Technicians present each week by craft (a week away is a vacation or absence)."""
    out: dict[tuple[date, str], list[str]] = {}
    for k in range(WEEKS):
        wk = START + timedelta(weeks=k)
        for craft, techs in TECHS.items():
            here = []
            for t in techs:
                if t == ELEC_LEAVER and wk >= ELEC_LEAVES:
                    continue
                if t in DIP_OUT and DIP_FROM <= wk <= DIP_TO:
                    continue
                if t == "T04" and DIP_FROM + timedelta(weeks=2) <= wk < DIP_FROM + \
                        timedelta(weeks=4):
                    continue
                away = 0.1 if wk.month in (7, 8) or (wk.month == 12 and wk.day > 15) else 0.03
                if rng.random() < away:
                    continue
                here.append(t)
            if not here:
                here = [techs[0]]
            if craft == "ELEC" and wk in (SHUTDOWN, SHUTDOWN + timedelta(weeks=1)):
                here += list(CONTRACTORS)
            out[(wk, craft)] = here
    return out


def holidays_in(wk: date) -> int:
    return sum(1 for d in HOLIDAYS if wk <= d < wk + timedelta(days=5))


class Plant:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.roster = crew_roster(rng)
        self.tasks: list[dict[str, Any]] = []
        for a in ASSETS:
            for suffix, desc, interval, craft, est in PM_TASKS[a[2]]:
                first = START + timedelta(days=rng.randrange(interval))
                self.tasks.append({"task": f"PM-{a[0]}-{suffix}", "asset": a[0], "desc": desc,
                                   "interval": interval, "craft": craft,
                                   "est": round(est * PM_HOURS * 2) / 2,
                                   "first": first,
                                   "last_done": first - timedelta(days=interval)})
        self.by_asset = {a[0]: [t for t in self.tasks if t["asset"] == a[0]] for a in ASSETS}
        self.wear = {a[0]: 0.0 for a in ASSETS}
        self.wos: list[dict[str, Any]] = []

    def capacity(self, wk: date, craft: str) -> float:
        n = len(self.roster[(wk, craft)])
        return n * HOURS_PER_TECH * (5 - holidays_in(wk)) / 5

    def age(self, d: date) -> None:
        """Wear builds a little each day a PM task is overdue, in intervals overdue."""
        for asset in self.wear:
            worst = 0.0
            for t in self.by_asset[asset]:
                over = (d - t["last_done"]).days - WEAR_FROM * t["interval"]
                worst = max(worst, over / t["interval"])
            self.wear[asset] += WEAR_RATE * worst

    def hazard(self, asset: str) -> float:
        return min(1 + K_OVERDUE * self.wear[asset], H_MAX)

    def new(self, **kw: Any) -> dict[str, Any]:
        w = {"type": "CM", "priority": 3, "ready": None, "scheduled": None, "started": None,
             "completed": None, "closed": None, "status": "open", "pm_task": "", "due": None,
             "fcode": "", "ccode": "", "labor": [], "done_h": 0.0, "first_sched": None}
        w.update(kw)
        w["left"] = w["est"] * self.rng.uniform(0.8, 1.25)
        self.wos.append(w)
        return w

    def failure(self, asset: tuple, d: date, emergency: bool, code: str = "",
                cause: str = "") -> dict[str, Any]:
        rng = self.rng
        cm_rate, em_rate, crafts, codes = CLASSES[asset[2]]
        craft = rng.choices([c for c, _ in crafts], [p for _, p in crafts])[0]
        hour = rng.uniform(0, 24) if emergency else rng.uniform(6.5, 16)
        created = at(d, hour)
        pri = 1 if emergency else rng.choices((2, 3, 4), (0.3, 0.5, 0.2))[0]
        est = round(rng.uniform(1.5, 6) * 2) / 2 if emergency else round(
            rng.uniform(2, 16) * 2) / 2
        if emergency:
            ready = d
        else:
            lag = {2: rng.randint(0, 3), 3: rng.randint(5, 21), 4: rng.randint(14, 50)}[pri]
            if rng.random() < 0.15:
                lag += rng.randint(10, 45)  # waiting on parts
            ready = d + timedelta(days=lag)
        return self.new(asset=asset[0], type="EMERGENCY" if emergency else "CM", priority=pri,
                        craft=craft, est=est, created=created, ready=ready,
                        fcode=code or rng.choice(codes), ccode=cause or rng.choice(CAUSES))

    def labor(self, w: dict[str, Any], d: date, hours: float, wk: date, crew: int = 1) -> None:
        techs = self.roster[(wk, w["craft"])]
        picks = self.rng.sample(techs, min(crew, len(techs)))
        for t in picks:
            w["labor"].append((d, w["craft"], t, quarter(hours / len(picks))))
        w["done_h"] += hours

    def do(self, w: dict[str, Any], d: date, wk: date, hours: float, start_h: float) -> None:
        crew = 2 if hours > 4 and len(self.roster[(wk, w["craft"])]) > 1 else 1
        if w["started"] is None:
            w["started"] = at(d, start_h)
        self.labor(w, d, hours, wk, crew)
        w["left"] -= hours
        if w["left"] <= 0.01:
            w["completed"] = at(d, start_h) + timedelta(hours=hours / crew)
            self.repaired(w, d)

    def repaired(self, w: dict[str, Any], d: date) -> None:
        """A PM takes off some wear and resets its task; a repair takes off more."""
        if w["type"] == "PM":
            for t in self.by_asset[w["asset"]]:
                if t["task"] == w["pm_task"]:
                    t["last_done"] = max(t["last_done"], d)
            self.wear[w["asset"]] *= PM_RELIEF
        elif w["type"] in ("CM", "EMERGENCY"):
            self.wear[w["asset"]] *= REPAIR_RELIEF


def _weekday(rng: random.Random, wk: date) -> date:
    return wk + timedelta(days=rng.randrange(5))


def simulate(rng: random.Random) -> Plant:
    p = Plant(rng)
    assets = {a[0]: a for a in ASSETS}
    repeat_days = []
    d = REPEAT_FROM
    while d <= REPEAT_TO:
        repeat_days.append(d)
        d += timedelta(days=rng.randint(7, 24))
    for wk_i in range(WEEKS):
        wk = START + timedelta(weeks=wk_i)
        days = [wk + timedelta(days=i) for i in range(7)]
        # PM work orders raised ahead; an open one half an interval past due is cancelled
        for t in p.tasks:
            lead = min(PM_LEAD_DAYS, max(1, t["interval"] // 2))
            due = t["first"]
            while due - timedelta(days=lead) <= days[-1]:
                raised = max(due - timedelta(days=lead), START)
                if days[0] <= raised <= days[-1]:
                    for old in p.wos:
                        if old["pm_task"] == t["task"] and old["status"] == "open" and \
                                old["completed"] is None and \
                                (raised - old["due"]).days >= t["interval"] / 2:
                            old["status"], old["closed"] = "cancelled", raised
                    p.new(asset=t["asset"], type="PM", priority=3, craft=t["craft"],
                          est=t["est"], created=at(raised, rng.uniform(5, 6)),
                          ready=raised, pm_task=t["task"], due=due, scheduled=due)
                due += timedelta(days=t["interval"])
        # failures arriving this week, faster on worn assets
        for d in days:
            p.age(d)
            for a in ASSETS:
                cm_rate, em_rate, _, _ = CLASSES[a[2]]
                em_rate *= EM_SCALE * (PUMP_DUTY if a[0] == PUMP else 1)
                h = p.hazard(a[0])
                if rng.random() < em_rate / 365 * min(h ** 2, 10.0):
                    p.failure(a, d, True)
                if rng.random() < CM_SCALE * cm_rate / 365 * h:
                    p.failure(a, d, False)
            if d in repeat_days:
                em = rng.random() < 0.3
                p.failure(assets[REPEAT_ASSET], d, em, REPEAT_CODE,
                          rng.choice(("MISALIGNMENT", "MISALIGNMENT", "WEAR", "UNKNOWN")))
                p.wos[-1]["craft"] = "MECH"
        for asset, craft, created, est in PROJECTS:
            if created in days:
                p.new(asset=asset, type="PROJECT", priority=4, craft=craft, est=est,
                      created=at(created, 9), ready=created + timedelta(days=rng.randint(7, 21)))
        if REPEAT_FIX_CREATED in days:
            p.new(asset=REPEAT_ASSET, type="PROJECT", priority=3, craft="MECH", est=16.0,
                  created=at(REPEAT_FIX_CREATED, 10), ready=REPEAT_FIX_CREATED + timedelta(days=14),
                  fcode="", ccode="")
        _work_week(p, wk)
    return p


def _skip(p: Plant, w: dict[str, Any], wk: date) -> bool:
    """Is this PM put off this week? Short crews put off PMs, the hard-to-reach pump most."""
    rng = p.rng
    if w["asset"] == PUMP and DIP_FROM <= wk <= PUMP_SKIP_TO:
        return rng.random() < PUMP_SKIP
    short = p.capacity(wk, w["craft"]) < 0.8 * len(TECHS[w["craft"]]) * HOURS_PER_TECH
    crit = next(a[3] for a in ASSETS if a[0] == w["asset"])
    if short:
        return rng.random() < (0.08 if crit == "A" else 0.2)
    return rng.random() < 0.015


def _work_week(p: Plant, wk: date) -> None:
    rng = p.rng
    end = wk + timedelta(days=6)
    for craft in TECHS:
        cap = p.capacity(wk, craft)
        used = 0.0
        # emergencies are done as they come
        for w in p.wos:
            if w["craft"] == craft and w["type"] == "EMERGENCY" and w["completed"] is None \
                    and wk <= local_of(w["created"]).date() <= end:
                start = w["created"] + timedelta(hours=rng.uniform(0.2, 1.5))
                hours = w["left"]
                crew = 2 if hours > 3 and len(p.roster[(wk, craft)]) > 1 else 1
                w["started"] = start
                w["completed"] = start + timedelta(hours=hours / crew)
                p.labor(w, local_of(start).date(), hours, wk, crew)
                w["left"] = 0.0
                p.repaired(w, local_of(start).date())
                used += hours
        # the planner fills the week: due PMs, ready corrective work, project hours. It plans
        # from the full crew, so a holiday week is planned as if it were a normal one.
        nominal = len(p.roster[(wk, craft)]) * HOURS_PER_TECH
        plan = 0.9 * nominal - used
        queue = []
        for w in p.wos:
            if w["craft"] != craft or w["completed"] is not None or w["status"] != "open":
                continue
            if w["type"] == "PM":
                if wk <= w["due"] <= end or (w["due"] < wk and (wk - w["due"]).days <= 10):
                    if not _skip(p, w, wk):
                        queue.append((0, w["due"], w))
            elif w["type"] == "CM" and w["ready"] < wk:
                queue.append((w["priority"], w["created"].date(), w))
            elif w["type"] == "PROJECT" and w["ready"] < wk:
                queue.append((5, w["created"].date(), w))
        queue.sort(key=lambda x: (x[0], x[1], x[2]["created"]))
        chosen = []
        for _, _, w in queue:
            need = min(w["left"], 16.0) if w["type"] == "PROJECT" else w["left"]
            if need <= plan:
                plan -= need
                chosen.append((w, need))
        slip = 0.08 if holidays_in(wk) == 0 else 0.2
        for w, need in chosen:
            raised = local_of(w["created"]).date()
            day = w["due"] if w["type"] == "PM" and wk <= w["due"] <= end - timedelta(days=2) \
                else max(_weekday(rng, wk), raised)
            if day.weekday() >= 5 and day > raised:
                day = max(wk + timedelta(days=4), raised)
            if w["type"] != "PM" and (w["first_sched"] is None or rng.random() < 0.3):
                w["scheduled"] = day
                w["first_sched"] = w["first_sched"] or day
            if w["type"] == "PM" and w["due"] < wk:
                w["scheduled"] = w["scheduled"] if rng.random() < 0.7 else day
            if used + need > cap or rng.random() < slip:
                continue
            p.do(w, day, wk, need, rng.uniform(7, 13))
            used += need
        # break-in: urgent corrective work raised this week, done without a schedule
        for w in p.wos:
            if w["craft"] == craft and w["type"] == "CM" and w["priority"] == 2 and \
                    w["completed"] is None and w["scheduled"] is None and \
                    wk <= local_of(w["created"]).date() <= end - timedelta(days=2) and \
                    used + w["left"] <= cap and rng.random() < 0.5:
                day = local_of(w["created"]).date() + timedelta(days=1)
                if day.weekday() < 5:
                    need = w["left"]
                    p.do(w, day, wk, need, rng.uniform(7, 14))
                    used += need


def _close(p: Plant) -> None:
    rng = p.rng
    for w in p.wos:
        if w["status"] == "cancelled" or w["completed"] is None:
            continue
        day = local_of(w["completed"]).date()
        r = rng.random()
        lag = 0 if r < 0.55 else rng.randint(1, 6) if r < 1 - LATE_CLOSE else rng.randint(18, 70)
        if day + timedelta(days=lag) <= END:
            w["status"], w["closed"] = "closed", day + timedelta(days=lag)


def _mess(p: Plant) -> None:
    """Export problems found in real CMMS data."""
    rng = p.rng
    closed = [w for w in p.wos if w["status"] == "closed" and not w.get("dst")]
    corrective = [w for w in closed if w["type"] in ("CM", "EMERGENCY")]
    for w in corrective:
        if rng.random() < DROP_FCODE:
            w["fcode"] = ""
        if rng.random() < 0.1:
            w["ccode"] = ""
    for w in rng.sample([x for x in closed if x["type"] in ("CM", "PM")], NO_COMPLETION):
        w["completed"] = None
    pool = [w for w in corrective if w["completed"] is not None and w["asset"] != PUMP]
    for w in rng.sample(pool, NO_LABOR):
        w["labor"] = []
    pool = [w for w in closed if w["type"] == "EMERGENCY" and w["completed"] is not None
            and w["labor"]]
    for w in rng.sample(pool, RAISED_AFTER):
        w["created"] = w["completed"] + timedelta(days=rng.randint(1, 6), hours=rng.uniform(1, 5))


def _dst_repairs(p: Plant) -> None:
    """One emergency repair across each daylight saving change, with its real length."""
    for asset, local_start, hours in (("AC-301", datetime(2025, 11, 2, 0, 40), 3.5),
                                      ("BL-701", datetime(2026, 3, 8, 1, 20), 1.75)):
        start = to_utc(local_start)
        w = p.new(asset=asset, type="EMERGENCY", priority=1, craft="MECH", est=hours,
                  created=start - timedelta(minutes=25), ready=local_start.date(),
                  fcode="MOTOR-TRIP" if asset == "AC-301" else "BURNER", ccode="ELECTRICAL")
        w["started"], w["completed"], w["dst"] = start, start + timedelta(hours=hours), True
        w["labor"] = [(local_start.date(), "MECH", "T01", hours)]
        w["status"], w["closed"], w["left"] = "closed", local_start.date() + timedelta(days=1), 0


def generate(seed: int = SEED) -> Demo:
    rng = random.Random(seed)
    p = simulate(rng)
    _dst_repairs(p)
    _close(p)
    _mess(p)
    p.wos.sort(key=lambda w: (w["created"], w["asset"], w["type"]))
    for k, w in enumerate(p.wos, 1):
        w["wo"] = f"WO-{10000 + k}"
    assets = _csv(ASSET_COLUMNS, list(ASSETS))
    pm = _csv(PM_COLUMNS, [(t["task"], t["asset"], t["desc"], t["interval"], t["craft"],
                            f"{t['est']:.1f}", t["first"].isoformat()) for t in p.tasks])
    crew = []
    for k in range(WEEKS):
        wk = START + timedelta(weeks=k)
        for craft in TECHS:
            crew.append((wk.isoformat(), craft, len(p.roster[(wk, craft)]),
                         f"{p.capacity(wk, craft):.1f}"))
    rows, labor = [], []
    garbled = set(rng.sample([k for k, w in enumerate(p.wos) if not w.get("dst")], UNREADABLE))
    for k, w in enumerate(p.wos):
        created = iso(w["created"])
        if k in garbled:
            created = "2026-13-45T08:00-05:00" if k == min(garbled) else "n/a"
        rows.append((w["wo"], w["asset"], w["type"], w["priority"], w["craft"],
                     f"{w['est']:.1f}", created, _d(w["ready"]), _d(w["scheduled"]),
                     iso(w["started"]) if w["started"] else "",
                     iso(w["completed"]) if w["completed"] else "", _d(w["closed"]),
                     w["status"], w["pm_task"], _d(w["due"]), w["fcode"], w["ccode"]))
        for d, craft, tech, hours in w["labor"]:
            labor.append((w["wo"], d.isoformat(), craft, tech, f"{hours:.2f}"))
    labor.sort(key=lambda r: (r[1], r[0], r[3]))
    labor.insert(len(labor) // 3, ("WO-99017", labor[len(labor) // 3][1], "MECH", "T02", "2.00"))
    labor.insert(2 * len(labor) // 3, (labor[2 * len(labor) // 3][0],
                                       labor[2 * len(labor) // 3][1], "ELEC", "T07", "-3.00"))
    return Demo(assets, pm, _csv(CREW_COLUMNS, crew), _csv(WO_COLUMNS, rows),
                _csv(LABOR_COLUMNS, labor))


def _d(d: date | None) -> str:
    return d.isoformat() if d else ""


def total_mb(demo: Demo) -> float:
    return math.fsum(len(t.encode("utf-8")) for t in demo.texts()) / 1e6


def write_demo(folder: str | Path, inputs_only: bool = False, seed: int = SEED) -> list[Path]:
    from cmms_lab.analysis import analyze
    from cmms_lab.html_report import to_html
    from cmms_lab.loader import load_text
    from cmms_lab.policy import demo_policy_toml, parse_policy
    from cmms_lab.reports import findings_csv, to_json, to_text

    d = generate(seed)
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    policy_text = demo_policy_toml(ORG)
    files = {"assets.csv": d.assets, "pm_schedule.csv": d.pm_schedule, "crew.csv": d.crew,
             "work_orders.csv": d.work_orders, "labor.csv": d.labor, "policy.toml": policy_text}
    if not inputs_only:
        an = analyze(load_text(*d.texts()), parse_policy(policy_text))
        files.update({"out/findings.csv": findings_csv(an), "out/report.txt": to_text(an),
                      "out/report.json": to_json(an), "out/report.html": to_html(an)})
    out = []
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        out.append(p)
    return out
