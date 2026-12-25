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
    """One row's values by field, as text, with the checks both templates and their maps make. A refusal names
    the file's own column for the field: the template's, or the one a CA's map gives it."""

    def __init__(self, row: RawRow, name: str, values: dict[str, str], columns: dict[str, str] | None = None):
        self.row, self.name, self.values, self.columns = row, name, values, columns or {}

    def refuse(self, field: str, message: str) -> RowError:
        title = self.columns.get(field, field)
        return RowError(self.name, self.row.source.row, title, message, page=self.row.source.page)

    def text(self, field: str, *, required: bool = True) -> str:
        value = self.values.get(field, "")
        if required and not value:
            raise self.refuse(field, "is empty")
        return value

    def day(self, field: str) -> str:
        text = self.text(field)
        if not _DATE.fullmatch(text):
            raise self.refuse(field, f"{text!r} is not a YYYY-MM-DD date")
        try:
            date.fromisoformat(text)
        except ValueError as exc:
            raise self.refuse(field, f"{text!r} is not a real date") from exc
        return text

    def currency(self) -> str:
        written = self.values.get("currency", "")
        code = written.upper()
        if not _CURRENCY.fullmatch(code):
            raise self.refuse("currency", f"{written!r} is not a three-letter currency code")
        return code

    def amount(self, field: str, currency: str) -> Money:
        text = self.text(field)
        try:
            value = money.parse_decimal(text)
        except money.NotExact as exc:
            raise self.refuse(field, str(exc)) from exc
        if value <= 0:
            raise self.refuse(field, f"{text!r} is not above zero; a payment's amount is written as more than zero")
        return Money(value.quantize(Decimal("0.01")) if value.as_tuple().exponent >= -2 else value, currency)

    def account(self, field: str) -> str:
        """An account or a bank code, as letters and digits in upper case."""
        written = self.text(field)
        kept = _GAPS.sub("", written).upper()
        if _HIDDEN.search(kept):
            raise self.refuse(field, f"{written!r} hides some of its characters; a file must give the whole number, "
                                     "since a few digits cannot show which account the money went to")  # fmt: skip
        if not _PLAIN.fullmatch(kept):
            raise self.refuse(field, f"{written!r} is not letters and digits")
        return kept
