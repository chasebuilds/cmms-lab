"""README claims are backed by real output: demo numbers, stories, counts and the rule table."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import demo_run

from cmms_lab import demo
from cmms_lab.loader import FILES
from cmms_lab.model import ASSET_COLUMNS, CREW_COLUMNS, LABOR_COLUMNS, PM_COLUMNS, WO_COLUMNS
from cmms_lab.policy import THRESHOLD_KEYS, default_policy
from cmms_lab.reports import headline
from cmms_lab.rules import RULES
from cmms_lab.values import num

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())
POLICY = default_policy()
D, AN = demo_run()
T = AN.totals
STORY = {s["kind"]: s for s in AN.stories}
COUNT = {r: n for r, n in T["rule_counts"].items()}


def _data(rule):
    return next(f for f in AN.findings if f.rule == rule)


def test_first_line():
    assert README.splitlines()[0] == "# cmms-lab"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/cmms-lab/actions/"
                            "workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/"
                            "cmms-lab/actions)")


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "**This is a review queue, not a verdict.**",
             "![Overview of the cmms-lab report, light theme](docs/overview-light.png)",
             "(docs/assets-dark.png)",
             "[Live example report](https://chasebuilds.github.io/cmms-lab/example-report.html)",
             "## What it answers"]
    at = [README.index(s) for s in order]
    assert at == sorted(at)


def test_who_its_for():
    who = README.split("**Who it's for:**")[1].split("\n\n")[0].lower()
    assert "maintenance manager" in who and "planner" in who


@pytest.mark.parametrize("name,url", [
    ("hvac-fdd", "https://chasebuilds.github.io/hvac-fdd/example-report.html"),
    ("supply-par", "https://chasebuilds.github.io/supply-par/example-report.html")])
def test_related_repo_links(name, url):
    assert f"[{name}]({url})" in README


def test_framing():
    assert "A finding is a pattern in the work order export with likely causes to check" in FLAT
    assert "not a judgment about the crew or anyone in it" in FLAT
    assert ("modeled on common maintenance KPIs (e.g. SMRP-style definitions); this is not an "
            "implementation of any standard and nothing here claims compliance with one") in FLAT
    assert "so real data is never labelled synthetic" in FLAT


def test_fictional_organisation():
    assert demo.ORG in FLAT and len(demo.ASSETS) == 32 and "32 assets" in FLAT


def test_window_claim():
    assert (f"56 weeks from {T['start']} to {T['end']}, {T['assets']} assets, {T['tasks']} PM "
            f"tasks and {T['crafts']} crafts, with both daylight saving changes, "
            f"{demo.DST_DAYS[0]} and {demo.DST_DAYS[1]}, inside the window") in FLAT
    assert T["weeks"] == 56


def test_rows_claim():
    assert (f"{T['rows_read']:,} work order and labor rows read, {T['rows_left_out']} left out "
            "(`CM013`)") in FLAT


@pytest.mark.parametrize("rule,phrase", [
    ("CM011", "work orders closed long after the last labor"),
    ("CM009", "corrective jobs with no failure code"),
    ("CM010", "completed corrective jobs with no labor"),
    ("CM012", "closed with no completion date"),
    ("CM008", "completed before they were created")])
def test_data_quality_counts(rule, phrase):
    assert f"{_data(rule).events} {phrase}" in FLAT


def test_pm_claim():
    assert (f"PM compliance is {num(T['pm_compliance_pct'])}% ({T['pm_on_time']} of "
            f"{T['pm_due']} PMs due, {T['pm_late']} late and {T['pm_missed']} missed)") in FLAT
    assert "a grace window of 10% of the interval, at least 1 day" in FLAT


def test_schedule_and_labor_claim():
    assert (f"Schedule compliance is {num(T['schedule_compliance_pct'])}% "
            f"({T['scheduled_done']} of {T['scheduled']} scheduled") in FLAT
    assert (f"Emergency work is {num(T['emergency_pct'])}% of {num(T['labor_hours'])} labor "
            f"hours; planned work {num(T['planned_pct'])}%, reactive {num(T['reactive_pct'])}%, "
            f"planned to reactive {num(T['planned_to_reactive'])} to 1") in FLAT


def test_findings_claim():
    assert (f"{T['review_findings']} findings to review on {T['assets_with_findings']} assets, "
            f"plus craft, plant and priority findings, and {T['data_findings']} data-quality "
            "findings") in FLAT


def test_dedup_claim():
    assert (f"Their labor is {num(T['hours'])} hours counted once; adding the findings one by "
            f"one gives {num(T['hours_sum'])}, and {num(T['hours_overlap'])} of that is "
            f"{T['wos_shared']} work orders that sit in more than one finding") in FLAT
    assert T["hours_sum"] - T["hours_overlap"] == pytest.approx(T["hours"])


def test_story_count_claim():
    assert "It finds three, from the files alone" in FLAT and len(AN.stories) == 3


def test_pump_story_claim():
    s = STORY["pm"]
    assert f"{s['subject']}, a criticality A pump" in FLAT
    assert f"PMs stopped being done on time from the one due {s['first_day']}" in FLAT
    assert (f"{s['missed']} of the {s['checked']} PMs due from then to {s['missed_due']} were "
            "missed or late") in s["text"]
    assert f"{s['missed']} of the {s['checked']} PMs due from then to {s['missed_due']}" in FLAT
    assert (f"below 85% of its median in {s['dip_weeks']} of the 8 weeks up to that first miss, "
            f"at its lowest {num(s['lowest_capacity_pct'], 0)}%") in FLAT
    lag = (s["first_emergency"] - s["first_day"]).days
    assert f"the first on {s['first_emergency']}, {lag} days after the first missed PM" in FLAT
    m = re.search(r"against (\d+) of (\d+) on time before", s["text"])
    assert f"against {m.group(1)} of {m.group(2)} on time before" in FLAT
    m = re.search(r"and (\d+) in the 90 days after the PM due (\S+) against ([\d.]+) expected",
                  s["text"])
    assert (f"and {m.group(1)} in the 90 days after the PM due {m.group(2)} against "
            f"{m.group(3)} expected") in FLAT


def test_conveyor_story_claim():
    s = STORY["repeat"]
    asset, code = s["subject"].split()
    assert f"{asset}, a criticality A conveyor" in FLAT
    assert (f"{s['events']} failures coded {code} from {s['first_day']} to {s['last_day']}, "
            "median") in FLAT
    m = re.search(r"median (\d+) days apart", s["text"])
    assert f"median {m.group(1)} days apart, {s['events']} of the {s['checked']} failures" in FLAT
    m = re.search(r"completed on (\S+)\. No failure with this code in the (\d+) days", s["text"])
    assert f"completed on {m.group(1)} and no failure" in FLAT
    assert f"in the {m.group(2)} days after the last one" in FLAT


def test_backlog_story_claim():
    s = STORY["backlog"]
    assert (f"a mean of {num(s['first_half_weeks'])} crew-weeks in the first half of the window "
            f"and {num(s['second_half_weeks'])} in the second") in FLAT
    m = re.search(r"in the week of (\S+) and was above it at the end of (\d+) of the (\d+) "
                  r"weeks from then on, peaking at ([\d.]+)", s["text"])
    assert (f"in the week of {m.group(1)} and was above it at the end of {m.group(2)} of the "
            f"{m.group(3)} weeks from then on, peaking at {m.group(4)}") in FLAT
    m = re.search(r"went from (\d+) a week in the first half to (\d+) in the second, while "
                  r"estimated hours of new ELEC work went from (\d+) a week to (\d+)", s["text"])
    assert f"fell from {m.group(1)} a week to {m.group(2)}" in FLAT
    assert f"from {m.group(3)} estimated hours a week to {m.group(4)}" in FLAT
    assert int(m.group(4)) == 2 * int(m.group(3))


def test_story_shares_are_below_100():
    assert all(0 < s["share_pct"] < 100 for s in AN.stories)


def test_mtbf_claim():
    n = T["assets_with_mtbf"]
    assert f"MTBF and MTTR are shown for {n} of {T['assets']} assets" in FLAT
    assert T["assets"] - n == 1 and "the other has fewer than 3 failures" in FLAT


def test_planted_sentence_matches_generator():
    assert f"out from {demo.DIP_FROM} to {demo.DIP_TO}" in FLAT and len(demo.DIP_OUT) == 2
    assert f"skip most {demo.PUMP} PMs until {demo.PUMP_SKIP_TO}" in FLAT
    assert demo.PUMP_SKIP > 0.5
    assert f"fault on {demo.REPEAT_ASSET}" in FLAT
    assert f"a project work order from {demo.REPEAT_FIX_CREATED}" in FLAT
    assert f"an ELEC technician leaving on {demo.ELEC_LEAVES}" in FLAT
    assert all(f"`{c}`" in FLAT for c in demo.CONTRACTORS)
    assert demo.UNREADABLE == 2 and "two unreadable rows" in FLAT


def test_headline_numbers_all_appear():
    h = " ".join(headline(AN))
    for x in (num(T["pm_compliance_pct"]), num(T["schedule_compliance_pct"]),
              num(T["emergency_pct"]), num(T["hours"])):
        assert x in h and x in FLAT


def _collected():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p),
        "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False, env=env)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert m, r.stdout[-500:]
    return int(m.group(1))


def test_test_count_line_form_and_truth():
    m = re.search(r"- (\d+) tests \(the suite collects (\d+) when this was written\), ruff "
                  r"clean\.", README)
    assert m and m.group(1) == m.group(2)
    stated = int(m.group(1))
    assert stated >= 900 and abs(_collected() - stated) <= 25


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_matches_rules(rid):
    m = re.search(rf"\| {rid} \| (\w+) \| (.+?) \|", README)
    assert m and m.group(1) == RULES[rid].severity
    assert m.group(2).split(":")[0] == RULES[rid].title.split(":")[0]


def test_rule_ranges_stated():
    assert "`CM001` to `CM007`" in FLAT and "`CM008` to `CM013`" in FLAT


@pytest.mark.parametrize("cmd", ["demo", "check", "analyze", "policy", "rules"])
def test_quickstart_commands_exist(cmd):
    assert f"cmms-lab {cmd}" in README


@pytest.mark.parametrize("name", [*FILES, "policy.toml", "out/report.html", "out/findings.csv",
                                  "out/report.json", "out/report.txt"])
def test_committed_example_paths_exist(name):
    assert (ROOT / "examples" / "demo" / name).exists()


SECTION = " ".join(README.split("## Input")[1].split("## Definitions")[0].split())


@pytest.mark.parametrize("col", sorted(set(ASSET_COLUMNS + PM_COLUMNS + CREW_COLUMNS
                                           + WO_COLUMNS + LABOR_COLUMNS)))
def test_readme_input_columns_match_the_loader(col):
    assert re.search(rf"\b{col}\b", SECTION), col


@pytest.mark.parametrize("name", FILES)
def test_readme_describes_every_file(name):
    assert f"`{name}`" in SECTION


@pytest.mark.parametrize("term", [
    "failure", "done", "PM due", "grace window", "PM compliance", "crew-week", "backlog",
    "planned", "schedule compliance", "MTBF", "MTTR", "repeat chain", "labor counted once",
    "story"])
def test_definitions_table_has_term(term):
    assert f"| {term} |" in README


QUOTED = re.findall(r"`(\w+)` \((\d+)%?\)", FLAT)


@pytest.mark.parametrize("key,val", sorted(set(QUOTED)))
def test_readme_quotes_policy_defaults(key, val):
    if key in THRESHOLD_KEYS:
        assert float(getattr(POLICY, key)) == float(val)
    else:
        assert float(getattr(POLICY, f"story_{key}")) == float(val)


def test_readme_quotes_most_thresholds():
    keys = {k for k, _ in QUOTED}
    missing = [k for k in THRESHOLD_KEYS if k not in keys and k not in (
        "target_days_p1", "target_days_p2", "target_days_p3", "target_days_p4")]
    assert missing == []


def test_priority_targets_quoted():
    assert (f"({POLICY.target_days_p1}, {POLICY.target_days_p2}, {POLICY.target_days_p3} and "
            f"{POLICY.target_days_p4} days)") in FLAT


def test_grace_examples():
    assert f"{num(POLICY.grace_days(14))} days for a 14-day PM" in FLAT
    assert f"{num(POLICY.grace_days(91))} for a 91-day one" in FLAT


def test_limits_section():
    lim = " ".join(README.split("## Limits")[1].split("## Scope")[0].split())
    assert "Emergency rises after missed PMs show timing, not cause" in lim
    assert "nothing is filled in" in lim


def test_scope_section():
    scope = " ".join(README.split("## Scope")[1].split("## Development")[0].split())
    assert "not engineering advice" in scope and "not a judgment about any person" in scope
