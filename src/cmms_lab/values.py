"""Number formatting and small statistics: float sums with math.fsum (so results are the same
on every Python version), and never a negative zero."""

from __future__ import annotations

import math


def total(xs: list[float] | tuple[float, ...]) -> float:
    """A float sum that does not depend on the order of rounding: math.fsum."""
    return math.fsum(xs)


def mean(xs: list[float]) -> float:
    if not xs:
        raise ValueError("mean of nothing")
    return math.fsum(xs) / len(xs)


def num(x: float, digits: int = 1) -> str:
    """Fixed decimals with thousands commas; -0.0 prints as 0.0."""
    s = f"{x:,.{digits}f}"
    if s.startswith("-") and not any(ch in "123456789" for ch in s):
        s = s[1:]
    return s


def fixed(x: float, digits: int = 1) -> float:
    """A float rounded for JSON, with -0.0 turned into 0.0."""
    v = round(x, digits)
    return 0.0 if v == 0 else v


def pct(part: float, whole: float) -> float:
    return 0.0 if not whole else 100 * part / whole


def median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    if not n:
        raise ValueError("median of nothing")
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def plural(n: int, word: str, many: str = "") -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def join(items: list[str]) -> str:
    if not items:
        return ""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
