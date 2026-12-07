"""Repo hygiene: maintenance domain only, no compliance claims, no em dash, packaging,
screenshots."""

import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# A local .venv, build output, caches and egg-info exist when shipping; never walk them.
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv",
             "venv", ".mypy_cache", "htmlcov"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def skipped(rel):
    return any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel.parts)


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or skipped(p.relative_to(ROOT)):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()
ID = {"ids": lambda p: p.relative_to(ROOT).as_posix()}
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("rel", [".venv/lib/x.py", "build/lib/a.py", "dist/a.txt",
                                 "src/cmms_lab.egg-info/PKG-INFO", "src/__pycache__/a.pyc",
                                 ".pytest_cache/v/x", ".ruff_cache/x", "venv/x.py"])
def test_walk_skips_venv_build_dist_caches_and_egg_info(rel):
    assert skipped(Path(rel))


@pytest.mark.parametrize("rel", ["src/cmms_lab/cli.py", "examples/demo/labor.csv",
                                 "docs/example-report.html", "tests/helpers.py"])
def test_walk_keeps_repo_files(rel):
    assert not skipped(Path(rel))


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "findings.csv", "assets.csv",
            "pm_schedule.csv", "crew.csv", "work_orders.csv", "labor.csv", "policy.toml",
            "report.html", "report.json", "report.txt", "example-report.html", "_style.py",
            ".gitignore", ".gitattributes"} <= names


def test_build_and_cache_leftovers_are_gitignored():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    for pattern in (".venv/", "*.egg-info/", ".pytest_cache/", ".ruff_cache/", "build/", "dist/",
                    "__pycache__/"):
        assert pattern in ignored, pattern


@pytest.mark.parametrize("path", FILES, **ID)
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, **ID)
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


# Words from the project this repo was cut from. Built in pieces so this file does not trip
# its own check.
OLD_WORDS = [re.compile(x, re.I) for x in (
    r"\bP" + r"V\b", "inver" + "ter", "irradi" + "ance", r"\bP" + r"OA\b", "soil" + "ing",
    "clip" + "ping", r"kW" + r"p\b", r"IEC 617" + r"24", "photo" + "voltaic", "so" + "lar")]
DOMAIN = [p for p in FILES if p.relative_to(ROOT).parts[0] in ("src", "docs", "examples")
          or p.name in ("README.md", "pyproject.toml")]


@pytest.mark.parametrize("path", DOMAIN, **ID)
def test_no_words_from_the_old_domain(path):
    text = path.read_text(encoding="utf-8")
    for rx in OLD_WORDS:
        m = rx.search(text)
        assert not m, (rx.pattern, path.name, text[max(m.start() - 30, 0):m.end() + 30])


@pytest.mark.parametrize("word", ["P" + "V array", "inver" + "ter trip", "P" + "OA sensor",
                                  "soil" + "ing loss", "clip" + "ping", "120 kW" + "p",
                                  "IEC 617" + "24-1", "so" + "lar"])
def test_old_word_check_catches_them(word):
    assert any(rx.search(f"the {word} here") for rx in OLD_WORDS)


def test_old_word_check_allows_maintenance_words():
    sample = ("preventive maintenance, PM compliance, backlog, conveyor, pump, poach, pvc pipe, "
              "spoil, coiling, shipping, inverse, kW motor, IEC motor frame")
    assert not any(rx.search(sample) for rx in OLD_WORDS)


def test_css_is_free_of_the_old_domain():
    from cmms_lab._style import CSS

    for rx in OLD_WORDS:
        assert not rx.search(CSS)


# Never claim compliance, certification or guaranteed results. Built in pieces.
CLAIMS = re.compile("|".join((
    r"smrp[- ]comp" + "liant", r"comp" + r"liant with (smrp|the standard)",
    r"smrp[- ]certif" + "ied", r"certif" + r"ied (by|to|under)", r"guaran" + r"teed",
    r"in accordance with smrp", r"conforms? to smrp", r"meets smrp", r"smrp[- ]approved",
    r"endorsed by smrp")), re.I)
SPEAKS = [p for p in FILES if p.relative_to(ROOT).parts[0] in ("src", "docs", "examples")
          or p.name in ("README.md", "pyproject.toml")]


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_no_compliance_or_guarantee_claims(path):
    text = " ".join(path.read_text(encoding="utf-8").split())
    m = CLAIMS.search(text)
    assert not m, (m.group(0) if m else "", path.name)


@pytest.mark.parametrize("phrase", ["SMRP " + "compliant", "SMRP-" + "certified",
                                    "compliant with " + "SMRP", "guaran" + "teed uptime",
                                    "certified to the standard", "meets " + "SMRP"])
def test_claims_check_catches_them(phrase):
    assert CLAIMS.search(f"this is {phrase} here")


def test_claims_check_allows_the_disclaimers():
    assert not CLAIMS.search("modeled on common maintenance KPIs (e.g. SMRP-style definitions); "
                             "nothing here claims compliance with one")


@pytest.mark.parametrize("path", ["README.md", "examples/demo/out/report.txt",
                                  "examples/demo/out/report.html", "docs/example-report.html",
                                  "examples/demo/out/report.json"])
def test_modeled_on_wording_present(path):
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    assert "modeled on common maintenance KPIs (e.g. SMRP-style definitions)" in text


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_every_smrp_mention_is_modeled_on(path):
    text = " ".join(path.read_text(encoding="utf-8").split())
    for m in re.finditer(r"SMRP", text):
        around = text[max(m.start() - 80, 0):m.end() + 40].lower()
        assert "modeled on" in around, around


# Findings describe work and equipment, never people. Built in pieces.
BLAME = re.compile(r"\b(" + "|".join((
    "negl" + "ig\\w*", "incom" + "petent", "la" + "zy", "fau" + "lt of", "bla" + "me\\w*",
    "care" + "less", "slack" + "ing", "under" + "perform\\w*")) + r")\b", re.I)


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_no_words_that_blame_anyone(path):
    m = BLAME.search(path.read_text(encoding="utf-8"))
    assert not m, (m.group(0) if m else "", path.name)


def test_blame_check_catches_them():
    assert BLAME.search("a negl" + "igent tech") and BLAME.search("the fau" + "lt of staff")
    assert not BLAME.search("ground fault alarm, motor fault, default, faults")


PUBLIC = [p for p in FILES
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]


@pytest.mark.parametrize("path", PUBLIC, **ID)
def test_no_local_paths_in_public_files(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x") and LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/cmms-lab")


# Real companies, CMMS products and places never appear. Built in pieces.
BRANDS = re.compile(r"\b(" + "|".join((
    "Max" + "imo", "SA" + "P PM", "Fi" + "ix", "Up" + "Keep", "Lime" + "ble", "eMa" + "int",
    "Infor " + "EAM", "Main" + "tainX", "Gra" + "inger", "Sie" + "mens", "A" + "BB",
    "Grund" + "fos", "Al" + "len-Bradley", "Ken" + "tucky", "Ohi" + "o", "Tex" + "as",
    "Chic" + "ago", "Detr" + "oit")) + r")\b")


@pytest.mark.parametrize("path", PUBLIC + sorted((ROOT / "src" / "cmms_lab").glob("*.py")), **ID)
def test_no_real_brands_or_places(path):
    m = BRANDS.search(path.read_text(encoding="utf-8"))
    assert not m, m.group(0) if m else ""


def test_brand_check_catches_them():
    assert BRANDS.search("exported from Max" + "imo") and BRANDS.search("near Detr" + "oit")


# People appear only as T01-style ids in the inputs, never by name.
@pytest.mark.parametrize("name", ["examples/demo/labor.csv"])
def test_technicians_are_ids(name):
    import csv

    with open(ROOT / name, encoding="utf-8") as f:
        techs = {r["tech"] for r in csv.DictReader(f)}
    assert techs and all(re.fullmatch(r"[TC]\d\d", t) for t in techs)


@pytest.mark.parametrize("path", ["docs/example-report.html", "examples/demo/out/report.txt",
                                  "examples/demo/out/report.json",
                                  "examples/demo/out/findings.csv"])
def test_reports_never_name_technicians(path):
    assert not re.search(r"\b[TC]\d\d\b", (ROOT / path).read_text(encoding="utf-8"))


SRC = sorted((ROOT / "src" / "cmms_lab").glob("*.py"))


def test_source_files():
    assert [p.name for p in SRC] == [
        "__init__.py", "__main__.py", "_style.py", "analysis.py", "cli.py", "demo.py",
        "detect.py", "html_report.py", "loader.py", "metrics.py", "model.py", "policy.py",
        "reports.py", "rules.py", "story.py", "values.py"]


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_or_global_seed(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    allowed = set(sys.stdlib_module_names) | {"cmms_lab", "__future__"}
    found = 0
    for m in re.finditer(r"^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import\b|import\s+([A-Za-z_]\w*))",
                         path.read_text(encoding="utf-8"), re.M):
        found += 1
        name = m.group(1) or m.group(2)
        assert name in allowed, name
    assert found or path.name in ("__init__.py", "_style.py")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_zoneinfo_or_naive_now(path):
    text = path.read_text(encoding="utf-8")
    assert "zoneinfo" not in text and "datetime.now" not in text and "today(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_float_sums_use_fsum(path):
    text = path.read_text(encoding="utf-8")
    for m in re.finditer(r"(?<![\w.])sum\((.{0,80})", text):
        arg = m.group(1)
        assert any(k in arg for k in ("1 for", "for ", "flags", "len(", "(w[", "r[\"failures\"]",
                                      "observed_days", "d.status", "w[\"")), arg


def test_pyproject_metadata():
    p = PYPROJECT["project"]
    assert p["name"] == "cmms-lab" and p["requires-python"] == ">=3.11"
    assert p.get("dependencies", []) == []
    assert PYPROJECT["project"]["scripts"]["cmms-lab"] == "cmms_lab.cli:main"


def test_pyproject_description_is_maintenance():
    d = PYPROJECT["project"]["description"].lower()
    for word in ("maintenance", "work order", "pm compliance", "backlog", "mtbf", "mttr",
                 "likely causes to check"):
        assert word in d, word


def test_pyproject_keywords():
    kw = PYPROJECT["project"]["keywords"]
    assert {"maintenance", "cmms", "work-orders", "mtbf", "mttr"} <= set(kw)


def test_license_author():
    assert "chasebuilds" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_ci_runs_tests_and_ruff():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pytest" in ci and "ruff" in ci and "3.11" in ci


@pytest.mark.parametrize("name", ["overview-light.png", "assets-dark.png"])
def test_screenshots_exist(name):
    p = ROOT / "docs" / name
    assert p.is_file() and p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    w = int.from_bytes(p.read_bytes()[16:20], "big")
    h = int.from_bytes(p.read_bytes()[20:24], "big")
    assert (w, h) == (1280, 900)
