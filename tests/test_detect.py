"""Every rule fires on a crafted case and stays quiet on the clean world and its near misses."""

import pytest
from helpers import TASKS, World, day, finding, has, policy, rules_of, stamp

from cmms_lab.metrics import remaining
from cmms_lab.rules import DATA_RULES, REVIEW_RULES, RULES


def test_clean_world_fires_nothing():
    assert World().run().findings == []


@pytest.mark.parametrize("weeks", [8, 12, 20, 30])
def test_clean_world_of_any_length_fires_nothing(weeks):
    assert World(weeks=weeks).run().findings == []


def test_rule_ids_are_sequential():
    assert list(RULES) == [f"CM{n:03d}" for n in range(1, 14)]
    assert REVIEW_RULES + DATA_RULES == tuple(RULES) or \
        list(REVIEW_RULES) + list(DATA_RULES) == list(RULES)


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_has_causes_and_text(rid):
    r = RULES[rid]
    assert r.title and r.about and len(r.causes) >= 2
    assert r.severity == ("review" if rid in REVIEW_RULES else "data")


# CM001 PM compliance


@pytest.mark.parametrize("skips,fires", [((), False), ((3,), False), ((3, 5), False),
                                         ((3, 5, 7), True), ((0, 1, 2, 3), True)])
def test_cm001_threshold(skips, fires):
    w = World(pms=False)
    w.pm_series("PM-A1", skip=skips)
    assert has(w.run(), "CM001", "A1") is fires


@pytest.mark.parametrize("late_days,fires", [(0, False), (1, False), (2, True), (5, True)])
def test_cm001_grace_window_14_day_task(late_days, fires):
    w = World(pms=False)
    w.pm_series("PM-A1", late={1: late_days, 4: late_days, 6: late_days})
    assert has(w.run(), "CM001", "A1") is fires


@pytest.mark.parametrize("late_days,fires", [(2, False), (3, True)])
def test_cm001_grace_window_28_day_task(late_days, fires):
    w = World(pms=False, weeks=30)
    w.pm_series("PM-A3", late={0: late_days, 1: late_days, 3: late_days})
    assert has(w.run(), "CM001", "A3") is fires


def test_cm001_grace_follows_policy():
    w = World(pms=False)
    w.pm_series("PM-A1", late={1: 2, 4: 2, 6: 2})
    assert not has(w.run(policy(pm_grace_pct=20)), "CM001", "A1")
    assert has(w.run(policy(pm_grace_pct=10)), "CM001", "A1")


def test_cm001_needs_min_due():
    w = World(pms=False, weeks=6)
    w.pm_series("PM-A1", skip=(0, 1))
    assert not has(w.run(), "CM001", "A1")
    assert has(w.run(policy(pm_min_due=2)), "CM001", "A1")


def test_cm001_text_and_detail():
    w = World(pms=False)
    w.pm_series("PM-A1", skip=(3, 5), late={7: 4})
    f = finding(w.run(), "CM001", "A1")
    assert f.detail["due"] == 10 and f.detail["late"] == 1 and f.detail["missed"] == 2
    assert f.detail["compliance_pct"] == 70.0
    assert "3 of 10 PMs due" in f.text and "PM compliance 70.0%" in f.text
    assert "PM-A1 every 14 days, 1.4 days" in f.text
    assert f.wos == ("PM-A1-3", "PM-A1-5", "PM-A1-7")
    assert f.first == day(44) and f.last == day(100)


def test_cm001_missing_work_order_counts_as_missed():
    w = World(pms=False)
    w.pm_series("PM-A1")
    for k in (2, 4, 6):
        w.drop(f"PM-A1-{k}")
    f = finding(w.run(), "CM001", "A1")
    assert f.detail["missed"] == 3 and f.wos == ()


def test_cm001_open_pm_is_missed():
    w = World(pms=False)
    w.pm_series("PM-A1", skip=(2, 4, 6))
    for r in w.wos:
        if r["status"] == "cancelled":
            r["status"], r["closed"] = "open", ""
    assert finding(w.run(), "CM001", "A1").detail["missed"] == 3


def test_cm001_closed_without_completion_counts_on_closed_date():
    w = World(pms=False)
    w.pm_series("PM-A1")
    for r in w.wos:
        if r["wo"] in ("PM-A1-1", "PM-A1-3", "PM-A1-5"):
            r["completed"] = ""
    an = w.run()
    assert not has(an, "CM001", "A1") and has(an, "CM012")


def test_cm001_one_finding_per_asset_not_per_task():
    tasks = (("PM-A1", "A1", "x", 14, "MECH", 2.0, day(2)),
             ("PM-A1B", "A1", "y", 14, "MECH", 1.0, day(4)))
    w = World(pms=False, tasks=tasks)
    w.pm_series("PM-A1", skip=(1, 2, 3))
    w.pm_series("PM-A1B", skip=(1, 2, 3))
    an = w.run()
    assert [f.subject for f in an.findings if f.rule == "CM001"] == ["A1"]
    assert finding(an, "CM001").detail["due"] == 20


# CM002 emergencies after a missed PM


def _cm002(n_after=3, before=0, skip=(3,)):
    w = World(pms=False, tasks=TASKS[:1])
    w.pm_series("PM-A1", skip=skip)
    for i in range(before):
        w.done(f"EB{i}", "A1", day(4 + 5 * i), kind="EMERGENCY", code=f"B{i}")
    for i in range(n_after):
        w.done(f"EA{i}", "A1", day(50 + 15 * i), kind="EMERGENCY", code=f"A{i}")
    return w


def test_cm002_fires():
    f = finding(_cm002().run(), "CM002", "A1")
    assert f.detail["missed_due"] == day(44) and f.detail["after"] == 3
    assert f.detail["lag_days"] == 6 and f.wos == ("EA0", "EA1", "EA2")
    assert "The first came on" in f.text


def test_cm002_quiet_with_two():
    assert not has(_cm002(n_after=2).run(), "CM002")


def test_cm002_quiet_without_a_missed_pm():
    assert not has(_cm002(skip=()).run(), "CM002")


def test_cm002_quiet_when_rate_was_already_high():
    assert not has(_cm002(before=6).run(), "CM002")


def test_cm002_ratio_follows_policy():
    w = _cm002(before=1, n_after=4)
    assert has(w.run(), "CM002")
    assert not has(w.run(policy(emergency_rise_ratio=3)), "CM002")


def test_cm002_window_follows_policy():
    w = _cm002()
    assert not has(w.run(policy(emergency_window_days=20)), "CM002")


def test_cm002_corrective_work_does_not_count():
    w = World(pms=False, tasks=TASKS[:1])
    w.pm_series("PM-A1", skip=(3,))
    for i in range(4):
        w.done(f"C{i}", "A1", day(50 + 10 * i), code=f"A{i}")
    assert not has(w.run(), "CM002")


def test_cm002_other_asset_does_not_count():
    w = World(pms=False, tasks=TASKS[:1])
    w.pm_series("PM-A1", skip=(3,))
    for i in range(4):
        w.done(f"E{i}", "A2", day(50 + 10 * i), kind="EMERGENCY", code=f"A{i}")
    assert not has(w.run(), "CM002")


def test_cm002_picks_the_miss_with_most_after():
    w = _cm002(n_after=4, skip=(3, 6))
    assert finding(w.run(), "CM002").detail["after"] == 4


# CM003 repeat failures


@pytest.mark.parametrize("gaps,fires", [((10, 10), True), ((30, 30), True), ((31, 10), False),
                                        ((10, 31), False), ((1, 1), True), ((5,), False)])
def test_cm003_gaps(gaps, fires):
    w = World()
    d = 30
    for i, g in enumerate(gaps):
        d += g
        w.done(f"R{i}", "A2", day(d), code="ROLLER")
    assert has(w.run(), "CM003", "A2 ROLLER") is fires


def test_cm003_codes_must_match():
    w = World()
    w.done("R1", "A2", day(40), code="BELT")
    w.done("R2", "A2", day(50), code="ROLLER-2")
    assert not has(w.run(), "CM003")


def test_cm003_blank_codes_never_chain():
    w = World()
    for i in range(4):
        w.done(f"R{i}", "A1", day(20 + 5 * i), code="")
    an = w.run()
    assert not has(an, "CM003") and has(an, "CM009")


def test_cm003_emergencies_and_corrective_chain_together():
    w = World()
    w.done("R1", "A2", day(40), kind="EMERGENCY", code="ROLLER")
    w.done("R2", "A2", day(50), code="ROLLER")
    f = finding(w.run(), "CM003", "A2 ROLLER")
    assert f.wos == ("CM-2", "R1", "R2") and f.detail["gaps"] == [10, 10]


def test_cm003_two_chains_one_finding():
    w = World()
    for i, d in enumerate((40, 50, 100, 110, 120)):
        w.done(f"R{i}", "A2", day(d), code="ROLLER")
    f = finding(w.run(), "CM003", "A2 ROLLER")
    assert f.detail["chains"] == 2 and len(f.wos) == 6 and "in 2 chains" in f.text


def test_cm003_min_failures_follows_policy():
    w = World()
    w.done("R1", "A2", day(40), code="ROLLER")
    w.done("R2", "A2", day(50), code="ROLLER")
    assert not has(w.run(policy(repeat_min_failures=4)), "CM003")


def test_cm003_cancelled_work_does_not_count():
    w = World()
    w.done("R1", "A2", day(40), code="ROLLER")
    w.add("R2", "A2", created=stamp(day(50)), status="cancelled", closed=day(51),
          code="ROLLER")
    assert not has(w.run(), "CM003")


def test_cm003_case_of_codes_is_ignored():
    w = World()
    w.done("R1", "A2", day(40), code="roller")
    w.done("R2", "A2", day(50), code="Roller")
    assert has(w.run(), "CM003", "A2 ROLLER")


# CM004 backlog


def _backlog(est=300.0, done_day=None):
    w = World()
    if done_day is None:
        w.add("BIG", "A1", "PROJECT", priority=4, est=est, created=stamp(day(10)))
    else:
        w.add("BIG", "A1", "PROJECT", priority=4, est=est, created=stamp(day(10)),
              completed=stamp(day(done_day), 12), status="closed", closed=day(done_day))
    return w


def test_cm004_fires():
    an = _backlog().run()
    f = finding(an, "CM004", "MECH")
    assert f.detail["longest_run"] == 19 and f.detail["weeks_above"] == 19
    assert f.detail["peak_weeks"] == pytest.approx(300 / 48, abs=3 / 48)


def test_cm004_quiet_below_limit():
    assert not has(_backlog(est=150).run(), "CM004")


@pytest.mark.parametrize("done_on,fires", [(27, False), (30, False), (34, False), (35, True),
                                         (40, True)])
def test_cm004_run_length(done_on, fires):
    assert has(_backlog(done_day=done_on).run(), "CM004") is fires


def test_cm004_labor_burns_down_backlog():
    w = _backlog(est=300)
    for k in range(1, 20):
        w.book("BIG", day(7 * k + 1), 40.0)
    an = w.run()
    big = an.inputs.wos["BIG"]
    assert remaining(big, day(27)) == 300 - 3 * 40
    assert remaining(big, an.inputs.end) == 0.0


def test_cm004_capacity_drop_raises_crew_weeks():
    w = _backlog(est=150)
    for k in range(8, 20):
        w.set_capacity(day(7 * k), "MECH", 20.0)
    assert has(w.run(), "CM004", "MECH")


def test_cm004_other_craft_unaffected():
    assert not has(_backlog().run(), "CM004", "ELEC")


# CM005 emergency share


def test_cm005_fires():
    w = World()
    w.done("E1", "A3", day(40), kind="EMERGENCY", hours=150, code="MOTOR")
    f = finding(w.run(), "CM005", "plant")
    assert f.detail["months"] == ["2026-02"] and "E1" in f.wos


def test_cm005_quiet_for_corrective():
    w = World()
    w.done("E1", "A3", day(40), hours=150, code="MOTOR")
    assert not has(w.run(), "CM005")


def test_cm005_small_months_not_judged():
    w = World()
    w.done("E1", "A3", day(40), kind="EMERGENCY", hours=50, code="MOTOR")
    assert not has(w.run(), "CM005")
    assert has(w.run(policy(emergency_share_min_hours=10)), "CM005")


# CM006 schedule compliance


def _sched(weeks=(4, 5, 6), done_n=6, n=10):
    w = World()
    for k in weeks:
        mon = day(7 * k)
        for i in range(n):
            d = mon if i < done_n else mon + __import__("datetime").timedelta(days=7)
            w.done(f"S{k}-{i}", "A3", d, scheduled=mon, code=f"C{k}{i}")
    return w


def test_cm006_fires():
    f = finding(_sched().run(), "CM006", "plant")
    assert len(f.detail["weeks"]) == 3 and len(f.wos) == 12


def test_cm006_needs_three_weeks():
    assert not has(_sched(weeks=(4, 5)).run(), "CM006")


def test_cm006_quiet_when_done():
    assert not has(_sched(done_n=9).run(), "CM006")


def test_cm006_small_weeks_not_judged():
    assert not has(_sched(n=6, done_n=2).run(), "CM006")


def test_cm006_emergencies_are_not_scheduled_work():
    an = _sched(weeks=()).run()
    assert all(w["scheduled"] < 10 for w in an.ctx.schedule)


# CM007 open past target


@pytest.mark.parametrize("pri,created,fires", [(1, 137, False), (1, 136, True), (2, 125, False),
                                               (2, 124, True), (3, 94, False), (3, 93, True),
                                               (4, 19, False), (4, 18, True)])
def test_cm007_target_edges(pri, created, fires):
    w = World()
    w.add("O1", "A1", priority=pri, created=stamp(day(created)))
    assert has(w.run(), "CM007", f"priority {pri}") is fires


def test_cm007_cancelled_never_counts():
    w = World()
    w.add("O1", "A1", priority=1, created=stamp(day(10)), status="cancelled", closed=day(11))
    assert not has(w.run(), "CM007")


def test_cm007_text_names_oldest_and_crafts():
    w = World()
    w.add("O1", "A1", priority=2, created=stamp(day(10)))
    w.add("O2", "A3", priority=2, craft="ELEC", created=stamp(day(20)))
    f = finding(w.run(), "CM007", "priority 2")
    assert "the oldest is O1 on A1, 129 days old" in f.text and "ELEC 1, MECH 1" in f.text


# data-quality rules


def test_cm008_completed_before_created():
    w = World()
    w.done("X", "A1", day(20), code="Z", created=stamp(day(21), 6))
    assert finding(w.run(), "CM008").wos == ("X",)


def test_cm009_missing_failure_code():
    w = World()
    w.done("X", "A1", day(20), code="")
    w.done("Y", "A1", day(21), kind="EMERGENCY", code="")
    assert finding(w.run(), "CM009").wos == ("X", "Y")


def test_cm009_pm_without_code_is_fine():
    assert not has(World().run(), "CM009")


def test_cm010_zero_labor():
    w = World()
    w.done("X", "A1", day(20), code="Z", labor=False)
    assert finding(w.run(), "CM010").wos == ("X",)


def test_cm010_zero_labor_on_project_is_fine():
    w = World()
    w.done("X", "A1", day(20), kind="PROJECT", labor=False)
    assert not has(w.run(), "CM010")


@pytest.mark.parametrize("lag,fires", [(14, False), (15, True), (40, True)])
def test_cm011_close_lag(lag, fires):
    w = World()
    w.done("X", "A1", day(20), code="Z", close_lag=lag)
    assert has(w.run(), "CM011") is fires


def test_cm011_text_has_median():
    w = World()
    w.done("X", "A1", day(20), code="Z", close_lag=20)
    assert "median lag 20 days, longest 20" in finding(w.run(), "CM011").text


def test_cm012_closed_without_completion():
    w = World()
    w.add("X", "A1", "PROJECT", status="closed", closed=day(20), created=stamp(day(10)))
    assert finding(w.run(), "CM012").wos == ("X",)


def test_cm013_lists_rows_left_out():
    w = World()
    w.extra_wo_lines.append("BAD,A1,CM,9,MECH,1,2026-01-06T08:00-06:00,,,,,,open,,,X,Y")
    w.extra_labor_lines.append("NOPE,2026-01-10,MECH,T01,1.0")
    an = w.run()
    assert sorted(f.subject for f in an.findings if f.rule == "CM013") == [
        "labor.csv", "work_orders.csv"]


def test_cm013_shows_at_most_some_lines():
    w = World()
    for i in range(30):
        w.extra_labor_lines.append(f"NOPE{i},2026-01-10,MECH,T01,1.0")
    f = finding(w.run(), "CM013", "labor.csv")
    assert f.events == 30 and "more" in f.text


def test_data_findings_after_review_findings():
    w = _cm002()
    w.done("X", "A1", day(20), code="", close_lag=30)
    sev = [f.severity for f in w.run().findings]
    assert sev == sorted(sev, key=lambda s: s != "review")


def test_findings_hours_are_their_work_orders_labor():
    w = World()
    w.done("R1", "A2", day(40), code="ROLLER", hours=1.25)
    w.done("R2", "A2", day(50), code="ROLLER", hours=0.5)
    f = finding(w.run(), "CM003")
    assert f.hours == 2.0 + 1.25 + 0.5


def test_every_rule_can_fire_together():
    w = _cm002(skip=(3, 5, 7))
    w.done("R0", "A2", day(30), code="ROLLER")
    w.done("R1", "A2", day(40), code="ROLLER")
    w.done("R2", "A2", day(50), code="ROLLER")
    w.add("BIG", "A1", "PROJECT", priority=4, est=400, created=stamp(day(10)))
    w.done("E9", "A3", day(100), kind="EMERGENCY", hours=150, code="MOTOR")
    for k in (4, 5, 6):
        for i in range(10):
            mon = day(7 * k)
            w.done(f"S{k}-{i}", "A3", mon if i < 5 else day(7 * k + 8), scheduled=mon,
                   code=f"C{k}{i}")
    w.add("O1", "A1", priority=1, created=stamp(day(100)))
    w.done("X8", "A1", day(20), code="Z8", created=stamp(day(21), 6))
    w.done("X9", "A1", day(21), code="")
    w.done("X10", "A1", day(22), code="Z10", labor=False)
    w.done("X11", "A1", day(23), code="Z11", close_lag=30)
    w.add("X12", "A1", "PROJECT", status="closed", closed=day(20), created=stamp(day(10)))
    w.extra_labor_lines.append("NOPE,2026-01-10,MECH,T01,1.0")
    assert rules_of(w.run()) == list(RULES)
