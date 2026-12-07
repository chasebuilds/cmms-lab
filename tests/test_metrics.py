"""Metrics computed by hand: PM status, MTBF and MTTR (with daylight saving), backlog,
schedule compliance, planned and reactive labor, and labor counted once."""

from datetime import date, datetime, timedelta

import pytest
from helpers import ASSETS, START, World, day, stamp

from cmms_lab.analysis import labor_overlap
from cmms_lab.detect import Finding, runs
from cmms_lab.metrics import (
    compliance,
    done_day,
    failures,
    mean_capacity,
    month_of,
    months,
    observed_days,
    planned,
    pm_dues,
    pm_status,
    remaining,
)
from cmms_lab.model import Labor, WorkOrder, monday
from cmms_lab.policy import default_policy

POL = default_policy()


def _wo(**kw):
    base = {"wo": "W", "asset": "A1", "type": "CM", "priority": 3, "craft": "MECH",
            "est_hours": 2.0, "created": datetime.fromisoformat("2026-01-05T08:00-06:00")}
    return WorkOrder(**{**base, **kw})


@pytest.mark.parametrize("due,done,grace,status", [
    (date(2026, 1, 7), None, 1.4, "missed"), (date(2026, 1, 7), date(2026, 1, 7), 1.4, "on time"),
    (date(2026, 1, 7), date(2026, 1, 1), 1.4, "on time"),
    (date(2026, 1, 7), date(2026, 1, 8), 1.4, "on time"),
    (date(2026, 1, 7), date(2026, 1, 9), 1.4, "late"),
    (date(2026, 1, 7), date(2026, 1, 9), 2.0, "on time"),
    (date(2026, 1, 7), date(2026, 1, 10), 2.8, "late"),
    (date(2026, 1, 7), date(2026, 1, 16), 9.1, "on time"),
    (date(2026, 1, 7), date(2026, 1, 17), 9.1, "late"),
    (date(2026, 1, 7), date(2026, 1, 7), 0.0, "on time"),
    (date(2026, 1, 7), date(2026, 1, 8), 0.0, "late")])
def test_pm_status(due, done, grace, status):
    assert pm_status(due, done, grace) == status


@pytest.mark.parametrize("kw,out", [
    ({"status": "cancelled", "completed": datetime.fromisoformat("2026-01-06T10:00-06:00")},
     None),
    ({"status": "closed", "completed": datetime.fromisoformat("2026-01-06T10:00-06:00"),
      "closed": date(2026, 1, 20)}, date(2026, 1, 6)),
    ({"status": "closed", "closed": date(2026, 1, 20)}, date(2026, 1, 20)),
    ({"status": "open"}, None),
    ({"status": "open", "completed": datetime.fromisoformat("2026-01-06T23:30-06:00")},
     date(2026, 1, 6))])
def test_done_day(kw, out):
    assert done_day(_wo(**kw)) == out


def test_done_day_uses_the_local_date_written():
    w = _wo(status="closed", completed=datetime.fromisoformat("2026-01-06T23:30-06:00"))
    assert done_day(w) == date(2026, 1, 6)


def test_compliance():
    assert compliance([]) is None


def test_pm_dues_cover_every_due_with_grace_inside_window():
    inp = World().inputs()
    dues = pm_dues(inp, POL)
    a1 = [d.due for d in dues if d.task == "PM-A1"]
    assert a1 == [day(2 + 14 * k) for k in range(10)]
    a3 = [d.due for d in dues if d.task == "PM-A3"]
    assert a3 == [day(1 + 28 * k) for k in range(5)]
    assert all(d.status == "on time" for d in dues)


def test_pm_due_too_close_to_end_is_not_judged():
    tasks = (("PM-A1", "A1", "x", 14, "MECH", 2.0, START + timedelta(days=139)),)
    w = World(tasks=tasks, pms=False)
    assert pm_dues(w.inputs(), POL) == []


def test_pm_due_before_window_is_not_judged():
    tasks = (("PM-A1", "A1", "x", 14, "MECH", 2.0, START - timedelta(days=28)),)
    w = World(tasks=tasks, pms=False)
    assert pm_dues(w.inputs(), POL)[0].due == START


def test_pm_due_picks_earliest_done_duplicate():
    w = World(pms=False)
    w.pm_series("PM-A1")
    w.done("DUP", "A1", day(6), kind="PM", pm_task="PM-A1", due=day(2))
    d = next(x for x in pm_dues(w.inputs(), POL) if x.due == day(2))
    assert d.wo == "PM-A1-0" and d.status == "on time"


# MTBF and MTTR


def _failures(n, asset="A1", hours=(3.0, 1.5, 2.0, 4.0, 2.5)):
    w = World(pms=False)
    for i in range(n):
        w.done(f"F{i}", asset, day(10 + 20 * i), code=f"X{i}", hours=hours[i])
    return w


@pytest.mark.parametrize("n", [3, 4, 5])
def test_mtbf_hand_computed(n):
    rel = {r["asset"]: r for r in _failures(n).run().assets}
    assert rel["A1"]["failures"] == n
    assert rel["A1"]["mtbf_days"] == pytest.approx(140 / n)


@pytest.mark.parametrize("n", [0, 1, 2])
def test_mtbf_too_few_failures(n):
    rel = {r["asset"]: r for r in _failures(n).run().assets}
    assert rel["A1"]["mtbf_days"] is None and rel["A1"]["mttr_hours"] is None


@pytest.mark.parametrize("n,mean", [(3, (3 + 1.5 + 2) / 3), (4, (3 + 1.5 + 2 + 4) / 4),
                                    (5, (3 + 1.5 + 2 + 4 + 2.5) / 5)])
def test_mttr_hand_computed(n, mean):
    rel = {r["asset"]: r for r in _failures(n).run().assets}
    assert rel["A1"]["mttr_hours"] == pytest.approx(mean) and rel["A1"]["repairs"] == n


def test_mtbf_min_failures_from_policy():
    from helpers import policy

    rel = {r["asset"]: r for r in _failures(2).run(policy(mtbf_min_failures=2)).assets}
    assert rel["A1"]["mtbf_days"] == 70


def test_untimed_repair_is_left_out_of_mttr():
    w = _failures(4)
    w.wos[0]["started"] = ""
    rel = {r["asset"]: r for r in w.run().assets}
    assert rel["A1"]["repairs"] == 3 and rel["A1"]["failures"] == 4
    assert rel["A1"]["mttr_hours"] == pytest.approx((1.5 + 2 + 4) / 3)


def test_completion_before_start_is_untimed():
    w = _failures(3)
    w.wos[0]["completed"] = stamp(day(10), 8)
    rel = {r["asset"]: r for r in w.run().assets}
    assert rel["A1"]["repairs"] == 2 and rel["A1"]["mttr_hours"] is None


def test_cancelled_is_not_a_failure():
    w = _failures(3)
    w.wos[0]["status"] = "cancelled"
    assert len(failures(w.inputs())["A1"]) == 2


def test_pm_is_not_a_failure():
    fails = failures(World().inputs())
    assert [w.wo for w in fails["A1"]] == ["CM-1"]
    assert all(w.type in ("CM", "EMERGENCY") for v in fails.values() for w in v)


@pytest.mark.parametrize("year,days", [(2010, 140), (2026, 140), (2027, 0)])
def test_observed_days(year, days):
    assert observed_days(World().inputs(), year) == days


def test_observed_days_partial_year():
    w = World(weeks=60, start=date(2025, 6, 2))
    assert observed_days(w.inputs(), 2026) == (w.end - date(2026, 1, 1)).days + 1


def test_class_reliability_pools_assets():
    assets = ASSETS + (("A4", "Second pump", "pump", "B", "Area 2", 2015),)
    w = World(assets=assets, pms=False)
    for i, (a, d) in enumerate((("A1", 10), ("A4", 30), ("A1", 50), ("A4", 70))):
        w.done(f"F{i}", a, day(d), code=f"X{i}", hours=2.0)
    pump = next(r for r in w.run().classes if r["class"] == "pump")
    assert pump["assets"] == 2 and pump["failures"] == 4
    assert pump["mtbf_days"] == pytest.approx(280 / 4) and pump["mttr_hours"] == 2.0


@pytest.mark.parametrize("start,end,hours", [
    ("2026-03-08T01:00-06:00", "2026-03-08T03:30-05:00", 1.5),
    ("2026-03-07T23:00-06:00", "2026-03-08T04:00-05:00", 4.0),
    ("2025-11-02T01:30-05:00", "2025-11-02T01:30-06:00", 1.0),
    ("2025-11-02T00:40-05:00", "2025-11-02T03:10-06:00", 3.5),
    ("2026-01-05T08:00-06:00", "2026-01-05T09:45-06:00", 1.75),
    ("2026-01-05T14:00Z", "2026-01-05T09:00-06:00", 1.0)])
def test_repair_hours_use_offsets_across_daylight_saving(start, end, hours):
    w = _wo(started=datetime.fromisoformat(start.replace("Z", "+00:00")),
            completed=datetime.fromisoformat(end))
    assert w.repair_hours() == pytest.approx(hours)


def test_dst_repair_in_a_world():
    w = World(start=date(2026, 2, 2), weeks=10, pms=False)
    row = w.done("D", "A1", date(2026, 3, 8), code="X")
    row["started"], row["completed"] = "2026-03-08T01:00-06:00", "2026-03-08T03:30-05:00"
    assert w.inputs().wos["D"].repair_hours() == 1.5


# backlog pieces


def test_remaining_never_negative():
    w = _wo(est_hours=2.0)
    w.labor.append(Labor("W", date(2026, 1, 6), "MECH", "T01", 5.0))
    assert remaining(w, date(2026, 1, 7)) == 0.0
    assert remaining(w, date(2026, 1, 5)) == 2.0


@pytest.mark.parametrize("d,open_", [(date(2026, 1, 4), False), (date(2026, 1, 5), True),
                                     (date(2026, 1, 9), True), (date(2026, 1, 10), False)])
def test_open_on(d, open_):
    w = _wo(status="closed", completed=datetime.fromisoformat("2026-01-10T09:00-06:00"))
    assert w.open_on(d) is open_


def test_cancelled_ends_on_closed_date():
    w = _wo(status="cancelled", closed=date(2026, 1, 8))
    assert w.open_on(date(2026, 1, 7)) and not w.open_on(date(2026, 1, 8))


def test_mean_capacity_window():
    w = World()
    w.set_capacity(day(7), "MECH", 24.0)
    inp = w.inputs()
    assert mean_capacity(inp, "MECH", day(0), 4) == 48.0
    assert mean_capacity(inp, "MECH", day(7), 4) == 36.0
    assert mean_capacity(inp, "MECH", day(35), 4) == 48.0
    assert mean_capacity(inp, "MECH", day(21), 4) == 42.0


def test_ready_backlog_is_part_of_total():
    w = World()
    w.add("R", "A1", est=40, created=stamp(day(10)), ready=day(20).isoformat())
    w.add("N", "A1", est=30, created=stamp(day(10)))
    rows = w.run().ctx.backlog["MECH"]
    wk3 = rows[3]
    assert wk3["ready_hours"] >= 40 and wk3["total_hours"] >= 70
    assert rows[1]["ready_hours"] < 40 <= rows[3]["ready_hours"]
    assert all(r["ready_hours"] <= r["total_hours"] for r in rows)


def test_zero_capacity_gives_none():
    w = World()
    for k in range(20):
        w.set_capacity(day(7 * k), "ELEC", 0.0)
    rows = w.run().ctx.backlog["ELEC"]
    assert all(r["total_weeks"] is None for r in rows)


@pytest.mark.parametrize("flags,out", [([], []), ([False], []), ([True], [(0, 1)]),
                                       ([True, True, False, True], [(0, 2), (3, 1)]),
                                       ([False, True, True, True], [(1, 3)])])
def test_runs(flags, out):
    assert runs(flags) == out


# schedule, planned and reactive


@pytest.mark.parametrize("kind,scheduled,out", [("PM", True, True), ("CM", True, True),
                                                ("CM", False, False), ("EMERGENCY", True, False),
                                                ("PROJECT", True, True),
                                                ("PROJECT", False, False)])
def test_planned_definition(kind, scheduled, out):
    assert planned(_wo(type=kind, scheduled=date(2026, 1, 6) if scheduled else None)) is out


def test_planned_and_reactive_shares():
    w = World(pms=False)
    w.done("P", "A1", day(10), hours=6.0, code="X")
    w.done("U", "A1", day(11), hours=2.0, code="Y", scheduled=False)
    w.wos[-1]["scheduled"] = ""
    w.done("E", "A1", day(12), kind="EMERGENCY", hours=2.0, code="Z")
    t = w.run().totals
    assert t["labor_hours"] == 10.0
    assert t["planned_pct"] == 60.0 and t["reactive_pct"] == 40.0
    assert t["emergency_pct"] == 20.0 and t["planned_to_reactive"] == 1.5


def test_planned_to_reactive_none_without_reactive():
    w = World(pms=False)
    w.done("P", "A1", day(10), hours=6.0, code="X")
    assert w.run().totals["planned_to_reactive"] is None


def test_schedule_week_counts():
    w = World(pms=False)
    mon = day(14)
    w.done("S1", "A1", mon, scheduled=mon, code="A")
    w.done("S2", "A1", mon + timedelta(days=6), scheduled=mon, code="B")
    w.done("S3", "A1", mon + timedelta(days=7), scheduled=mon, code="C")
    w.done("E1", "A1", mon, kind="EMERGENCY", code="D")
    row = w.run().ctx.schedule[2]
    assert (row["week"], row["scheduled"], row["done"]) == (mon, 3, 2)
    assert row["not_done"] == ["S3"] and row["judged"] is False


def test_schedule_judged_from_min_wos():
    from helpers import policy

    w = World(pms=False)
    mon = day(14)
    w.done("S1", "A1", mon, scheduled=mon, code="A")
    assert w.run(policy(schedule_min_wos=1)).ctx.schedule[2]["judged"]


def test_schedule_compliance_total():
    w = World()
    t = w.run().totals
    assert t["scheduled"] == t["scheduled_done"] > 0 and t["schedule_compliance_pct"] == 100.0


# months


def test_months_cover_window():
    assert months(World().inputs()) == ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]


def test_month_of():
    assert month_of(date(2026, 12, 31)) == "2026-12"


@pytest.mark.parametrize("d,m", [(date(2026, 1, 5), date(2026, 1, 5)),
                                 (date(2026, 1, 11), date(2026, 1, 5)),
                                 (date(2026, 3, 8), date(2026, 3, 2)),
                                 (date(2025, 11, 2), date(2025, 10, 27))])
def test_monday(d, m):
    assert monday(d) == m


def test_monthly_labor_by_labor_date_not_completion():
    w = World(pms=False)
    w.done("X", "A1", day(26), hours=2.0, code="X")
    w.book("X", day(27), 5.0)
    ml = {m["month"]: m for m in w.run().ctx.monthly}
    assert ml["2026-01"]["hours"] == 2.0 and ml["2026-02"]["hours"] == 5.0


def test_labor_outside_window_is_not_counted():
    w = World(pms=False)
    w.done("X", "A1", day(26), hours=2.0, code="X")
    w.book("X", day(200), 5.0)
    assert w.run().totals["labor_hours"] == 2.0


def test_monthly_counts_by_type():
    w = World()
    mc = w.run().totals["monthly_counts"]
    in_window = [r for r in w.wos if r["type"] == "PM" and r["created"][:10] >= str(START)]
    assert mc["2026-01"]["CM"] == 1 and sum(v["PM"] for v in mc.values()) == len(in_window)
    assert len(in_window) == len([r for r in w.wos if r["type"] == "PM"]) - 2


# labor counted once


def _f(rule, wos, hours):
    return Finding(rule, rule, "asset", "A1", tuple(wos), len(wos), None, None, "", hours=hours)


def test_labor_overlap_counts_each_work_order_once():
    w = World(pms=False)
    w.done("X", "A1", day(10), hours=3.0, code="X")
    w.done("Y", "A1", day(11), hours=2.0, code="Y")
    w.done("Z", "A1", day(12), hours=1.0, code="Z")
    inp = w.inputs()
    out = labor_overlap(inp, [_f("CM002", ["X", "Y"], 5.0), _f("CM003", ["Y", "Z"], 3.0)])
    assert out["hours_sum"] == 8.0 and out["hours"] == 6.0 and out["hours_overlap"] == 2.0
    assert out["wos_in_findings"] == 3 and out["wos_shared"] == 1 and out["shared"] == ["Y"]


def test_labor_overlap_empty():
    out = labor_overlap(World().inputs(), [])
    assert out["hours"] == out["hours_sum"] == out["hours_overlap"] == 0.0


def test_labor_overlap_in_totals_of_a_world():
    w = World(pms=False, tasks=())
    for i, d in enumerate((40, 50, 60)):
        w.done(f"R{i}", "A2", day(d), code="ROLLER", hours=1.0)
    w.done("X", "A2", day(70), code="", hours=4.0)
    t = w.run().totals
    assert t["hours"] == 7.0 and t["hours_sum"] == 7.0 and t["wos_shared"] == 0


def test_shared_work_order_dedup_in_a_world():
    w = World(pms=False, tasks=(("PM-A1", "A1", "x", 14, "MECH", 2.0, day(2)),))
    w.pm_series("PM-A1", skip=(3,))
    for i in range(3):
        w.done(f"E{i}", "A1", day(50 + 10 * i), kind="EMERGENCY", code="SEAL", hours=2.0)
    t = w.run().totals
    assert {"CM002", "CM003"} <= {r for r, n in t["rule_counts"].items() if n}
    assert t["hours_sum"] == 12.0 and t["hours"] == 6.0 and t["hours_overlap"] == 6.0
    assert t["wos_shared"] == 3
