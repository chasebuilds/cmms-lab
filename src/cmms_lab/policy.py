"""Thresholds, grace windows, story settings and the data label, read from a small TOML file.

Every number here is a local example to tune, not a standard. The metric definitions are
modeled on common maintenance KPIs (e.g. SMRP-style definitions); the values are not taken
from any standard and nothing here claims compliance with one. `synthetic` and `organisation`
say whose data this is: the report only calls data synthetic when the policy says so, so real
data is never labelled synthetic.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

POLICY_TOML = """\
# cmms-lab policy. Every value is a local example to tune, not a standard.
name = "Example policy (local thresholds, not a standard)"
organisation = "Example organisation"
synthetic = false              # true only for generated data; real data is never labelled so

[thresholds]
pm_grace_pct = 10              # PM on time: done by its due date plus this share of the interval
pm_grace_min_days = 1          # and the grace window is never shorter than this many days
pm_compliance_min_pct = 80     # CM001: an asset's PM compliance below this
pm_min_due = 4                 # CM001: at least this many judgeable PMs due on the asset
emergency_window_days = 90     # CM002: emergencies counted this many days after a missed PM
emergency_after_min = 3        # CM002: at least this many in that window
emergency_rise_ratio = 2       # CM002: and at least this many times the asset's own rate before
repeat_days = 30               # CM003: a failure with the same code this soon after the last
repeat_min_failures = 3        # CM003: a chain of at least this many failures
backlog_max_weeks = 4          # CM004: total backlog of a craft above this many crew-weeks
backlog_min_run = 4            # CM004: for at least this many weeks in a row
capacity_avg_weeks = 4         # crew-weeks divide by mean available hours over this many weeks
emergency_share_max_pct = 20   # CM005: emergency share of a month's labor hours above this
emergency_share_min_hours = 100  # CM005: months with at least this many labor hours are judged
schedule_compliance_min_pct = 75  # CM006: a week's schedule compliance below this
schedule_min_wos = 10          # CM006: weeks with at least this many scheduled are judged
schedule_min_weeks = 3         # CM006: a finding needs at least this many weeks below
target_days_p1 = 2             # CM007: open longer than this many days, priority 1
target_days_p2 = 14            # CM007: priority 2
target_days_p3 = 45            # CM007: priority 3
target_days_p4 = 120           # CM007: priority 4
close_lag_days = 14            # CM011: closed more than this many days after the last labor
mtbf_min_failures = 3          # MTBF shown only from this many failures ("too few failures")
mttr_min_repairs = 3           # MTTR shown only from this many timed repairs

[story]
min_events = 3                 # a story needs at least this many events (failures, weeks)
dip_pct = 85                   # a week below this share of the craft's median capacity is a dip
"""

THRESHOLD_KEYS = (
    "pm_grace_pct", "pm_grace_min_days", "pm_compliance_min_pct", "pm_min_due",
    "emergency_window_days", "emergency_after_min", "emergency_rise_ratio", "repeat_days",
    "repeat_min_failures", "backlog_max_weeks", "backlog_min_run", "capacity_avg_weeks",
    "emergency_share_max_pct", "emergency_share_min_hours", "schedule_compliance_min_pct",
    "schedule_min_wos", "schedule_min_weeks", "target_days_p1", "target_days_p2",
    "target_days_p3", "target_days_p4", "close_lag_days", "mtbf_min_failures",
    "mttr_min_repairs")
INT_KEYS = {"pm_min_due", "emergency_window_days", "emergency_after_min", "repeat_days",
            "repeat_min_failures", "backlog_min_run", "capacity_avg_weeks", "schedule_min_wos",
            "schedule_min_weeks", "target_days_p1", "target_days_p2", "target_days_p3",
            "target_days_p4", "close_lag_days", "mtbf_min_failures", "mttr_min_repairs"}
ZERO_OK = {"pm_grace_pct", "pm_grace_min_days", "close_lag_days", "emergency_share_min_hours"}
PERCENT_KEYS = {"pm_grace_pct", "pm_compliance_min_pct", "emergency_share_max_pct",
                "schedule_compliance_min_pct"}
STORY_KEYS = {"min_events": "story_min_events", "dip_pct": "story_dip_pct"}


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Policy:
    name: str = "Example policy (local thresholds, not a standard)"
    organisation: str = "Example organisation"
    synthetic: bool = False
    pm_grace_pct: float = 10
    pm_grace_min_days: float = 1
    pm_compliance_min_pct: float = 80
    pm_min_due: int = 4
    emergency_window_days: int = 90
    emergency_after_min: int = 3
    emergency_rise_ratio: float = 2
    repeat_days: int = 30
    repeat_min_failures: int = 3
    backlog_max_weeks: float = 4
    backlog_min_run: int = 4
    capacity_avg_weeks: int = 4
    emergency_share_max_pct: float = 20
    emergency_share_min_hours: float = 100
    schedule_compliance_min_pct: float = 75
    schedule_min_wos: int = 10
    schedule_min_weeks: int = 3
    target_days_p1: int = 2
    target_days_p2: int = 14
    target_days_p3: int = 45
    target_days_p4: int = 120
    close_lag_days: int = 14
    mtbf_min_failures: int = 3
    mttr_min_repairs: int = 3
    story_min_events: int = 3
    story_dip_pct: float = 85

    def target_days(self, priority: int) -> int:
        return int(getattr(self, f"target_days_p{priority}"))

    def grace_days(self, interval_days: int) -> float:
        """The PM grace window: a share of the interval, never below the minimum."""
        return max(float(self.pm_grace_min_days), interval_days * self.pm_grace_pct / 100)


def _number(where: str, v: Any, positive: bool = True) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        raise PolicyError(f"{where}: expected a number, got {v!r}")
    if v < 0 or (positive and v == 0):
        raise PolicyError(f"{where}: must be above zero, got {v!r}")
    return float(v)


def _whole(where: str, n: float) -> int:
    if n != int(n):
        raise PolicyError(f"{where}: expected a whole number")
    return int(n)


def parse_policy(text: str) -> Policy:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e
    known = {"name", "organisation", "synthetic", "thresholds", "story"}
    extra = set(data) - known
    if extra:
        raise PolicyError(f"unknown policy key: {sorted(extra)[0]}")
    kw: dict[str, Any] = {}
    for key in ("name", "organisation"):
        if key in data:
            if not isinstance(data[key], str) or not data[key].strip():
                raise PolicyError(f"{key}: expected text")
            kw[key] = data[key].strip()
    if "synthetic" in data:
        if not isinstance(data["synthetic"], bool):
            raise PolicyError("synthetic: expected true or false")
        kw["synthetic"] = data["synthetic"]
    for section in ("thresholds", "story"):
        if section in data and not isinstance(data[section], dict):
            raise PolicyError(f"{section}: expected a table")
    for k, v in data.get("thresholds", {}).items():
        if k not in THRESHOLD_KEYS:
            raise PolicyError(f"unknown threshold: {k}")
        where = f"thresholds.{k}"
        n = _number(where, v, positive=k not in ZERO_OK)
        if k in PERCENT_KEYS and n > 100:
            raise PolicyError(f"{where}: a percent, at most 100")
        kw[k] = _whole(where, n) if k in INT_KEYS else n
    for k, v in data.get("story", {}).items():
        name = STORY_KEYS.get(k)
        if not name:
            raise PolicyError(f"unknown story setting: {k}")
        n = _number(f"story.{k}", v)
        if k == "dip_pct" and n > 100:
            raise PolicyError(f"story.{k}: a percent, at most 100")
        kw[name] = _whole(f"story.{k}", n) if k == "min_events" else n
    return Policy(**kw)


def default_policy() -> Policy:
    return parse_policy(POLICY_TOML)


def demo_policy_toml(organisation: str) -> str:
    """The built-in policy with the data label set for generated demo data."""
    out = POLICY_TOML.replace('organisation = "Example organisation"',
                              f'organisation = "{organisation}"')
    return out.replace("synthetic = false              #", "synthetic = true               #")


def load_policy(path: str | Path | None, folder: str | Path | None = None) -> Policy:
    """The policy at path; else policy.toml in the data folder; else the built-in one."""
    if path is None and folder is not None and (Path(folder) / "policy.toml").is_file():
        path = Path(folder) / "policy.toml"
    if path is None:
        return default_policy()
    p = Path(path)
    if not p.is_file():
        raise PolicyError(f"policy file not found: {p}")
    return parse_policy(p.read_text(encoding="utf-8"))
