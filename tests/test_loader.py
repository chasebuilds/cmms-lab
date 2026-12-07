"""Reading the five CSV files: strict reference files, lenient work order and labor rows."""

from datetime import UTC, date, datetime, timedelta

import pytest
from helpers import START, World, day, stamp

from cmms_lab.loader import (
    FILES,
    InputError,
    RowError,
    load,
    load_text,
    parse_date,
    parse_number,
    parse_stamp,
)
from cmms_lab.model import WO_COLUMNS


def test_file_names():
    assert FILES == ("assets.csv", "pm_schedule.csv", "crew.csv", "work_orders.csv",
                     "labor.csv")


@pytest.mark.parametrize("s,d", [("2026-01-05", date(2026, 1, 5)),
                                 (" 2026-12-31 ", date(2026, 12, 31)),
                                 ("2024-02-29", date(2024, 2, 29))])
def test_parse_date(s, d):
    assert parse_date(s) == d


@pytest.mark.parametrize("s", ["2026-1-5", "05/01/2026", "2026-02-30", "2025-02-29", "", "x",
                               "2026-01-05T08:00"])
def test_parse_date_rejects(s):
    with pytest.raises(RowError):
        parse_date(s)


@pytest.mark.parametrize("s,utc", [
    ("2026-01-05T08:00-06:00", datetime(2026, 1, 5, 14, 0, tzinfo=UTC)),
    ("2026-07-05T08:00-05:00", datetime(2026, 7, 5, 13, 0, tzinfo=UTC)),
    ("2026-07-05T08:00:30Z", datetime(2026, 7, 5, 8, 0, 30, tzinfo=UTC)),
    ("2026-07-05T08:00+00:00", datetime(2026, 7, 5, 8, 0, tzinfo=UTC))])
def test_parse_stamp(s, utc):
    assert parse_stamp(s) == utc


@pytest.mark.parametrize("s", ["2026-01-05T08:00", "2026-01-05 08:00-06:00", "2026-01-05",
                               "2026-01-05T25:00-06:00", "2026-13-05T08:00-06:00", "",
                               "2026-01-05T08:00-6:00"])
def test_parse_stamp_requires_offset_and_valid_time(s):
    with pytest.raises(RowError):
        parse_stamp(s)


@pytest.mark.parametrize("s,v", [("0", 0.0), ("2.5", 2.5), (" 7 ", 7.0), ("1e2", 100.0)])
def test_parse_number(s, v):
    assert parse_number(s, "x") == v


@pytest.mark.parametrize("s", ["-1", "nan", "inf", "-inf", "abc", ""])
def test_parse_number_rejects(s):
    with pytest.raises(RowError):
        parse_number(s, "x")


def test_parse_number_positive_rejects_zero():
    with pytest.raises(RowError):
        parse_number("0", "x", positive=True)


def test_clean_world_loads():
    inp = World().inputs()
    assert inp.issues == [] and len(inp.assets) == 3 and inp.crafts == ["ELEC", "MECH"]
    assert inp.start == START and inp.end == START + timedelta(days=139)
    assert len(inp.weeks) == 20 and inp.days == 140


def test_rows_read_counts_work_orders_and_labor():
    w = World()
    inp = w.inputs()
    assert inp.rows_read == len(w.wos) + len(w.labor)


def test_labor_attached_and_sorted():
    w = World()
    w.book("CM-1", day(12), 1.0)
    w.book("CM-1", day(8), 0.5)
    wo = w.inputs().wos["CM-1"]
    assert [x.day for x in wo.labor] == sorted(x.day for x in wo.labor)
    assert wo.hours == 4.5


def test_bom_is_ignored():
    w = World()
    t = list(w.texts())
    t[0] = "﻿" + t[0]
    assert len(load_text(*t).assets) == 3


def test_blank_rows_skipped():
    w = World()
    w.extra_wo_lines.append(",,,,,,,,,,,,,,,,")
    assert w.inputs().issues == []


def test_header_whitespace_tolerated():
    w = World()
    t = list(w.texts())
    t[0] = t[0].replace("asset,description", " asset , description", 1)
    assert len(load_text(*t).assets) == 3


@pytest.mark.parametrize("idx,col", [(0, "criticality"), (1, "interval_days"), (2, "technicians"),
                                     (3, "failure_code"), (4, "hours")])
def test_missing_column_is_fatal(idx, col):
    t = list(World().texts())
    lines = t[idx].splitlines()
    head = lines[0].split(",")
    k = head.index(col)
    t[idx] = "\n".join(",".join(c for i, c in enumerate(r.split(",")) if i != k)
                       for r in lines) + "\n"
    with pytest.raises(InputError, match=f"missing column {col}"):
        load_text(*t)


@pytest.mark.parametrize("row,msg", [
    ("A9,x,pump,D,Area,2015", "criticality"), ("A9,x,,A,Area,2015", "class is blank"),
    ("A 9,x,pump,A,Area,2015", "bad asset id"), ("A9,x,pump,A,Area,1800", "install_year"),
    ("A9,x,pump,A,Area,20x5", "install_year"), ("A1,x,pump,A,Area,2015", "duplicate asset")])
def test_bad_asset_row_is_fatal_with_line(row, msg):
    t = list(World().texts())
    t[0] += row + "\n"
    with pytest.raises(InputError, match=msg) as e:
        load_text(*t)
    assert "line 5" in str(e.value)


def test_no_assets_is_fatal():
    t = list(World().texts())
    t[0] = t[0].splitlines()[0] + "\n"
    with pytest.raises(InputError, match="no assets"):
        load_text(*t)


@pytest.mark.parametrize("row,msg", [
    ("PM-X,A9,x,14,MECH,1.0,2026-01-07", "unknown asset"),
    ("PM-X,A1,x,14,PAINT,1.0,2026-01-07", "not in crew"),
    ("PM-X,A1,x,0,MECH,1.0,2026-01-07", "at least 1"),
    ("PM-X,A1,x,14,MECH,0,2026-01-07", "out of range"),
    ("PM-X,A1,x,14,MECH,1.0,07/01/2026", "not a date"),
    ("PM-A1,A1,x,14,MECH,1.0,2026-01-07", "duplicate task")])
def test_bad_task_row_is_fatal(row, msg):
    t = list(World().texts())
    t[1] += row + "\n"
    with pytest.raises(InputError, match=msg):
        load_text(*t)


@pytest.mark.parametrize("row,msg", [
    ("2026-01-06,MECH,2,48", "Monday"), ("2026-01-05,MECH,2,48", "duplicate week"),
    ("2026-01-05,ME CH,2,48", "bad craft"), ("2026-01-05,PAINT,two,48", "whole number"),
    ("2026-01-05,PAINT,2,-1", "out of range")])
def test_bad_crew_row_is_fatal(row, msg):
    t = list(World().texts())
    t[2] += row + "\n"
    with pytest.raises(InputError, match=msg):
        load_text(*t)


def test_crew_weeks_must_follow_each_other():
    t = list(World().texts())
    t[2] = "\n".join(x for x in t[2].splitlines() if not x.startswith("2026-01-12")) + "\n"
    with pytest.raises(InputError, match="follow each other"):
        load_text(*t)


def test_crew_needs_every_craft_every_week():
    t = list(World().texts())
    t[2] = "\n".join(x for x in t[2].splitlines()
                     if not x.startswith("2026-01-12,ELEC")) + "\n"
    with pytest.raises(InputError, match="no row for ELEC"):
        load_text(*t)


def test_empty_crew_is_fatal():
    t = list(World().texts())
    t[2] = t[2].splitlines()[0] + "\n"
    with pytest.raises(InputError, match="no weeks"):
        load_text(*t)


GOOD = dict(zip(WO_COLUMNS, ["X1", "A1", "CM", "3", "MECH", "2.0", "2026-01-06T08:00-06:00",
                             "", "", "", "", "", "open", "", "", "SEAL-LEAK", "WEAR"],
                strict=True))


def _wo_line(**kw):
    r = {**GOOD, **kw}
    return ",".join(r[c] for c in WO_COLUMNS)


@pytest.mark.parametrize("kw,msg", [
    ({"wo": "X 1"}, "bad work order id"), ({"wo": "CM-1"}, "duplicate work order"),
    ({"asset": "A9"}, "unknown asset"), ({"type": "REPAIR"}, "unknown type"),
    ({"priority": "5"}, "1 to 4"), ({"priority": "0"}, "1 to 4"),
    ({"priority": "high"}, "whole number"), ({"craft": "PAINT"}, "not in crew"),
    ({"status": "done"}, "unknown status"), ({"type": "PM", "pm_task": "PM-ZZ"}, "pm_task"),
    ({"created": "2026-01-06T08:00"}, "UTC offset"), ({"created": ""}, "UTC offset"),
    ({"est_hours": "-2"}, "out of range"), ({"est_hours": "two"}, "not a number"),
    ({"ready": "2026-13-01"}, "not a date"), ({"closed": "yesterday"}, "not a date"),
    ({"completed": "2026-01-06 10:00"}, "UTC offset")])
def test_bad_work_order_row_is_left_out_and_listed(kw, msg):
    w = World()
    w.extra_wo_lines.append(_wo_line(**kw))
    inp = w.inputs()
    assert len(inp.issues) == 1
    i = inp.issues[0]
    assert i.file == "work_orders.csv" and i.rule == "CM013" and msg in i.text
    assert i.line == len(w.wos) + 2
    assert "X1" not in inp.wos and "X 1" not in inp.wos


def test_good_extra_row_loads():
    w = World()
    w.extra_wo_lines.append(_wo_line())
    inp = w.inputs()
    assert inp.issues == [] and inp.wos["X1"].failure_code == "SEAL-LEAK"


def test_type_status_and_codes_are_normalised():
    w = World()
    w.extra_wo_lines.append(_wo_line(type="cm", status="OPEN", failure_code=" seal-leak ",
                                     cause_code="wear"))
    x = w.inputs().wos["X1"]
    assert (x.type, x.status, x.failure_code, x.cause_code) == ("CM", "open", "SEAL-LEAK", "WEAR")


def test_pm_task_ignored_on_non_pm():
    w = World()
    w.extra_wo_lines.append(_wo_line(pm_task="PM-ZZ", due="2026-01-07"))
    x = w.inputs().wos["X1"]
    assert x.pm_task == "" and x.due is None


def test_blank_est_hours_is_zero():
    w = World()
    w.extra_wo_lines.append(_wo_line(est_hours=""))
    assert w.inputs().wos["X1"].est_hours == 0.0


@pytest.mark.parametrize("line,msg", [
    ("NOPE,2026-01-10,MECH,T01,1.0", "not in the export"),
    ("CM-1,2026-01-10,PAINT,T01,1.0", "not in crew"),
    ("CM-1,2026-01-10,MECH,,1.0", "tech is blank"),
    ("CM-1,2026-01-10,MECH,T01,-3.00", "out of range"),
    ("CM-1,10/01/2026,MECH,T01,1.0", "not a date"),
    ("CM-1,2026-01-10,MECH,T01,lots", "not a number")])
def test_bad_labor_row_is_left_out_and_listed(line, msg):
    w = World()
    w.extra_labor_lines.append(line)
    inp = w.inputs()
    assert len(inp.issues) == 1 and inp.issues[0].file == "labor.csv"
    assert msg in inp.issues[0].text
    assert inp.wos["CM-1"].hours == 3.0


def test_labor_on_a_left_out_work_order_is_left_out_too():
    w = World()
    w.extra_wo_lines.append(_wo_line(wo="X2", priority="9"))
    w.extra_labor_lines.append("X2,2026-01-10,MECH,T01,1.0")
    inp = w.inputs()
    assert [i.file for i in inp.issues] == ["work_orders.csv", "labor.csv"]


def test_load_folder_round_trip(tmp_path):
    w = World()
    inp = load(w.write(tmp_path / "d"))
    assert inp.wos.keys() == w.inputs().wos.keys()


def test_load_missing_file(tmp_path):
    folder = World().write(tmp_path / "d")
    (folder / "labor.csv").unlink()
    with pytest.raises(InputError, match="missing labor.csv"):
        load(folder)


def test_load_not_a_folder(tmp_path):
    with pytest.raises(InputError, match="not a folder"):
        load(tmp_path / "none")


def test_load_reads_utf8_with_bom(tmp_path):
    folder = World().write(tmp_path / "d")
    p = folder / "assets.csv"
    p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
    assert len(load(folder).assets) == 3


def test_timestamps_keep_their_offsets():
    w = World()
    w.done("X", "A1", date(2026, 3, 9), code="ROLLER")
    x = w.inputs().wos["X"]
    assert x.started.utcoffset() == timedelta(hours=-5)
    assert x.created == datetime.fromisoformat(stamp(date(2026, 3, 9), 6))
