"""Exact numbers, and money that knows its currency.

Decimals are parsed straight from the source text and never pass through floating point. Values are
written at a fixed scale, and the engine refuses, rather than rounds, a value that would lose digits.
Rounding happens only at output, under a versioned rule (from week 3).

Money pairs an exact amount with its ISO 4217 currency code. Amounts in different currencies never
add up: one has to be converted first, and kernel/fx.py records how.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

MONEY = Decimal("0.01")  # rupee amounts: 2 places
PRICE = Decimal("0.000001")  # prices: 6 places, the most Zerodha exports are known to carry

_PLAIN_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")
_CURRENCY = re.compile(r"[A-Z]{3}")


class NotExact(ValueError):
    """A number that cannot be taken exactly as written."""


class CurrencyMismatch(ValueError):
    """Amounts in two currencies were combined without a conversion."""


@dataclass(frozen=True)
class Money:
    amount: Decimal  # exact, at the scale it was given
    currency: str  # ISO 4217, upper case: "INR", "USD"

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal) or not self.amount.is_finite():
            raise NotExact(f"{self.amount!r} is not an exact decimal amount")
        if not isinstance(self.currency, str) or not _CURRENCY.fullmatch(self.currency):
            raise ValueError(f"{self.currency!r} is not a three-letter upper-case currency code")

    def _same_currency(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise TypeError(f"cannot combine money with {type(other).__name__}")
        if other.currency != self.currency:
            raise CurrencyMismatch(f"{self.currency} and {other.currency} do not add up; convert one first")

    def __add__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def to_canonical(self) -> dict[str, Any]:
        return {"amount": self.amount, "currency": self.currency}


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
