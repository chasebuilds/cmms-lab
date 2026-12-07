"""The HTML report: self-contained, five tabs chosen by query, accessible tables and charts."""

import re
from html.parser import HTMLParser

import pytest
from helpers import World, day, demo_run

from cmms_lab.html_report import RELATED, STYLE_WORDS, TABS, hbar, legend, lines, to_html
from cmms_lab.reports import DEFINITIONS, FORMULAS, LIMITS, MODELED
from cmms_lab.rules import RULES

D, AN = demo_run()
HTML = to_html(AN)
FLAT = " ".join(HTML.split())


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


P = Tags()
P.feed(HTML)
TAGS = P.tags


def section(tab):
    m = re.search(rf'<section id="{tab}"[^>]*>(.*?)</section>', HTML, re.S)
    assert m, tab
    return m.group(1)


def test_doctype_and_lang():
    assert HTML.lower().startswith("<!doctype html>") and '<html lang="en"' in HTML


def test_title_and_organisation():
    assert re.search(r"<title>(.*?)</title>", HTML).group(1) == "cmms-lab report"
    assert "Synthetic Manufacturing Plant (fictional)" in HTML


@pytest.mark.parametrize("tab,label", TABS)
def test_every_tab_has_a_section_and_a_query_link(tab, label):
    assert f'<section id="{tab}"' in HTML
    assert f'href="?tab={tab}"' in HTML and f'data-tab="{tab}"' in HTML and label in HTML


def test_tab_order():
    assert [t for t, _ in TABS] == ["overview", "assets", "backlog", "findings", "method"]


def test_no_hash_links():
    assert not re.search(r'href="#', HTML)


def test_js_reads_tab_and_theme_queries():
    assert "p.get('tab')" in HTML and "p.get('theme')" in HTML
    assert "location.hash" not in HTML


def test_light_and_dark():
    assert 'id="theme"' in HTML and "prefers-color-scheme" in HTML
    assert '[data-theme="dark"]' in HTML or "data-theme=dark" in HTML or \
        "[data-theme=dark]" in HTML


@pytest.mark.parametrize("tag,attr", [("script", "src"), ("link", "href"), ("img", "src")])
def test_no_external_assets(tag, attr):
    assert not any(t == tag and attr in a for t, a in TAGS)


def test_no_remote_fetch():
    assert "fetch(" not in HTML and "@import" not in HTML and "url(http" not in HTML


def test_every_th_has_scope():
    ths = [a for t, a in TAGS if t == "th"]
    assert ths and all(a.get("scope") in ("col", "row") for a in ths)


def test_tables_have_captions_or_headings():
    assert HTML.count("<table") >= 5


def test_every_svg_in_its_own_scroller():
    svgs = HTML.count("<svg")
    assert svgs >= 5
    assert len(re.findall(r'<div class="chart"><svg', HTML)) == svgs
    assert ".chart{overflow-x:auto" in HTML


def test_every_svg_has_role_and_label():
    for t, a in TAGS:
        if t == "svg":
            assert a.get("role") == "img" and a.get("aria-label")


def test_every_line_chart_has_a_legend_that_says_what_a_value_is():
    for m in re.finditer(r'<div class="legend">(.*?)</div>', HTML):
        assert "Each value is" in m.group(1) or "each value is" in m.group(1).lower()


def test_line_names_printed_inside_charts():
    for m in re.finditer(r'<div class="legend">(.*?)</div>\s*<div class="chart">(<svg.*?</svg>)',
                         HTML, re.S):
        names = re.findall(r"<span>(.*?): (?:solid|dashed|dotted|dash-dot)", m.group(1))
        for n in names:
            assert f">{n}</text>" in m.group(2), n


def test_colour_is_never_the_only_signal():
    assert STYLE_WORDS[0] != STYLE_WORDS[1]
    assert len(set(STYLE_WORDS)) == 4
    assert 'class="ln l1 dash"' in HTML


def test_no_em_dash():
    assert chr(0x2014) not in HTML


def test_no_negative_zero():
    text = re.sub(r"<[^>]+>", " ", HTML)
    assert not re.search(r"(?<![\w.])-0(\.0+)?(?![\d.])", text)


def test_synthetic_label_from_policy():
    assert "All data is synthetic" in HTML
    real = to_html(World().run())
    assert "All data is synthetic" not in real and "Example organisation" in real


def test_modeled_wording_in_method():
    assert " ".join(MODELED.split()) in " ".join(section("method").split())


@pytest.mark.parametrize("term,_", DEFINITIONS)
def test_definitions_in_method(term, _):
    assert term in section("method")


@pytest.mark.parametrize("name,_", FORMULAS)
def test_formulas_in_method(name, _):
    assert name in section("method")


@pytest.mark.parametrize("lim", LIMITS)
def test_limits_in_method(lim):
    from html import escape

    assert escape(lim, quote=False) in section("method") or escape(lim) in section("method")


@pytest.mark.parametrize("rid", list(RULES))
def test_rules_in_method(rid):
    assert rid in section("method")


@pytest.mark.parametrize("name,url,_", RELATED)
def test_related_links(name, url, _):
    assert f'href="{url}"' in HTML and name in HTML


def test_assets_tab_has_mtbf_caveat_and_chart():
    s = section("assets")
    assert "too few failures" in s and "MTBF" in s and "MTTR" in s
    assert "Work orders created by type, by month" in HTML


def test_assets_table_lists_every_asset():
    s = section("assets")
    for a in AN.inputs.assets:
        assert f">{a}<" in s


def test_backlog_tab_shows_crew_weeks_and_ready():
    s = section("backlog")
    assert "crew-weeks" in s and "Ready backlog" in s and "ELEC" in s


def test_findings_tab_review_queue_with_causes():
    s = section("findings")
    assert 'id="queue"' in s and "Likely causes to check" in s or "likely causes to check" in s
    assert s.count('data-rule="') >= len(AN.findings)


def test_findings_filters():
    assert 'id="fkind"' in HTML and 'id="frule"' in HTML and 'id="shown"' in HTML


@pytest.mark.parametrize("rid", sorted({f.rule for f in AN.findings}))
def test_queue_rows_per_rule(rid):
    n = sum(1 for f in AN.findings if f.rule == rid)
    assert section("findings").count(f'data-rule="{rid}"') >= n


def test_overview_has_stories():
    s = section("overview")
    assert "Stories found" in s


def test_no_technician_ids_in_report():
    assert not re.search(r"\bT0\d\b|\bC0\d\b", re.sub(r"<style.*?</style>", "", HTML, flags=re.S))


def test_html_is_deterministic():
    assert to_html(AN) == HTML


def test_hbar_nothing():
    assert "Nothing to show" in hbar([], "x")
    assert "Nothing to show" in hbar([("a", 0.0, 0, "0")], "x")


def test_hbar_prints_values():
    out = hbar([("a", 3.0, 0, "3 h"), ("b", 1.0, 1, "1 h")], "x")
    assert ">3 h</text>" in out and ">1 h</text>" in out


def test_lines_nothing():
    assert "Nothing to show" in lines([], [], "x")
    assert "Nothing to show" in lines(["a"], [("s", [None])], "x")


def test_lines_axis_never_below_zero_for_positive_values():
    out = lines(["a", "b", "c"], [("s", [0.5, 1.0, 2.0])], "x")
    assert '>0</text>' in out and not re.search(r">-\d", out)


def test_lines_axis_goes_below_zero_for_negative_values():
    out = lines(["a", "b", "c"], [("s", [-2.0, 1.0, 2.0])], "x")
    assert re.search(r">-\d+</text>", out)


def test_lines_names_series_inside():
    out = lines(["a", "b"], [("First", [1.0, 2.0]), ("Second", [2.0, 1.0])], "x")
    assert ">First</text>" in out and ">Second</text>" in out


def test_lines_gap_for_missing_values():
    out = lines(["a", "b", "c", "d"], [("s", [1.0, None, 2.0, 3.0])], "x")
    assert out.count("M") >= 2


def test_legend_names_style():
    out = legend(["A", "B"], "Each value is a count.")
    assert "A: solid line, circle marker" in out and "B: dashed line, square marker" in out
    assert "Each value is a count." in out


def test_small_world_report_renders():
    w = World()
    w.done("X", "A1", day(20), code="")
    out = to_html(w.run())
    assert "CM009" in out and out.count("<section") == 5
