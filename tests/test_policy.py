"""The policy file: defaults, parsing, validation and the synthetic label."""

import tomllib

import pytest

from cmms_lab.policy import (
    INT_KEYS,
    PERCENT_KEYS,
    POLICY_TOML,
    STORY_KEYS,
    THRESHOLD_KEYS,
    ZERO_OK,
    Policy,
    PolicyError,
    default_policy,
    demo_policy_toml,
    load_policy,
    parse_policy,
)

DEF = default_policy()
RAW = tomllib.loads(POLICY_TOML)


def test_default_policy_is_the_dataclass_default():
    assert DEF == Policy()


def test_default_is_not_synthetic():
    assert DEF.synthetic is False and DEF.organisation == "Example organisation"


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_every_threshold_is_in_the_toml(key):
    assert key in RAW["thresholds"]


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_toml_value_matches_dataclass(key):
    assert float(getattr(DEF, key)) == float(RAW["thresholds"][key])


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_every_threshold_has_a_comment(key):
    line = next(x for x in POLICY_TOML.splitlines() if x.startswith(key + " "))
    assert "#" in line and len(line.split("#", 1)[1].strip()) > 10


@pytest.mark.parametrize("key,val", [("min_events", 3), ("dip_pct", 85)])
def test_story_settings(key, val):
    assert RAW["story"][key] == val and getattr(DEF, STORY_KEYS[key]) == val


def test_toml_says_values_are_local_examples():
    assert "not a standard" in POLICY_TOML


@pytest.mark.parametrize("interval,grace", [(7, 1.0), (10, 1.0), (14, 1.4), (28, 2.8),
                                            (30, 3.0), (91, 9.1), (182, 18.2), (365, 36.5),
                                            (1, 1.0), (5, 1.0)])
def test_grace_days(interval, grace):
    assert DEF.grace_days(interval) == pytest.approx(grace)


def test_grace_minimum_can_be_zero():
    p = parse_policy("[thresholds]\npm_grace_pct = 0\npm_grace_min_days = 0\n")
    assert p.grace_days(28) == 0.0


@pytest.mark.parametrize("pri,days", [(1, 2), (2, 14), (3, 45), (4, 120)])
def test_target_days(pri, days):
    assert DEF.target_days(pri) == days


def test_demo_policy_is_synthetic_with_organisation():
    p = parse_policy(demo_policy_toml("Plant X (fictional)"))
    assert p.synthetic is True and p.organisation == "Plant X (fictional)"
    assert {k: getattr(p, k) for k in THRESHOLD_KEYS} == {k: getattr(DEF, k)
                                                           for k in THRESHOLD_KEYS}


@pytest.mark.parametrize("key", sorted(INT_KEYS))
def test_int_keys_parse_to_int(key):
    p = parse_policy(f"[thresholds]\n{key} = 5.0\n")
    assert getattr(p, key) == 5 and isinstance(getattr(p, key), int)


@pytest.mark.parametrize("key", sorted(INT_KEYS))
def test_int_keys_reject_fractions(key):
    with pytest.raises(PolicyError, match="whole"):
        parse_policy(f"[thresholds]\n{key} = 2.5\n")


@pytest.mark.parametrize("key", sorted(PERCENT_KEYS))
def test_percent_keys_reject_above_100(key):
    with pytest.raises(PolicyError, match="percent"):
        parse_policy(f"[thresholds]\n{key} = 101\n")


@pytest.mark.parametrize("key", [k for k in THRESHOLD_KEYS if k not in ZERO_OK])
def test_positive_keys_reject_zero(key):
    with pytest.raises(PolicyError, match="above zero"):
        parse_policy(f"[thresholds]\n{key} = 0\n")


@pytest.mark.parametrize("key", sorted(ZERO_OK))
def test_zero_ok_keys_accept_zero(key):
    assert getattr(parse_policy(f"[thresholds]\n{key} = 0\n"), key) == 0


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_negative_rejected(key):
    with pytest.raises(PolicyError):
        parse_policy(f"[thresholds]\n{key} = -1\n")


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_text_rejected(key):
    with pytest.raises(PolicyError, match="number"):
        parse_policy(f'[thresholds]\n{key} = "4"\n')


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_bool_rejected(key):
    with pytest.raises(PolicyError, match="number"):
        parse_policy(f"[thresholds]\n{key} = true\n")


@pytest.mark.parametrize("text,msg", [
    ("nonsense = 1\n", "unknown policy key"),
    ("[thresholds]\nmystery = 1\n", "unknown threshold"),
    ("[story]\nmystery = 1\n", "unknown story"),
    ("[story]\ndip_pct = 120\n", "percent"),
    ("[story]\nmin_events = 2.5\n", "whole"),
    ("[story]\nmin_events = 0\n", "above zero"),
    ("thresholds = 3\n", "table"),
    ("story = 3\n", "table"),
    ('synthetic = "yes"\n', "true or false"),
    ("name = 3\n", "text"),
    ('organisation = "  "\n', "text"),
    ("[thresholds\n", "TOML"),
    ("[thresholds]\npm_grace_pct = nan\n", "number"),
])
def test_bad_policy(text, msg):
    with pytest.raises(PolicyError, match=msg):
        parse_policy(text)


def test_empty_policy_is_default():
    assert parse_policy("") == DEF


def test_names_are_stripped():
    p = parse_policy('name = " N "\norganisation = " O "\n')
    assert (p.name, p.organisation) == ("N", "O")


def test_load_policy_none_is_default(tmp_path):
    assert load_policy(None) == DEF and load_policy(None, tmp_path) == DEF


def test_load_policy_from_folder(tmp_path):
    (tmp_path / "policy.toml").write_text("[thresholds]\nrepeat_days = 20\n", encoding="utf-8")
    assert load_policy(None, tmp_path).repeat_days == 20


def test_load_policy_explicit_path_wins(tmp_path):
    (tmp_path / "policy.toml").write_text("[thresholds]\nrepeat_days = 20\n", encoding="utf-8")
    other = tmp_path / "other.toml"
    other.write_text("[thresholds]\nrepeat_days = 25\n", encoding="utf-8")
    assert load_policy(other, tmp_path).repeat_days == 25


def test_load_policy_missing_file(tmp_path):
    with pytest.raises(PolicyError, match="not found"):
        load_policy(tmp_path / "none.toml")
