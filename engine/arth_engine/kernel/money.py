"""Exact numbers.

Decimals are parsed straight from the source text and never pass through floating point. Values are
written at a fixed scale, and the engine refuses, rather than rounds, a value that would lose digits.
Rounding happens only at output, under a versioned rule (from week 3).
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

MONEY = Decimal("0.01")  # rupee amounts: 2 places
PRICE = Decimal("0.000001")  # prices: 6 places, the most Zerodha exports are known to carry

_PLAIN_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")


class NotExact(ValueError):
    """A number that cannot be taken exactly as written."""


def parse_decimal(text: str) -> Decimal:
    """Read a plain decimal such as '120.05'. Refuses commas, exponents, currency signs and blanks."""
    stripped = text.strip()
    if not _PLAIN_NUMBER.fullmatch(stripped):
        raise NotExact(f"{text!r} is not a plain decimal number")
    return Decimal(stripped)


def fix_scale(value: Decimal, scale: Decimal) -> Decimal:
    """Write a value at a fixed scale. Refuses if any digit would be lost."""
    try:
        fixed = value.quantize(scale)
    except InvalidOperation as exc:
        raise NotExact(f"{value} cannot be written at scale {scale}") from exc
    if fixed != value:
        raise NotExact(f"{value} has more decimal places than {scale} allows")
    return fixed


def parse_quantity(text: str) -> int:
    """Read a whole quantity. '75' and '75.000000' are both 75; '7.5' is refused."""
    value = parse_decimal(text)
    if value != value.to_integral_value():
        raise NotExact(f"{text!r} is not a whole quantity")
    return int(value)
