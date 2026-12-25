"""What both payment templates check in a cell: text, a date, an amount, an account, a bank code, a currency.

An account is kept as letters and digits only, in upper case: spaces and hyphens a file writes between
groups of digits are dropped, so 5010 0000 0101 and 501000000101 are the same account. An account written
with hidden digits (****0101, or XXXXXXXX0101) is refused: a few digits cannot show which account the money
went to. A bank code (an IFSC, a sort code, a SWIFT code) is kept the same way.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import money
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_GAPS = re.compile(r"[\s-]+")
_PLAIN = re.compile(r"[A-Z0-9]+")
_HIDDEN = re.compile(r"\*|X{3,}")


class Cells:
    """One row of a template, as text by column, with the checks both templates make."""

    def __init__(self, row: RawRow, name: str, cells: dict[str, str]):
        self.row, self.name, self.cells = row, name, cells

    def refuse(self, column: str, message: str) -> RowError:
        return RowError(self.name, self.row.source.row, column, message, page=self.row.source.page)

    def text(self, column: str, *, required: bool = True) -> str:
        value = self.cells[column]
        if required and not value:
            raise self.refuse(column, "is empty")
        return value

    def day(self, column: str) -> str:
        text = self.text(column)
        if not _DATE.fullmatch(text):
            raise self.refuse(column, f"{text!r} is not a YYYY-MM-DD date")
        try:
            date.fromisoformat(text)
        except ValueError as exc:
            raise self.refuse(column, f"{text!r} is not a real date") from exc
        return text

    def currency(self) -> str:
        code = self.cells["currency"].upper()
        if not _CURRENCY.fullmatch(code):
            raise self.refuse("currency", f"{self.cells['currency']!r} is not a three-letter currency code")
        return code

    def amount(self, column: str, currency: str) -> Money:
        text = self.text(column)
        try:
            value = money.parse_decimal(text)
        except money.NotExact as exc:
            raise self.refuse(column, str(exc)) from exc
        if value <= 0:
            raise self.refuse(column, f"{text!r} is not above zero; a payment's amount is written as more than zero")
        return Money(value.quantize(Decimal("0.01")) if value.as_tuple().exponent >= -2 else value, currency)

    def account(self, column: str) -> str:
        """An account or a bank code, as letters and digits in upper case."""
        written = self.text(column)
        kept = _GAPS.sub("", written).upper()
        if _HIDDEN.search(kept):
            raise self.refuse(column, f"{written!r} hides some of its characters; the template takes the whole number, "
                                      "since a few digits cannot show which account the money went to")  # fmt: skip
        if not _PLAIN.fullmatch(kept):
            raise self.refuse(column, f"{written!r} is not letters and digits")
        return kept
