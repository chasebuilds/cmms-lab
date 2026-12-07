"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets.

Tabs are chosen with a ?tab= query (and ?theme=light or dark), never a #hash, so a link or a
headless screenshot can open any tab directly. Every chart sits in its own horizontal
scroller and never uses colour alone: bars print their values, lines differ in dash pattern
and marker and carry their name inside the chart, and every legend names each series and
says what one value is.
"""

from __future__ import annotations

from html import escape
from typing import Any

from cmms_lab import __version__
from cmms_lab._style import CSS
from cmms_lab.analysis import Analysis, rule_counts
from cmms_lab.model import TYPE_WORDS, WO_TYPES
from cmms_lab.policy import THRESHOLD_KEYS
from cmms_lab.reports import (
    DEDUP,
    DEFINITIONS,
    FORMULAS,
    LIMITS,
    MODELED,
    note,
    opt_num,
    ratio_text,
)
from cmms_lab.rules import DATA_RULES, REVIEW_RULES, RULES
from cmms_lab.values import num

TABS = (("overview", "Overview"), ("assets", "Assets"), ("backlog", "Backlog"),
        ("findings", "Findings"), ("method", "Method"))
STYLES = ("", "dash", "dot", "dashdot")
SHAPES = ("circle", "square", "triangle", "diamond")
STYLE_WORDS = ("solid line, circle marker", "dashed line, square marker",
               "dotted line, triangle marker", "dash-dot line, diamond marker")
RELATED = (
    ("hvac-fdd", "https://chasebuilds.github.io/hvac-fdd/example-report.html",
     "HVAC fault detection on building trend logs, built the same way"),
    ("supply-par", "https://chasebuilds.github.io/supply-par/example-report.html",
     "supply par level review, built the same way"),
)

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[data-tab="'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
document.querySelectorAll('nav a[data-tab]').forEach(function(a){
a.addEventListener('click',function(ev){ev.preventDefault();var id=a.getAttribute('data-tab');
var q=new URLSearchParams(location.search);q.set('tab',id);
history.replaceState(null,'','?'+q.toString());show(id);window.scrollTo(0,0);});});
show(p.get('tab')||'overview');window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
var f={kind:'all',rule:'all'};
function apply(){var n=0;document.querySelectorAll('#queue tbody tr').forEach(function(tr){
var ok=(f.kind==='all'||tr.getAttribute('data-kind')===f.kind)&&
(f.rule==='all'||tr.getAttribute('data-rule')===f.rule);tr.hidden=!ok;if(ok)n++;});
var c=document.getElementById('shown');if(c)c.textContent=n;}
['kind','rule'].forEach(function(k){document.querySelectorAll('#f'+k+' button').forEach(
function(b){b.addEventListener('click',function(){f[k]=b.getAttribute('data-k');
document.querySelectorAll('#f'+k+' button').forEach(function(x){
x.classList.toggle('on',x===b);});apply();});});});
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tile(k: str, v: str, note_text: str = "", hi: bool = False) -> str:
    n = f'<div class="n">{_e(note_text)}</div>' if note_text else ""
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div>{n}</div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           attrs: list[str] | None = None, table_id: str = "",
           cls: list[str] | None = None) -> str:
    """A table with th scope="col"; columns before `left` are text, the rest numbers, unless
    `cls` gives each column's class ("" text, "n" number, "w" wide text, "t" no wrap)."""
    cls = cls or ["" if i < left else "n" for i in range(len(headers))]
    head = "".join(f'<th scope="col" class="{cls[i]}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{cls[i]}">{_e(c)}</td>' for i, c in enumerate(r))
        body.append(f"<tr{attrs[k] if attrs else ''}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<div class="chart"><svg viewBox="0 0 {w} {h}" width="{w}" role="img" '
            f'aria-label="{_e(aria)}" xmlns="http://www.w3.org/2000/svg">{body}</svg></div>')


def hbar(items: list[tuple[str, float, int, str]], aria: str, left: int = 150,
         right: int = 230, w: int = 720) -> str:
    """Horizontal bars from zero; each item is (label, value, colour index, value text), and
    the value text is printed beside every bar."""
    if not items or max(v for _, v, _, _ in items) <= 0:
        return '<p class="note">Nothing to show.</p>'
    row = 24
    top = max(v for _, v, _, _ in items)
    p = []
    for i, (label, v, c, text) in enumerate(items):
        y = 4 + row * i
        bw = (w - left - right) * max(v, 0) / top
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(text)}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(text)}</text>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def _marker(shape: str, cls: str, x: float, y: float) -> str:
    if shape == "square":
        return f'<rect class="{cls}" x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8"/>'
    if shape == "triangle":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y + 4:.1f}'
                f'L{x - 5:.1f},{y + 4:.1f}Z"/>')
    if shape == "diamond":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y:.1f}'
                f'L{x:.1f},{y + 5:.1f}L{x - 5:.1f},{y:.1f}Z"/>')
    return f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="4"/>'


def lines(labels: list[str], series: list[tuple[str, list[float | None]]], aria: str,
          unit: str = "", w: int = 1080, h: int = 240) -> str:
    """Line chart with gaps where a value is missing. Each series has its own dash pattern
    and marker shape (markers on every point when there are few), and its name, never a bare
    value, is printed inside the chart at the right end. The axis never goes below zero when
    every value is zero or more."""
    vals = [v for _, vs in series for v in vs if v is not None]
    if not labels or not vals:
        return '<p class="note">Nothing to show.</p>'
    left, right, top_pad, bottom = 50, 240, 22, 26
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.1, 1.0)
    ymin, ymax = lo - pad, hi + pad
    if lo >= 0:
        ymin = max(ymin, 0.0)
    plot = h - top_pad - bottom
    step = (w - left - right) / max(len(labels) - 1, 1)

    def y(v: float) -> float:
        return top_pad + plot * (1 - (v - ymin) / (ymax - ymin))

    p = []
    span = ymax - ymin
    tick_step = next(s for s in (0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 5000)
                     if span / s <= 5)
    tick = (int(ymin // tick_step) + (0 if ymin % tick_step == 0 else 1)) * tick_step
    while tick < ymax:
        p.append(f'<line class="axis" x1="{left}" x2="{w - right}" y1="{y(tick):.1f}" '
                 f'y2="{y(tick):.1f}"/><text class="muted" x="{left - 6}" '
                 f'y="{y(tick) + 4:.1f}" text-anchor="end">{num(tick, 0 if tick_step >= 1 else 1)}'
                 f'{_e(unit)}</text>')
        tick += tick_step
    every = max(1, len(labels) // 12)
    for i, lab in enumerate(labels):
        if i % every == 0:
            p.append(f'<text class="muted" x="{left + i * step:.1f}" y="{h - 8}" '
                     f'text-anchor="middle">{_e(lab)}</text>')
    drawn: list[int] = []
    few = len(labels) <= 24
    for k, (name, vs) in enumerate(series):
        c = k % 4
        parts, pen, marks = [], "M", []
        for i, v in enumerate(vs):
            if v is None:
                pen = "M"
                continue
            parts.append(f"{pen}{left + i * step:.1f},{y(v):.1f}")
            if few:
                marks.append(_marker(SHAPES[c], f"mk{c}", left + i * step, y(v)))
            pen = "L"
        if not parts:
            continue
        drawn.append(k)
        p.append(f'<path class="ln l{c} {STYLES[c]}" d="{"".join(parts)}"><title>{_e(name)}'
                 f"</title></path>" + "".join(marks))
    gap, lo_y, hi_y = 14, 12.0, h - 4.0
    want = {k: y(next(v for v in reversed(series[k][1]) if v is not None)) + 4 for k in drawn}
    order = sorted(drawn, key=lambda k: (want[k], k))
    at: dict[int, float] = {}
    for j, k in enumerate(order):  # top down, at least `gap` apart and never above the top
        at[k] = max(want[k], lo_y + gap * j, at[order[j - 1]] + gap if j else lo_y)
    for j, k in reversed(list(enumerate(order))):  # bottom up, never below the bottom
        at[k] = min(at[k], hi_y - gap * (len(order) - 1 - j))
    for k in drawn:
        name, c, ly = series[k][0], k % 4, at[k]
        p.append(f'<line class="ln l{c} {STYLES[c]}" x1="{w - right + 6}" x2="{w - right + 24}" '
                 f'y1="{ly - 4:.1f}" y2="{ly - 4:.1f}"/>'
                 + _marker(SHAPES[c], f"mk{c}", w - right + 15, ly - 4)
                 + f'<text x="{w - right + 30}" y="{ly:.1f}">{_e(name)}</text>')
    return _svg(w, h, aria, "".join(p))


def legend(names: list[str], what: str) -> str:
    """The legend under a line chart: every series with its line style, then what one value
    is."""
    items = "".join(f"<span>{_e(n)}: {STYLE_WORDS[k % 4]}</span>" for k, n in enumerate(names))
    return f'<div class="legend">{items}<span>{_e(what)}</span></div>'


def _chart(title: str, labels: list[str], series: list[tuple[str, list[float | None]]],
           what: str, unit: str = "") -> str:
    return (f"<h3>{_e(title)}</h3>" + legend([n for n, _ in series], what)
            + lines(labels, series, title, unit))


def _story_block(s: dict[str, Any]) -> str:
    c = s["chart"]
    return (f'<h3>Story: {_e(s["subject"])}, {_e(s["title"])} <span class="tag">'
            f'{_e(s["rule"])}</span></h3><p class="callout">{_e(s["text"])}</p>'
            + _chart(c["title"], c["labels"], c["series"], c["what"], c["unit"]))


def pct_text(x: float | None) -> str:
    return "-" if x is None else f"{num(x)}%"


def to_html(an: Analysis) -> str:
    t, pol, inp = an.totals, an.policy, an.inputs
    counts = rule_counts(an)
    bt, lt = t["by_type"], t["labor_by_type"]
    crafts = inp.crafts
    end_tw = t["end_total_weeks"]
    big = max(crafts, key=lambda c: (end_tw[c] or 0, c))
    tiles = "".join([
        _tile("Work orders created in the window", f"{t['work_orders']:,}",
              f"PM {bt['PM']}, corrective {bt['CM']}, emergency {bt['EMERGENCY']}, project "
              f"{bt['PROJECT']}; {t['start']} to {t['end']}, {t['weeks']} weeks"),
        _tile("Labor hours booked", num(t["labor_hours"]),
              f"on {t['labor_rows']:,} labor rows; "
              + ", ".join(f"{c['craft']} {num(c['labor_hours'])}" for c in an.crafts)),
        _tile("PM compliance, within the grace window", f"{num(t['pm_compliance_pct'])}%",
              f"{t['pm_on_time']} of {t['pm_due']} PMs due done by the due date plus "
              f"{num(pol.pm_grace_pct, 0)}% of the interval (at least "
              f"{num(pol.pm_grace_min_days, 0)} day); {t['pm_late']} late, {t['pm_missed']} "
              "missed"),
        _tile("Schedule compliance, PM and corrective", f"{num(t['schedule_compliance_pct'])}%",
              f"{t['scheduled_done']} of {t['scheduled']} work orders done in the week they "
              "were scheduled for"),
        _tile("Emergency share of labor hours", f"{num(t['emergency_pct'])}%",
              f"{num(lt['EMERGENCY'])} emergency hours of {num(t['labor_hours'])}"),
        _tile("Planned to reactive labor", ratio_text(t["planned_to_reactive"]),
              f"planned {num(t['planned_pct'])}% (scheduled, not emergency), reactive "
              f"{num(t['reactive_pct'])}%"),
        _tile("Largest total backlog at the end", f"{big} {opt_num(end_tw[big], 1, '-')} "
              "crew-weeks",
              "all crafts: " + ", ".join(f"{c} {opt_num(end_tw[c], 1, '-')}" for c in crafts)
              + f"; ready backlog {big} {opt_num(t['end_ready_weeks'][big], 1, '-')}"),
        _tile("Failures recorded", str(t["failures"]),
              f"corrective and emergency work orders; MTBF shown for {t['assets_with_mtbf']} of "
              f"{t['assets']} assets (at least {pol.mtbf_min_failures} failures)"),
        _tile("Findings to review", str(t["review_findings"]),
              f"rule and subject pairs on {t['assets_with_findings']} assets plus craft, plant "
              f"and priority findings; {t['data_findings']} data-quality findings apart",
              hi=True),
        _tile("Labor hours in findings, counted once", num(t["hours"]),
              f"{num(t['hours_sum'])} summed by finding, {num(t['hours_overlap'])} overlap "
              f"removed ({t['wos_shared']} work orders in more than one finding)", hi=True),
    ])
    stories = "".join(f'<p class="callout"><b>{_e(s["subject"])}, {_e(s["rule"])}.</b> '
                      f'{_e(s["text"])}</p>' for s in an.stories) or \
        '<p class="note">No story found by the story finder.</p>'
    matrix = _table(["Rule", "Title", "Severity", "Findings", "Labor h, summed by finding"],
                    [[r, RULES[r].title, RULES[r].severity, counts[r],
                      num(sum(f.hours for f in an.findings if f.rule == r))]
                     for r in REVIEW_RULES + DATA_RULES], 3)
    hours = t["labor_hours"] or 1.0
    type_bars = hbar([(f"{TYPE_WORDS[k]} labor", lt[k], i,
                       f"{num(lt[k])} h, {num(100 * lt[k] / hours)}%")
                      for i, k in enumerate(WO_TYPES)],
                     "Labor hours by work order type", 150, 230)
    # assets tab
    mc = t["monthly_counts"]
    months = list(mc)
    type_chart = _chart("Work orders created by type, by month", months,
                        [(TYPE_WORDS[k].capitalize() if k != "PM" else "PM",
                          [float(mc[m][k]) for m in months]) for k in WO_TYPES],
                        "Each value is the number of work orders of that type created in the "
                        "month.")
    asset_stories = "".join(_story_block(s) for s in an.stories if s["kind"] != "backlog")
    asset_rows = [[a["asset"], a["description"], a["class"], a["criticality"], a["area"],
                   a["wos"], a["by_type"]["PM"], a["by_type"]["CM"], a["by_type"]["EMERGENCY"],
                   pct_text(a["pm_compliance_pct"]), a["failures"], opt_num(a["mtbf_days"]),
                   opt_num(a["mttr_hours"], 1, "too few repairs"), num(a["labor_hours"]),
                   a["findings"]] for a in an.assets]
    class_rows = [[c["class"], c["assets"], c["failures"], num(c["observed_days"], 0),
                   opt_num(c["mtbf_days"]), c["repairs"],
                   opt_num(c["mttr_hours"], 1, "too few repairs")] for c in an.classes]
    # backlog tab
    weeks = [r["week"].strftime("%m-%d") for r in an.ctx.backlog[crafts[0]]]
    lim = (f"Limit, {num(pol.backlog_max_weeks)} crew-weeks",
           [float(pol.backlog_max_weeks)] * len(weeks))
    total_chart = _chart("Total backlog by craft, crew-weeks, at the end of each week", weeks,
                         [(c, [r["total_weeks"] for r in an.ctx.backlog[c]]) for c in crafts]
                         + [lim],
                         "Each value is the remaining estimated hours of the craft's open work "
                         "orders at the end of the week, divided by its mean available hours a "
                         f"week over the last {pol.capacity_avg_weeks} weeks. Labels are the "
                         "Monday of each week (month-day).")
    ready_chart = _chart("Ready backlog by craft, crew-weeks, at the end of each week", weeks,
                         [(c, [r["ready_weeks"] for r in an.ctx.backlog[c]]) for c in crafts],
                         "Each value is the same as above for work orders with a ready date "
                         "by the end of the week (planned, parts in hand).")
    sched = an.ctx.schedule
    sched_chart = _chart("Schedule compliance by week, percent", weeks,
                         [("Done in the scheduled week", [w["pct"] if w["judged"] else None
                                                         for w in sched]),
                          (f"Target, {num(pol.schedule_compliance_min_pct, 0)}%",
                           [float(pol.schedule_compliance_min_pct)] * len(sched))],
                         "Each value is the share of PM and corrective work orders scheduled "
                         "in the week that were done by its end; weeks with fewer than "
                         f"{pol.schedule_min_wos} scheduled are left blank.", "%")
    backlog_story = "".join(_story_block(s) for s in an.stories if s["kind"] == "backlog")
    craft_rows = [[c["craft"], num(c["labor_hours"]), num(c["median_capacity"]),
                   num(c["first_half_capacity"]), num(c["second_half_capacity"]),
                   opt_num(c["end_total_weeks"], 1, "-"), opt_num(c["end_ready_weeks"], 1, "-"),
                   opt_num(c["end_pm_weeks"], 1, "-"), num(c["end_total_hours"]),
                   c["end_open"], opt_num(c["max_total_weeks"], 1, "-")] for c in an.crafts]
    # findings tab
    q_rows, q_attrs = [], []
    for k, f in enumerate(an.findings, 1):
        q_rows.append([k, f.rule, f.severity, f.subject, f.title, f.events, f.first or "",
                       f.last or "", num(f.hours), len(f.wos), f.text, "; ".join(f.causes)])
        q_attrs.append(f' data-kind="{_e(f.kind)}" data-rule="{_e(f.rule)}"')
    kinds = sorted({f.kind for f in an.findings})
    active = [r for r in REVIEW_RULES + DATA_RULES if counts[r]]
    fk = '<span>Subject</span><button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{_e(k)}">{_e(k)}</button>' for k in kinds)
    fr = '<span>Rule</span><button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in active)
    # method tab
    th_rows = [[k, num(float(getattr(pol, k)), 2)] for k in THRESHOLD_KEYS] + [
        ["story.min_events", num(float(pol.story_min_events), 2)],
        ["story.dip_pct", num(float(pol.story_dip_pct), 2)]]
    rule_rows = [[r, RULES[r].severity, RULES[r].title, RULES[r].about, RULES[r].hours,
                  counts[r]] for r in REVIEW_RULES + DATA_RULES]
    dedup_rows = [["Sum of findings", num(t["hours_sum"]), str(len(an.findings))],
                  ["Overlap removed", num(t["hours_overlap"]),
                   f"{t['wos_shared']} work orders in more than one finding"],
                  ["Headline, counted once", num(t["hours"]),
                   f"{t['wos_in_findings']} work orders in any finding"]]
    left_out = [[i.file, i.line, i.rule, i.text] for i in an.issues]
    related = "".join(f'<li><a href="{_e(u)}">{_e(n)}</a>: {_e(d)}</li>' for n, u, d in RELATED)
    nav = "".join(f'<a href="?tab={k}" data-tab="{k}">{v}</a>' for k, v in TABS)
    head = ('<header><div><h1>cmms-lab report</h1><div class="sub">'
            f'{_e(pol.organisation)}, {_e(t["start"])} to {_e(t["end"])}, {_e(pol.name)}, '
            f'cmms-lab {__version__}</div></div><nav aria-label="Report tabs">{nav}'
            '<button id="theme" type="button">Theme</button></nav></header>')
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2><p class="note">A review queue for a
plant or facilities maintenance manager. Each finding is a pattern in the work order export with
likely causes to check, not a verdict on the crew. Counts of work orders, PMs, weeks and hours
are different things and are never added together; labor hours in findings are counted once
across findings.</p><div class="tiles">{tiles}</div></div>
<div class="panel"><h2>Stories found</h2>{stories}</div>
<div class="panel"><h2>Findings by rule</h2><p class="note">Number of findings (one per rule and
subject) and the labor on their work orders, summed by finding before overlap is removed.</p>
{matrix}</div>
<div class="panel"><h2>Labor hours by work order type</h2><p class="note">Each bar is the labor
hours booked on work orders of that type in the window; the hours and share are printed beside
it.</p>{type_bars}</div></section>
<section id="assets" hidden><div class="panel"><h2>Work orders over time</h2>{type_chart}
</div><div class="panel"><h2>Asset stories</h2>{asset_stories or '<p class="note">None.</p>'}
</div><div class="panel"><h2>Every asset</h2><p class="note">MTBF is observed days over
failures and is shown only from {pol.mtbf_min_failures} failures ("too few failures" below
that); MTTR is the mean elapsed hours from start to completion, shown only from
{pol.mttr_min_repairs} timed repairs. One year of data with a few failures says little about an
asset's reliability.</p>
{_table(["Asset", "Description", "Class", "Crit.", "Area", "WOs", "PM", "CM", "Emerg.",
         "PM compliance", "Failures", "MTBF days", "MTTR hours", "Labor h", "Findings"],
        asset_rows, cls=["t", "", "", "", "", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n"])}
</div><div class="panel"><h2>Asset classes, pooled</h2><p class="note">Pooled over the class:
observed asset-days over all failures, and the mean of every timed repair.</p>
{_table(["Class", "Assets", "Failures", "Asset-days", "MTBF days", "Timed repairs",
         "MTTR hours"], class_rows, 1)}</div></section>
<section id="backlog" hidden><div class="panel"><h2>Backlog in crew-weeks</h2>{total_chart}
{ready_chart}</div><div class="panel"><h2>Backlog story</h2>
{backlog_story or '<p class="note">None.</p>'}</div>
<div class="panel"><h2>Crafts</h2><p class="note">Available hours come from crew.csv; the
first and second halves split the window at its middle week.</p>
{_table(["Craft", "Labor h", "Median avail. h/wk", "First half avail. h/wk",
         "Second half avail. h/wk", "End total crew-wk", "End ready crew-wk", "End PM crew-wk",
         "End backlog h", "End open WOs", "Max total crew-wk"], craft_rows, 1)}</div>
<div class="panel"><h2>Schedule compliance</h2>{sched_chart}</div></section>
<section id="findings" hidden><div class="panel"><h2>Review queue</h2><p class="note">Review
findings first (plant-wide, craft, priority, then assets by criticality), then data quality.
Labor hours are per finding before overlap is removed. Showing <span
id="shown">{len(q_rows)}</span> of {len(q_rows)}.</p><div class="filters" id="fkind">{fk}</div>
<div class="filters" id="frule">{fr}</div>
{_table(["#", "Rule", "Severity", "Subject", "Title", "Events", "First", "Last", "Labor h",
         "WOs", "What was seen", "Likely causes to check"], q_rows, 4, q_attrs, "queue",
        ["n", "", "", "t", "w", "n", "t", "t", "n", "n", "w", "w"])}</div></section>
<section id="method" hidden><div class="panel"><h2>Definitions</h2>
{_table(["Term", "Meaning"], [list(x) for x in DEFINITIONS], 2)}</div>
<div class="panel"><h2>Formulas</h2><p class="note">{_e(MODELED)}</p>
{_table(["Metric", "Formula"], [list(x) for x in FORMULAS], 2)}</div>
<div class="panel"><h2>Rules</h2>
{_table(["Rule", "Severity", "Title", "About", "Labor hours counted", "Findings"], rule_rows, 5)}
</div><div class="panel"><h2>Thresholds and grace windows</h2><p class="note">Local policy
examples from policy.toml, not standards. A PM's grace window is
{num(pol.pm_grace_pct, 0)}% of its interval and at least {num(pol.pm_grace_min_days, 0)} day:
a 14-day PM has {num(pol.grace_days(14))} days, a 30-day PM {num(pol.grace_days(30))} and a
90-day PM {num(pol.grace_days(90))}.</p>{_table(["Threshold", "Value"], th_rows, 1)}</div>
<div class="panel"><h2>Labor hours and double counting</h2><p class="note">{_e(DEDUP)}</p>
{_table(["Total", "Labor hours", "Work orders"], dedup_rows, 1, cls=["", "n", ""])}</div>
<div class="panel"><h2>Limits</h2><ul>{"".join(f"<li>{_e(a)}</li>" for a in LIMITS)}</ul></div>
<div class="panel"><h2>Rows left out</h2><p class="note">A row that cannot be read is left out
of every rule and listed here (CM013).</p>{_table(["File", "Line", "Rule", "Text"], left_out, 4,
cls=["t", "n", "", "w"])}</div>
<div class="panel"><h2>Related</h2><ul>{related}</ul></div></section>"""
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>cmms-lab report</title><style>{CSS}</style></head><body>"
            f'<div class="wrap">{head}<main>{sections}</main><footer>{_e(note(pol))}</footer>'
            f"</div><script>{JS}</script></body></html>\n")
