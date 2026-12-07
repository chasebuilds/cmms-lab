"""The story finder works from the files alone: it names no asset, craft or date, and finds the
planted stories in the demo and crafted ones in small worlds."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from helpers import TASKS, World, day, demo_run, stamp

from cmms_lab import demo
from cmms_lab.metrics import PMDue
from cmms_lab.story import find_stories, run_start

SRC = (Path(__file__).resolve().parents[1] / "src" / "cmms_lab" / "story.py").read_text(
    encoding="utf-8")
CODE = "\n".join(x for x in SRC.splitlines() if not x.lstrip().startswith("#"))


def test_story_module_has_no_dates():
    assert not re.search(r"\d{4}-\d{2}-\d{2}", CODE)
    assert not re.search(r"date\(\s*\d{4}", CODE)


@pytest.mark.parametrize("name", sorted({a[0] for a in demo.ASSETS}))
def test_story_module_names_no_asset(name):
    assert name not in CODE


@pytest.mark.parametrize("word", ["MECH", "ELEC", "BELT-TRACK", "CAVITATION", demo.PUMP,
                                  demo.REPEAT_ASSET, demo.REPEAT_CODE])
def test_story_module_names_no_craft_code_or_planted_asset(word):
    assert word not in CODE


def test_story_module_does_not_import_demo():
    assert "demo" not in re.findall(r"^(?:from|import)\s+\S+", CODE, re.M).__str__()


def _due(d, status):
    return PMDue("T", "A", "MECH", d, 14, 1.4, "", None, status)


@pytest.mark.parametrize("statuses,start_idx", [
    (["on time", "on time", "missed"], 2), (["on time", "missed", "on time", "missed"], 1),
    (["missed", "on time", "on time", "on time", "missed"], 4),
    (["late", "missed", "missed"], 0), (["on time", "on time", "on time"], 2)])
def test_run_start(statuses, start_idx):
    dues = [_due(date(2026, 1, 1) + timedelta(days=14 * i), s) for i, s in enumerate(statuses)]
    assert run_start(dues, dues[-1].due) == dues[start_idx].due


def test_clean_world_tells_no_story():
    assert World().run().stories == []


def _pm_world():
    w = World(pms=False, tasks=TASKS[:1])
    for k in range(2, 5):
        w.set_capacity(day(7 * k), "MECH", 24.0)
    w.pm_series("PM-A1", skip=(2, 3, 4))
    for i in range(3):
        w.done(f"E{i}", "A1", day(66 + 12 * i), kind="EMERGENCY", code=f"X{i}")
    return w


def test_pm_story_in_a_small_world():
    s = next(s for s in _pm_world().run().stories if s["kind"] == "pm")
    assert s["subject"] == "A1" and s["first_day"] == day(30)
    assert s["missed"] == s["checked"] >= 1 and s["first_emergency"] == day(66)
    assert s["dip_weeks"] >= 3 and s["lowest_capacity_pct"] == 50.0
    assert "PMs stopped being done on time from the one due" in s["text"]
    assert "Likely causes to check:" in s["text"]


def test_repeat_story_in_a_small_world():
    w = World()
    for i, d in enumerate((40, 55, 70)):
        w.done(f"R{i}", "A2", day(d), code="ROLLER", cause="MISALIGNMENT")
    s = next(s for s in w.run().stories if s["kind"] == "repeat")
    assert s["subject"] == "A2 ROLLER" and s["events"] == 4
    assert "MISALIGNMENT 3" in s["text"]


def test_backlog_story_in_a_small_world():
    w = World()
    w.add("BIG", "A3", "PROJECT", priority=4, craft="ELEC", est=400, created=stamp(day(80)))
    s = next(s for s in w.run().stories if s["kind"] == "backlog")
    assert s["subject"] == "ELEC" and s["first_half_weeks"] < s["second_half_weeks"]
    assert 0 < s["share_pct"] <= 100


def test_story_needs_min_events():
    from helpers import policy

    w = World()
    for i, d in enumerate((40, 55, 70)):
        w.done(f"R{i}", "A2", day(d), code="ROLLER")
    assert not any(s["kind"] == "repeat" for s in w.run(policy(story_min_events=5)).stories)


# the demo

D, AN = demo_run()
STORY = {s["kind"]: s for s in AN.stories}


def test_demo_has_three_stories():
    assert [s["kind"] for s in AN.stories] == ["pm", "repeat", "backlog"]


def test_demo_pump_story():
    s = STORY["pm"]
    assert s["subject"] == demo.PUMP and s["craft"] == "MECH"
    assert demo.DIP_FROM <= s["first_day"] <= demo.DIP_TO + timedelta(days=14)
    assert s["first_emergency"] > s["first_day"]
    assert (s["first_emergency"] - s["first_day"]).days >= 14
    assert s["dip_weeks"] >= 3 and s["lowest_capacity_pct"] < 85


def test_demo_conveyor_story():
    s = STORY["repeat"]
    assert s["subject"] == f"{demo.REPEAT_ASSET} {demo.REPEAT_CODE}"
    assert demo.REPEAT_FROM <= s["first_day"] and s["last_day"] <= demo.REPEAT_TO
    assert s["events"] >= 6


def test_demo_backlog_story():
    s = STORY["backlog"]
    assert s["subject"] == "ELEC"
    assert s["first_day"] >= demo.START + timedelta(weeks=demo.WEEKS // 2)
    assert s["second_half_weeks"] > 2 * s["first_half_weeks"]


@pytest.mark.parametrize("kind", ["pm", "repeat", "backlog"])
def test_demo_story_is_not_at_every_period(kind):
    assert 0 < STORY[kind]["share_pct"] < 100


@pytest.mark.parametrize("kind", ["pm", "repeat", "backlog"])
def test_demo_story_has_a_chart_that_names_its_series(kind):
    c = STORY[kind]["chart"]
    assert c["title"] and c["what"].startswith("Each value is")
    assert all(len(v) == len(c["labels"]) for _, v in c["series"])
    assert len({n for n, _ in c["series"]}) == len(c["series"])


@pytest.mark.parametrize("kind", ["pm", "repeat", "backlog"])
def test_demo_story_text_has_causes_to_check(kind):
    assert "Likely causes to check:" in STORY[kind]["text"]


def test_find_stories_is_deterministic():
    assert find_stories(AN) == AN.stories
