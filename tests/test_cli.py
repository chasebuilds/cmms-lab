"""The command line, in process and as `python -m cmms_lab` in a child process."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import World, day

from cmms_lab import __version__
from cmms_lab.cli import main
from cmms_lab.policy import POLICY_TOML
from cmms_lab.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"


@pytest.fixture
def clean(tmp_path):
    return World().write(tmp_path / "clean")


@pytest.fixture
def dirty(tmp_path):
    w = World()
    w.done("X", "A1", day(20), code="")
    w.done("Y", "A2", day(25), code="Z", close_lag=30)
    return w.write(tmp_path / "dirty")


def test_rules(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out
    for rid, r in RULES.items():
        assert rid in out and r.title in out


def test_policy_stdout(capsys):
    assert main(["policy"]) == 0
    assert capsys.readouterr().out == POLICY_TOML


def test_policy_to_file(tmp_path):
    assert main(["policy", "-o", str(tmp_path / "p.toml")]) == 0
    assert (tmp_path / "p.toml").read_text(encoding="utf-8") == POLICY_TOML


@pytest.mark.parametrize("fmt,start", [("text", "cmms-lab report"), ("json", "{"),
                                       ("html", "<!doctype html>"), ("csv", "rank,rule")])
def test_analyze_formats(clean, capsys, fmt, start):
    assert main(["analyze", str(clean), "--format", fmt]) == 0
    assert capsys.readouterr().out.startswith(start)


def test_report_alias(clean, capsys):
    assert main(["report", str(clean)]) == 0
    assert capsys.readouterr().out.startswith("cmms-lab report")


def test_analyze_output_file(clean, tmp_path):
    out = tmp_path / "r.json"
    assert main(["analyze", str(clean), "--format", "json", "-o", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["tool"] == "cmms-lab"


def test_analyze_out_dir(clean, tmp_path):
    assert main(["analyze", str(clean), "--out-dir", str(tmp_path / "o")]) == 0
    assert sorted(p.name for p in (tmp_path / "o").iterdir()) == [
        "findings.csv", "report.html", "report.json", "report.txt"]


def test_output_files_have_unix_newlines(clean, tmp_path):
    main(["analyze", str(clean), "--out-dir", str(tmp_path / "o")])
    for p in (tmp_path / "o").iterdir():
        assert b"\r" not in p.read_bytes()


def test_check_clean_exits_zero(clean, capsys):
    assert main(["check", str(clean)]) == 0
    assert capsys.readouterr().out.count("\n") == 1


def test_check_data_finding_exits_one(dirty, capsys):
    assert main(["check", str(dirty)]) == 1
    out = capsys.readouterr().out
    assert "CM009" in out and "CM011" in out


def test_check_rule_filter(dirty, capsys):
    assert main(["check", str(dirty), "--rule", "cm009"]) == 1
    out = capsys.readouterr().out
    assert "CM009" in out and "CM011" not in out


def test_check_review_rule_only_exits_zero(dirty, capsys):
    assert main(["check", str(dirty), "--rule", "CM003"]) == 0


def test_check_unknown_rule(dirty, capsys):
    assert main(["check", str(dirty), "--rule", "CM999"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_check_unknown_asset(dirty, capsys):
    assert main(["check", str(dirty), "--asset", "ZZ"]) == 2
    assert "unknown asset" in capsys.readouterr().err


def test_check_asset_filter(tmp_path, capsys):
    w = World()
    for i, d in enumerate((40, 50)):
        w.done(f"R{i}", "A2", day(d), code="ROLLER")
    folder = w.write(tmp_path / "r")
    assert main(["check", str(folder), "--asset", "A2"]) == 0
    assert "A2 ROLLER" in capsys.readouterr().out
    assert main(["check", str(folder), "--asset", "A1"]) == 0
    assert "ROLLER" not in capsys.readouterr().out


def test_missing_folder(tmp_path, capsys):
    assert main(["analyze", str(tmp_path / "none")]) == 2
    assert "not a folder" in capsys.readouterr().err


def test_bad_input_file(clean, capsys):
    (clean / "assets.csv").write_text("asset\nA1\n", encoding="utf-8")
    assert main(["analyze", str(clean)]) == 2
    assert "missing column" in capsys.readouterr().err


def test_bad_policy(clean, tmp_path, capsys):
    p = tmp_path / "p.toml"
    p.write_text("[thresholds]\nrepeat_days = -1\n", encoding="utf-8")
    assert main(["analyze", str(clean), "--policy", str(p)]) == 2
    assert "repeat_days" in capsys.readouterr().err


def test_policy_in_folder_is_used(dirty, capsys):
    (dirty / "policy.toml").write_text("[thresholds]\nclose_lag_days = 60\n", encoding="utf-8")
    main(["check", str(dirty)])
    assert "CM011" not in capsys.readouterr().out


def test_demo_with_seed(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d"), "--seed", "7", "--inputs-only"]) == 0
    assert "wrote 6 files" in capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out


def test_no_command_is_usage_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


def _child(*args):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p),
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-m", "cmms_lab", *args], capture_output=True,
                          text=True, encoding="utf-8", cwd=ROOT, env=env, check=False)


def test_python_m_rules():
    r = _child("rules")
    assert r.returncode == 0 and "CM001" in r.stdout


def test_python_m_check_exit_code():
    r = _child("check", str(EX))
    assert r.returncode == 1 and r.stdout.startswith("rank,rule")


def test_python_m_text_report():
    r = _child("analyze", str(EX))
    assert r.returncode == 0
    assert r.stdout == (EX / "out" / "report.txt").read_text(encoding="utf-8")
