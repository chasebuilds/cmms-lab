# cmms-lab

[![ci](https://github.com/chasebuilds/cmms-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/cmms-lab/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Maintenance work order review from a CMMS export, for plant and facilities maintenance
managers. It reads five CSV files most maintenance systems can produce (assets, the PM
schedule, weekly crew hours by craft, work orders and labor) and computes PM compliance with a
stated grace window, backlog in crew-weeks by craft (ready and total), MTBF and MTTR per asset
and asset class (or "too few failures"), repeat failures, emergency share of labor, planned
against reactive work, schedule compliance and work open past its priority target. Seven
review rules `CM001` to `CM007` flag the patterns worth a look; six data-quality rules `CM008`
to `CM013` list work orders whose dates, codes or labor do not add up, and rows that cannot be
read. Each finding reports events, first and last dates, the work orders behind it, their labor
hours (counted once across findings) and likely causes to check. Output is text, JSON, CSV and
a single-file HTML report with inline SVG charts, tabs, and light and dark themes.

**Who it's for:** a maintenance manager or planner at a plant or facility, with a year of work
orders in a CMMS and no time to read them one by one, who wants a review queue: which asset,
craft or week to look at first, what the export shows, and what to check with the crew and the
planner.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo and describes Synthetic Manufacturing Plant (fictional): 32 assets (pumps, conveyors,
presses, mixers, compressors, chillers, fans, a boiler, a dust collector and electrical
equipment) maintained by three crafts. Technicians appear only as ids such as `T01` in the labor file and never in a
report. There are no real places, companies, CMMS products, equipment brands or people anywhere
in the files. Do not put a real plant's export into the demo folders, an issue or a pull
request.

**This is a review queue, not a verdict.** A finding is a pattern in the work order export with
likely causes to check, not a judgment about the crew or anyone in it: a missed PM can be a
staffing gap, a part on order or a task nobody could reach. Metric definitions are modeled on
common maintenance KPIs (e.g. SMRP-style definitions); this is not an implementation of any
standard and nothing here claims compliance with one. Every threshold in `policy.toml` is a
local example, not a standard. The report only calls data synthetic when the policy says
`synthetic = true`, so real data is never labelled synthetic.

![Overview of the cmms-lab report, light theme](docs/overview-light.png)

![Assets tab with work orders by type by month and the pump story, dark theme](docs/assets-dark.png)

[Live example report](https://chasebuilds.github.io/cmms-lab/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo (`examples/demo`, 56 weeks from 2025-09-01
to 2026-09-27, 32 assets, 74 PM tasks and 3 crafts, with both daylight saving changes,
2025-11-02 and 2026-03-08, inside the window).

- How clean is the export? 2,876 work order and labor rows read, 7 left out (`CM013`): two work orders with an unreadable created time, the labor booked to them, labor booked to a work order that is not in the export and one negative hours value. Data-quality findings list 20 work orders closed long after the last labor, 12 corrective jobs with no failure code, 5 completed corrective jobs with no labor, 4 closed with no completion date and 3 completed before they were created.
- Are PMs done on time? PM compliance is 87.2% (741 of 850 PMs due, 51 late and 58 missed), with on time meaning done by the due date plus a grace window of 10% of the interval, at least 1 day.
- How much work is planned? Schedule compliance is 88.7% (977 of 1102 scheduled PM and corrective work orders done in their scheduled week). Emergency work is 4.1% of 5,858.8 labor hours; planned work 91.4%, reactive 8.6%, planned to reactive 10.6 to 1.
- What should be reviewed first? 17 findings to review on 11 assets, plus craft, plant and priority findings, and 7 data-quality findings. Their labor is 623.8 hours counted once; adding the findings one by one gives 709.2, and 85.5 of that is 15 work orders that sit in more than one finding (an emergency after a missed PM that is also a repeat failure, say), so the headline leaves the overlap out and shows it on its own.
- What changed, and when? The story finder takes the strongest emergency-after-missed-PM, repeat-failure and backlog findings and explains each from the rest of the export. It finds three, from the files alone:
  - P-104, a criticality A pump: PMs stopped being done on time from the one due 2026-01-20; 3 of the 5 PMs due from then to 2026-03-03 were missed or late, against 16 of 17 on time before. MECH capacity was below 85% of its median in 6 of the 8 weeks up to that first miss, at its lowest 50%. Emergencies followed: the first on 2026-03-05, 44 days after the first missed PM, and 5 in the 90 days after the PM due 2026-03-03 against 0.5 expected at the asset's own rate.
  - CV-203, a criticality A conveyor: 13 failures coded BELT-TRACK from 2025-11-14 to 2026-05-07, median 15 days apart, 13 of the 19 failures on the asset in that span. A project work order on the asset was completed on 2026-05-15 and no failure with that code came back in the 143 days after the last one.
  - ELEC backlog: a mean of 0.7 crew-weeks in the first half of the window and 3.7 in the second. It passed 4.0 crew-weeks in the week of 2026-05-11 and was above it at the end of 10 of the 20 weeks from then on, peaking at 6.7. Available ELEC hours fell from 64 a week to 52 while new ELEC work doubled, from 18 estimated hours a week to 36.
- How reliable are the assets? MTBF and MTTR are shown for 31 of 32 assets; the other has fewer than 3 failures and reads "too few failures". One year of data is a short base for either, and the report says so beside them.

Planted in the demo (in `src/cmms_lab/demo.py`, as behaviour, not answers): two of six MECH technicians out from 2026-01-12 to 2026-02-22 (and a third for two of those
weeks), so planners skip most P-104 PMs until 2026-03-22 and its wear builds; a belt tracking fault on CV-203 that repairs do not fix until a project work order from 2026-04-20; an ELEC technician leaving on 2026-04-13 while ELEC project work grows. Noise that must not fire is planted too: holiday weeks and a shutdown with two contractors (`C01`, `C02`), random wear failures on every asset, late PMs, blank failure codes, missing completion dates, completed jobs with no labor, late closures, two unreadable rows, a stray and a negative labor row, and one repair across each daylight saving change.

- Stdlib only at runtime (Python 3.11+). No dependencies.
- 1441 tests (the suite collects 1441 when this was written), ruff clean.
- Everything is deterministic: the generator is seeded with `random.Random(int)`, times are read with their UTC offsets, float sums use `math.fsum`, and every rule is plain code.
- Related: [hvac-fdd](https://chasebuilds.github.io/hvac-fdd/example-report.html), HVAC fault detection on building trend logs, and [supply-par](https://chasebuilds.github.io/supply-par/example-report.html), a supply par level review, both built the same way.

## Quickstart

```text
pip install -e ".[dev]"
cmms-lab demo examples/demo
cmms-lab check examples/demo
cmms-lab check examples/demo --rule CM003 --asset CV-203
cmms-lab analyze examples/demo
cmms-lab analyze examples/demo --format html -o report.html
cmms-lab analyze examples/demo --format json
cmms-lab analyze examples/demo --out-dir out
cmms-lab policy -o my-policy.toml
cmms-lab analyze my-plant --policy my-policy.toml
cmms-lab rules
```

`python -m cmms_lab` works the same without installing the script, and `report` is another
name for `analyze`. `check` writes every finding as CSV and exits 1 when any data-quality
finding exists; review findings alone exit 0. `--out-dir` writes `report.txt`, `report.json`,
`report.html` and `findings.csv` at once. The HTML report opens a tab from the query string,
such as `report.html?tab=assets&theme=dark`.

## Input

A folder with five CSV files. `assets.csv`, `pm_schedule.csv` and `crew.csv` are reference
files and must be right: any error stops the run with its line number. A row of
`work_orders.csv` or `labor.csv` that cannot be read is left out and listed under `CM013`;
labor booked to a work order that was left out is left out too.

`assets.csv`: `asset, description, class, criticality, area, install_year`. Criticality is A, B
or C; assets of one class are pooled for class MTBF and MTTR.

`pm_schedule.csv`: `task, asset, description, interval_days, craft, est_hours, first_due`. Due
dates are `first_due` plus whole intervals.

`crew.csv`: `week, craft, technicians, available_hours`, one row for every craft in every week;
weeks start on Monday and follow each other. Available hours are for work orders, after
holidays, leave and meetings.

`work_orders.csv`: `wo, asset, type, priority, craft, est_hours, created, ready, scheduled,
started, completed, closed, status, pm_task, due, failure_code, cause_code`. Type is PM, CM
(corrective), EMERGENCY or PROJECT; priority is 1 to 4; status is open, closed or cancelled. A
PM work order names its `pm_task` and `due` date. `created`, `started` and `completed` are ISO
8601 with the UTC offset (`2026-03-08T01:20-06:00`), so repair time across a daylight saving
change is real elapsed time; `ready`, `scheduled`, `closed` and `due` are dates.

`labor.csv`: `wo, date, craft, tech, hours`, one row per technician per day on a work order.

## Definitions

| Term | Meaning |
| --- | --- |
| failure | a corrective or emergency work order created in the window and not cancelled |
| done | a work order's completion date; a closed work order without one counts on its closed date (and `CM012` lists it); a cancelled one was not done |
| PM due | a due date from `pm_schedule.csv` inside the window whose grace window ends inside it, matched to its PM work order by task and due date; no work order means missed |
| grace window | max(`pm_grace_min_days` (1), interval * `pm_grace_pct` (10%)) days after the due date: 1.4 days for a 14-day PM, 9.1 for a 91-day one |
| PM compliance | PMs done by the due date plus the grace window / PMs due |
| crew-week | one week of a craft's available hours, averaged over the last `capacity_avg_weeks` (4) weeks |
| backlog | remaining estimated hours (estimate less labor so far, never below zero) of a craft's open work orders at the end of a week, in crew-weeks; ready backlog counts those with a ready date |
| planned | labor on work orders with a scheduled date that are not emergencies; reactive is all other labor |
| schedule compliance | PM and corrective work orders scheduled in a week and done by the week's end / those scheduled; a cancelled scheduled job counts as not done; emergencies and projects are not judged |
| MTBF | observed days / failures, shown from `mtbf_min_failures` (3) failures; "too few failures" otherwise |
| MTTR | mean hours from start to completion over timed repairs, from the UTC offsets, shown from `mttr_min_repairs` (3) repairs; waiting included, not wrench time |
| repeat chain | failures on one asset with one failure code, each within `repeat_days` (30) of the one before |
| labor counted once | a finding's labor is that of its work orders; the headline sums each work order once over all findings and shows the overlap removed |
| story | the strongest `CM002`, `CM003` or `CM004` finding with at least `min_events` (3) events, explained from the rest of the export |

## Rules

| Rule | Severity | What it flags |
| --- | --- | --- |
| CM001 | review | PM compliance below target: an asset with `pm_min_due` (4) PMs due and compliance below `pm_compliance_min_pct` (80%) |
| CM002 | review | Emergency work rising after missed PMs: `emergency_after_min` (3) emergencies in the `emergency_window_days` (90) days after a missed or late PM, and `emergency_rise_ratio` (2) times the asset's own rate before |
| CM003 | review | Repeat failure with the same failure code: `repeat_min_failures` (3) failures in a repeat chain |
| CM004 | review | Craft backlog above limit: total backlog above `backlog_max_weeks` (4) crew-weeks for `backlog_min_run` (4) weeks in a row |
| CM005 | review | Emergency share of labor above limit: above `emergency_share_max_pct` (20%) in a month with `emergency_share_min_hours` (100) labor hours |
| CM006 | review | Schedule compliance below target: below `schedule_compliance_min_pct` (75%) in `schedule_min_weeks` (3) weeks with `schedule_min_wos` (10) scheduled work orders |
| CM007 | review | Work orders open past their priority target: open at the end of the data and older than `target_days_p1` to `target_days_p4` (2, 14, 45 and 120 days) |
| CM008 | data | Completed before created |
| CM009 | data | Missing failure code on corrective work: it drops out of repeat-failure checks |
| CM010 | data | Zero labor hours on completed corrective work |
| CM011 | data | Closed long after the last labor: more than `close_lag_days` (14) days |
| CM012 | data | Closed without a completion date |
| CM013 | data | Row left out: unreadable value or unknown reference |

## Limits

The export keeps only the last scheduled date of a work order, so a rescheduled job is judged
against the week it was last scheduled for and schedule compliance can read better than the
crew experienced it. Backlog rests on the estimates in the export. MTBF from a handful of
failures says little, and one year of data cannot show a slow trend. A failure code left blank
drops the failure out of repeat-failure checks, and a code chosen loosely can make different
problems look like one. Emergency rises after missed PMs show timing, not cause. Rows that
cannot be read are left out and listed; nothing is filled in.

## Scope

This is an analytics sketch built from general knowledge of how maintenance work is planned,
scheduled and recorded in a CMMS. It is not a CMMS, not a reliability study, not engineering
advice and not a judgment about any person. It reads a folder of exports and points at
patterns; people with the context decide what they mean.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The tests also run without installing: `pyproject.toml` puts `src` on the path, and the tests
that start `python -m cmms_lab` set `PYTHONPATH` for the child. The demo is regenerated byte for
byte by `cmms-lab demo examples/demo`; a test compares it with the committed files, and
`docs/example-report.html` is the same file as `examples/demo/out/report.html`.
