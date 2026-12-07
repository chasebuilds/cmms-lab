"""Number formatting and small statistics."""

import math

import pytest

from cmms_lab.values import fixed, join, mean, median, num, pct, plural, total


@pytest.mark.parametrize("x,digits,out", [
    (0.0, 1, "0.0"), (-0.0, 1, "0.0"), (-0.04, 1, "0.0"), (-0.049, 1, "0.0"), (-0.05, 1, "-0.1"),
    (-0.4, 0, "0"), (-0.6, 0, "-1"), (1234.5, 1, "1,234.5"), (1234567.891, 2, "1,234,567.89"),
    (5, 0, "5"), (-12.34, 1, "-12.3"), (0.004, 2, "0.00"), (-0.004, 2, "0.00"),
    (99.95, 1, "100.0"), (1e6, 0, "1,000,000")])
def test_num(x, digits, out):
    assert num(x, digits) == out


@pytest.mark.parametrize("x", [-0.0, -0.0001, -0.0004, -1e-12])
def test_num_never_prints_negative_zero(x):
    for d in (0, 1, 2, 3):
        assert not num(x, d).startswith("-")


@pytest.mark.parametrize("x,digits,out", [(-0.0, 1, 0.0), (-0.04, 1, 0.0), (1.26, 1, 1.3),
                                          (2.5, 0, 2.0), (-3.14159, 2, -3.14)])
def test_fixed(x, digits, out):
    v = fixed(x, digits)
    assert v == out and math.copysign(1, v) == math.copysign(1, out or 1.0)


def test_total_uses_fsum():
    xs = [0.1] * 10 + [1e16, -1e16]
    assert total(xs) == math.fsum(xs) == 1.0


def test_total_is_order_independent():
    xs = [0.1, 0.2, 0.3, 1e-9, 7.25, 1e10, -1e10]
    assert total(xs) == total(list(reversed(xs))) == total(sorted(xs))


@pytest.mark.parametrize("xs,out", [([1.0], 1.0), ([1.0, 2.0, 3.0], 2.0), ([0.1, 0.2], 0.15)])
def test_mean(xs, out):
    assert mean(xs) == pytest.approx(out)


def test_mean_of_nothing():
    with pytest.raises(ValueError):
        mean([])


@pytest.mark.parametrize("xs,out", [([3.0], 3.0), ([3.0, 1.0], 2.0), ([5.0, 1.0, 3.0], 3.0),
                                    ([4.0, 1.0, 3.0, 2.0], 2.5), ([7.0, 7.0, 7.0, 1.0], 7.0)])
def test_median(xs, out):
    assert median(xs) == out


def test_median_of_nothing():
    with pytest.raises(ValueError):
        median([])


@pytest.mark.parametrize("part,whole,out", [(1, 4, 25.0), (0, 5, 0.0), (3, 0, 0.0),
                                            (5, 5, 100.0)])
def test_pct(part, whole, out):
    assert pct(part, whole) == out


@pytest.mark.parametrize("n,word,many,out", [
    (1, "week", "", "1 week"), (2, "week", "", "2 weeks"), (0, "row", "", "0 rows"),
    (1, "emergency", "emergencies", "1 emergency"),
    (3, "emergency", "emergencies", "3 emergencies")])
def test_plural(n, word, many, out):
    assert plural(n, word, many) == out


@pytest.mark.parametrize("items,out", [([], ""), (["a"], "a"), (["a", "b"], "a and b"),
                                       (["a", "b", "c"], "a, b and c")])
def test_join(items, out):
    assert join(items) == out
