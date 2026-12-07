"""Input records and the CSV columns of a CMMS export.

Timestamps carry their UTC offset (`2026-03-08T01:20-06:00`), so a repair that runs across a
daylight saving change has its real length, and the local date is the date written. Plain
dates (`2026-03-08`) are local calendar days. Weeks start on Monday.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

ASSET_COLUMNS = ("asset", "description", "class", "criticality", "area", "install_year")
PM_COLUMNS = ("task", "asset", "description", "interval_days", "craft", "est_hours",
              "first_due")
CREW_COLUMNS = ("week", "craft", "technicians", "available_hours")
WO_COLUMNS = ("wo", "asset", "type", "priority", "craft", "est_hours", "created", "ready",
              "scheduled", "started", "completed", "closed", "status", "pm_task", "due",
              "failure_code", "cause_code")
LABOR_COLUMNS = ("wo", "date", "craft", "tech", "hours")
WO_TYPES = ("PM", "CM", "EMERGENCY", "PROJECT")
CORRECTIVE = ("CM", "EMERGENCY")
STATUSES = ("open", "closed", "cancelled")
CRITICALITY = ("A", "B", "C")
PRIORITIES = (1, 2, 3, 4)
TYPE_WORDS = {"PM": "PM", "CM": "corrective", "EMERGENCY": "emergency", "PROJECT": "project"}


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@dataclass(frozen=True)
class Asset:
    asset: str
    description: str
    cls: str
    criticality: str
    area: str
    install_year: int


@dataclass(frozen=True)
class PMTask:
    task: str
    asset: str
    description: str
    interval: int
    craft: str
    est_hours: float
    first_due: date


@dataclass(frozen=True)
class Crew:
    week: date
    craft: str
    technicians: int
    hours: float


@dataclass(frozen=True)
class Labor:
    wo: str
    day: date
    craft: str
    tech: str
    hours: float
    line: int = 0


@dataclass
class WorkOrder:
    wo: str
    asset: str
    type: str
    priority: int
    craft: str
    est_hours: float
    created: datetime
    ready: date | None = None
    scheduled: date | None = None
    started: datetime | None = None
    completed: datetime | None = None
    closed: date | None = None
    status: str = "open"
    pm_task: str = ""
    due: date | None = None
    failure_code: str = ""
    cause_code: str = ""
    line: int = 0
    labor: list[Labor] = field(default_factory=list)

    @property
    def created_day(self) -> date:
        return self.created.date()

    @property
    def completed_day(self) -> date | None:
        return self.completed.date() if self.completed else None

    @property
    def corrective(self) -> bool:
        return self.type in CORRECTIVE

    @property
    def end_day(self) -> date | None:
        """The day the work stopped being open: its completion, else the day a closed or
        cancelled work order was closed; None while it is open."""
        if self.completed:
            return self.completed.date()
        if self.status in ("closed", "cancelled") and self.closed:
            return self.closed
        return None

    def open_on(self, d: date) -> bool:
        """Open at the end of day d: created by then and not yet ended."""
        end = self.end_day
        return self.created_day <= d and (end is None or end > d)

    @property
    def hours(self) -> float:
        return math.fsum(x.hours for x in self.labor)

    def hours_through(self, d: date) -> float:
        return math.fsum(x.hours for x in self.labor if x.day <= d)

    @property
    def last_labor(self) -> date | None:
        return max((x.day for x in self.labor), default=None)

    def repair_hours(self) -> float | None:
        """Elapsed hours from start to completion, from the UTC offsets, so a daylight saving
        change neither adds nor removes an hour; None when either is missing or the completion
        comes first."""
        if not self.started or not self.completed or self.completed < self.started:
            return None
        return (self.completed - self.started).total_seconds() / 3600


@dataclass(frozen=True)
class Issue:
    file: str
    line: int
    rule: str
    subject: str
    text: str


@dataclass
class Inputs:
    assets: dict[str, Asset]
    tasks: dict[str, PMTask]
    crew: list[Crew]
    wos: dict[str, WorkOrder]
    labor: list[Labor]
    issues: list[Issue]
    rows_read: int = 0

    @property
    def crafts(self) -> list[str]:
        return sorted({c.craft for c in self.crew})

    @property
    def weeks(self) -> list[date]:
        return sorted({c.week for c in self.crew})

    @property
    def start(self) -> date:
        return self.weeks[0]

    @property
    def end(self) -> date:
        return self.weeks[-1] + timedelta(days=6)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def capacity(self, craft: str, week: date) -> float:
        return next((c.hours for c in self.crew if c.craft == craft and c.week == week), 0.0)

    def wos_of(self, asset: str) -> list[WorkOrder]:
        return [w for w in self.wos.values() if w.asset == asset]
