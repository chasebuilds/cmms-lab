"""The committed examples are exactly what the generator writes, byte for byte, and the docs
report is the demo report."""

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest
from helpers import demo_run

from cmms_lab.cli import main
from cmms_lab.loader import FILES, load
from cmms_lab.policy import load_policy

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())
OUTPUTS = ["out/findings.csv", "out/report.html", "out/report.json", "out/report.txt"]
JSON = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
_, AN = demo_run()


def test_expected_files_are_committed():
    assert COMMITTED == sorted([*FILES, "policy.toml", *OUTPUTS])


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    d = tmp_path_factory.mktemp("fresh") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_regenerated_bytes(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_no_carriage_returns_in_committed_files(name):
    assert b"\r" not in (EX / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_files_end_with_newline(name):
    assert (EX / name).read_bytes().endswith(b"\n")


def test_docs_report_is_byte_identical_to_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == \
        (EX / "out" / "report.html").read_bytes()


def test_docs_report_matches_a_fresh_demo(fresh):
    a = hashlib.sha256((ROOT / "docs" / "example-report.html").read_bytes()).hexdigest()
    b = hashlib.sha256((fresh / "out" / "report.html").read_bytes()).hexdigest()
    assert a == b


def test_inputs_only(tmp_path):
    assert main(["demo", str(tmp_path / "d"), "--inputs-only"]) == 0
    names = sorted(p.name for p in (tmp_path / "d").iterdir())
    assert names == sorted([*FILES, "policy.toml"])


def test_analyze_of_committed_inputs_reproduces_outputs(tmp_path):
    assert main(["analyze", str(EX), "--out-dir", str(tmp_path / "o")]) == 0
    for name in ("findings.csv", "report.html", "report.json", "report.txt"):
        assert (tmp_path / "o" / name).read_bytes() == (EX / "out" / name).read_bytes(), name


def test_committed_policy_is_the_demo_policy():
    p = load_policy(None, EX)
    assert p.synthetic and p.organisation == "Synthetic Manufacturing Plant (fictional)"


def test_committed_inputs_load():
    inp = load(EX)
    assert len(inp.wos) == len(AN.inputs.wos)


def test_json_counts_match_analysis():
    assert JSON["totals"]["rule_counts"] == AN.totals["rule_counts"]
    assert len(JSON["findings"]) == len(AN.findings)


def test_json_labels_synthetic_from_policy():
    assert JSON["synthetic"] is True
    assert JSON["organisation"] == "Synthetic Manufacturing Plant (fictional)"


def test_findings_csv_rows_match_json():
    rows = list(csv.DictReader(io.StringIO((EX / "out" / "findings.csv").read_text(
        encoding="utf-8"))))
    assert [r["rule"] for r in rows] == [f["rule"] for f in JSON["findings"]]
    assert [int(r["rank"]) for r in rows] == list(range(1, len(rows) + 1))


@pytest.mark.parametrize("name", FILES)
def test_input_files_are_small(name):
    assert (EX / name).stat().st_size < 1_000_000
