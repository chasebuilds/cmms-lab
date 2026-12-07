"""Text, JSON and CSV outputs: the same numbers, the shared method text, no negative zero."""

import csv
import io
import json
import re

import pytest
from helpers import World, day, demo_run, policy

from cmms_lab.reports import (
    DEDUP,
    DEFINITIONS,
    FORMULAS,
    LIMITS,
    MODELED,
    findings_csv,
    headline,
    note,
    opt_num,
    ratio_text,
    to_json,
    to_text,
)
from cmms_lab.rules import RULES
from cmms_lab.values import num

D, AN = demo_run()
T = AN.totals
TEXT = to_text(AN)
FLAT = " ".join(TEXT.split())
J = json.loads(to_json(AN))
CSV = list(csv.DictReader(io.StringIO(findings_csv(AN))))


def test_text_first_line_names_organisation():
    assert TEXT.splitlines()[0] == ("cmms-lab report, Synthetic Manufacturing Plant (fictional),"
                                    " cmms-lab 0.1.0")


def test_note_for_synthetic_and_real():
    assert "synthetic" in note(AN.policy).lower()
    assert "synthetic" not in note(policy()).lower() or "not synthetic" in note(policy()).lower()


def test_real_data_is_never_labelled_synthetic():
    an = World().run()
    assert "ynthetic" not in to_text(an).splitlines()[0]
    assert json.loads(to_json(an))["synthetic"] is False


@pytest.mark.parametrize("line", headline(AN))
def test_headline_lines_in_text(line):
    assert " ".join(line.split()) in FLAT


def test_headline_numbers():
    h = " ".join(headline(AN))
    assert f"PM compliance: {num(T['pm_compliance_pct'])}%" in h
    assert f"Schedule compliance: {num(T['schedule_compliance_pct'])}%" in h
    assert f"Emergency share of labor: {num(T['emergency_pct'])}%" in h
    assert f"counted once: {num(T['hours'])}" in h


def test_dedup_totals_consistent():
    assert T["hours_sum"] - T["hours_overlap"] == pytest.approx(T["hours"])
    assert T["hours"] <= T["hours_sum"] and T["wos_shared"] <= T["wos_in_findings"]


def test_demo_has_overlap_to_show():
    assert T["wos_shared"] > 0 and T["hours_overlap"] > 0


@pytest.mark.parametrize("text", [MODELED, DEDUP])
def test_method_text_in_text_report(text):
    assert " ".join(text.split()) in FLAT


@pytest.mark.parametrize("term,meaning", DEFINITIONS)
def test_definitions_in_json(term, meaning):
    assert J["method"]["definitions"][term] == meaning


@pytest.mark.parametrize("name,_", FORMULAS)
def test_formulas_in_text(name, _):
    assert name in TEXT


@pytest.mark.parametrize("lim", LIMITS)
def test_limits_in_text(lim):
    assert " ".join(lim.split()) in FLAT


def test_modeled_wording():
    assert "modeled on common maintenance KPIs (e.g. SMRP-style definitions)" in MODELED


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_listed_in_text(rid):
    assert rid in TEXT


def test_text_has_likely_causes_not_blame():
    assert "Likely causes to check" in TEXT or "likely causes to check" in TEXT


@pytest.mark.parametrize("v,out", [(None, "too few failures"), (12.345, "12.3"), (-0.0, "0.0")])
def test_opt_num(v, out):
    assert opt_num(v) == out


@pytest.mark.parametrize("v,out", [(None, "no reactive labor"), (2.0, "2.0 to 1"),
                                   (2.04, "2.0 to 1"), (11.25, "11.2 to 1")])
def test_ratio_text(v, out):
    assert ratio_text(v) == out


def test_no_negative_zero_anywhere():
    for s in (TEXT, to_json(AN), findings_csv(AN)):
        assert not re.search(r"(?<![\w.])-0(\.0+)?(?![\d.])", s)


def test_json_round_values():
    def walk(x):
        if isinstance(x, float):
            assert x == round(x, 4) or abs(x) > 1e6
            assert not (x == 0 and str(x).startswith("-"))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(J)


def test_json_is_stable():
    assert to_json(AN) == to_json(AN)


def test_json_thresholds_match_policy():
    for k, v in J["thresholds"].items():
        assert float(v) == float(getattr(AN.policy, k))


def test_json_rules_match_rule_table():
    for rid, r in J["rules"].items():
        assert r["title"] == RULES[rid].title and r["severity"] == RULES[rid].severity
        assert r["count"] == T["rule_counts"][rid]


def test_json_findings_have_rank_and_causes():
    for i, f in enumerate(J["findings"], 1):
        assert f["rank"] == i and f["likely_causes"]


def test_json_mtbf_none_for_small_n():
    small = [a for a in J["assets"] if a["failures"] < AN.policy.mtbf_min_failures]
    assert small and all(a["mtbf_days"] is None for a in small)


def test_csv_header():
    assert list(CSV[0]) == ["rank", "rule", "severity", "title", "subject", "kind", "events",
                            "first", "last", "labor_hours", "work_orders", "detail",
                            "likely_causes"]


def test_csv_labor_hours_match_findings():
    for r, f in zip(CSV, AN.findings, strict=True):
        assert float(r["labor_hours"]) == pytest.approx(f.hours)
        assert int(r["work_orders"]) == len(f.wos)


def test_csv_review_before_data():
    sev = [r["severity"] for r in CSV]
    assert sev == sorted(sev, key=lambda s: s != "review")


def test_empty_world_outputs():
    an = World().run()
    assert "Findings to review: 0" in to_text(an)
    assert findings_csv(an).count("\n") == 1
    assert json.loads(to_json(an))["findings"] == []


def test_text_of_small_world_with_findings():
    w = World()
    w.done("X", "A1", day(20), code="")
    an = w.run()
    assert "CM009" in to_text(an) and "X" in findings_csv(an)
