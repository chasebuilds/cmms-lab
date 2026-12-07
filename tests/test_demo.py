"""The synthetic plant: deterministic, a year and more, messy in the ways real exports are,
and still clean enough that the planted stories come through."""

import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta

import pytest
from helpers import demo_run

from cmms_lab import demo
from cmms_lab.loader import load_text

D, AN = demo_run()
INP = AN.inputs
T = AN.totals
WO_ROWS = list(csv.DictReader(io.StringIO(D.work_orders)))
LABOR_ROWS = list(csv.DictReader(io.StringIO(D.labor)))


def test_deterministic():
    a, b = demo.generate(), demo.generate()
    assert a.texts() == b.texts()


def test_other_seed_differs_but_loads():
    other = demo.generate(demo.SEED + 1)
    assert other.texts() != D.texts()
    inp = load_text(*other.texts())
    assert len(inp.wos) > 1000


def test_org_is_fictional():
    assert demo.ORG == "Synthetic Manufacturing Plant (fictional)"


def test_at_least_twelve_months():
    assert INP.days >= 365 and INP.start == demo.START and INP.end == demo.END
    assert len(INP.weeks) == demo.WEEKS


def test_window_contains_both_dst_changes():
    assert INP.start < demo.DST_DAYS[0] < demo.DST_DAYS[1] < INP.end


def test_size_is_small():
    assert demo.total_mb(D) < 3.0


def test_counts_in_a_sensible_range():
    assert 32 == len(INP.assets) and 3 == len(INP.crafts)
    assert 900 < T["work_orders"] < 2000 and 1000 < len(INP.labor) < 3000


@pytest.mark.parametrize("kind", ["PM", "CM", "EMERGENCY", "PROJECT"])
def test_every_type_present(kind):
    assert T["by_type"][kind] > 0


def test_every_priority_present():
    assert {w.priority for w in INP.wos.values()} == {1, 2, 3, 4}


def test_every_status_present():
    assert {w.status for w in INP.wos.values()} == {"open", "closed", "cancelled"}


def test_criticality_classes():
    assert {a.criticality for a in INP.assets.values()} == {"A", "B", "C"}


def test_technicians_are_ids_only():
    techs = {r["tech"] for r in LABOR_ROWS}
    assert techs and all(t[0] in "TC" and t[1:].isdigit() for t in techs)


@pytest.mark.parametrize("utc_offset,month", [("-05:00", 7), ("-06:00", 1)])
def test_offsets_follow_daylight_saving(utc_offset, month):
    stamps = [r["created"] for r in WO_ROWS if r["created"][5:7] == f"{month:02d}"
              and r["created"][4] == "-" and len(r["created"]) > 16]
    assert stamps and all(s.endswith(utc_offset) for s in stamps)


def test_planted_dst_repairs():
    fall = [w for w in INP.wos.values() if w.started and w.completed
            and w.started.date() == demo.DST_DAYS[0] and w.started.utcoffset()
            != w.completed.utcoffset()]
    spring = [w for w in INP.wos.values() if w.started and w.completed
              and w.started.date() == demo.DST_DAYS[1] and w.started.utcoffset()
              != w.completed.utcoffset()]
    assert len(fall) == 1 and len(spring) == 1
    f, s = fall[0], spring[0]
    wall_f = (f.completed.replace(tzinfo=None) - f.started.replace(tzinfo=None))
    wall_s = (s.completed.replace(tzinfo=None) - s.started.replace(tzinfo=None))
    assert f.repair_hours() == wall_f.total_seconds() / 3600 + 1
    assert s.repair_hours() == wall_s.total_seconds() / 3600 - 1


def test_holidays_lower_capacity():
    for h in demo.HOLIDAYS:
        wk = h - timedelta(days=h.weekday())
        if INP.start <= wk <= INP.end:
            row = [c for c in INP.crew if c.week == wk]
            assert row and all(c.hours < c.technicians * demo.HOURS_PER_TECH + 1e-9 or
                               c.technicians == 0 for c in row)


def test_staffing_dip_in_mech():
    med = sorted(INP.capacity("MECH", w) for w in INP.weeks)[len(INP.weeks) // 2]
    dip = [INP.capacity("MECH", w) for w in INP.weeks if demo.DIP_FROM <= w <= demo.DIP_TO]
    assert dip and max(dip) < 0.85 * med


def test_shutdown_brings_contractors():
    techs = {r["tech"] for r in LABOR_ROWS if r["tech"].startswith("C")}
    days = {date.fromisoformat(r["date"]) for r in LABOR_ROWS if r["tech"].startswith("C")}
    assert techs == set(demo.CONTRACTORS)
    assert all(demo.SHUTDOWN <= d < demo.SHUTDOWN + timedelta(days=14) for d in days)


def test_missing_completion_dates():
    assert sum(1 for w in INP.wos.values() if w.status == "closed" and not w.completed) >= 1


def test_blank_failure_codes():
    blank = [w for w in INP.wos.values() if w.corrective and w.status == "closed"
             and not w.failure_code]
    assert 5 <= len(blank) < 0.2 * sum(1 for w in INP.wos.values() if w.corrective)


def test_late_closures():
    lag = [w for w in INP.wos.values() if w.closed and w.last_labor
           and (w.closed - w.last_labor).days > 14]
    assert len(lag) >= 3


def test_unreadable_rows():
    wo = [i for i in INP.issues if i.file == "work_orders.csv"]
    lab = [i for i in INP.issues if i.file == "labor.csv"]
    assert len(wo) == demo.UNREADABLE and T["rows_left_out"] == len(wo) + len(lab)
    garbled = {i.subject for i in wo}
    planted = [i for i in lab if i.subject not in garbled]
    assert len(planted) == 2
    assert {"WO-99017", "'-3.00'"} <= {i.subject for i in planted} | {
        i.text.split(": ")[-1] for i in planted}
    assert all("left out" in i.text for i in lab if i.subject in garbled)


def test_not_every_pm_is_on_time_or_missed():
    assert 60 < T["pm_compliance_pct"] < 99 and T["pm_late"] > 0 and T["pm_missed"] > 0


def test_some_open_work_at_end():
    assert T["open_at_end"] > 0


def test_pump_pms_skipped_after_the_dip():
    dues = [d for d in AN.ctx.dues if d.asset == demo.PUMP]
    after = [d for d in dues if demo.DIP_FROM <= d.due <= demo.PUMP_SKIP_TO]
    before = [d for d in dues if d.due < demo.DIP_FROM]
    assert sum(d.status != "on time" for d in after) >= 2
    assert sum(d.status == "on time" for d in before) >= len(before) - 2
    assert any(d.status == "on time" for d in after) or len(after) < 8


def test_pump_emergencies_follow():
    em = [w.created_day for w in INP.wos.values() if w.asset == demo.PUMP
          and w.type == "EMERGENCY"]
    before = [d for d in em if d < demo.DIP_FROM]
    after = [d for d in em if demo.DIP_FROM + timedelta(days=21) <= d
             <= demo.PUMP_SKIP_TO + timedelta(days=90)]
    assert len(after) >= 3 and len(after) > 2 * len(before)


def test_conveyor_repeats_with_one_code():
    codes = Counter(w.failure_code for w in INP.wos.values() if w.asset == demo.REPEAT_ASSET
                    and w.corrective and demo.REPEAT_FROM <= w.created_day <= demo.REPEAT_TO)
    assert codes.most_common(1)[0][0] == demo.REPEAT_CODE


def test_conveyor_fix_project_exists():
    assert any(w.asset == demo.REPEAT_ASSET and w.type == "PROJECT"
               and w.created_day == demo.REPEAT_FIX_CREATED for w in INP.wos.values())


def test_elec_backlog_rises_in_second_half():
    rows = AN.ctx.backlog["ELEC"]
    half = len(rows) // 2
    first = [r["total_weeks"] for r in rows[:half]]
    second = [r["total_weeks"] for r in rows[half:]]
    assert max(first) < 4 < max(second)


def test_elec_backlog_not_above_limit_every_week():
    second = [r["total_weeks"] for r in AN.ctx.backlog["ELEC"][len(INP.weeks) // 2:]]
    assert 0 < sum(x > 4 for x in second) < len(second)


@pytest.mark.parametrize("craft", ["MECH", "ELEC"])
def test_capacity_is_never_zero(craft):
    assert all(INP.capacity(craft, w) > 0 for w in INP.weeks)


def test_work_order_ids_are_unique_and_formatted():
    ids = [r["wo"] for r in WO_ROWS]
    assert len(ids) == len(set(ids)) and all(i.startswith("WO-") for i in ids)


def test_labor_hours_are_quarter_hours():
    assert all(round(x.hours * 4) == x.hours * 4 for x in INP.labor)


def test_created_stamps_parse_except_garbled():
    bad = [r for r in WO_ROWS if not r["created"].endswith(("-05:00", "-06:00"))
           or r["created"].startswith("2026-13")]
    assert len(bad) == demo.UNREADABLE


def test_generator_uses_local_rng_only():
    import random

    random.seed(1)
    x = random.random()
    demo.generate()
    random.seed(1)
    assert random.random() == x


def test_timestamps_are_aware():
    assert all(isinstance(w.created, datetime) and w.created.tzinfo for w in INP.wos.values())
