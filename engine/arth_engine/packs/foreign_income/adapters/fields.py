"""What every dividend adapter checks before a row becomes a Dividend, whatever its file looked like.

An adapter turns its own cells into plain text values (the date as YYYY-MM-DD, amounts as plain
decimals in the dividend's currency) and names the column each came from, so a refusal points at
the file's own column: "pay_date" in the schedule, "Pay date" on a PDF statement. A refusal also
points at the row's own place: a CSV's or a workbook's row, or a PDF's page and line.
"""
from __future__ import annotations

import re
from datetime import date

from arth_engine.errors import RowError
from arth_engine.kernel import money
from arth_engine.kernel.ids import record_id
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow

from ..model import Dividend

FIELDS = ("pay_date", "payer", "isin", "country", "currency", "gross", "tax_withheld")

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}\d")
_COUNTRY = re.compile(r"[A-Z]{2}")
_CURRENCY = re.compile(r"[A-Z]{3}")


def refuse(row: RawRow, name: str, column: str | None, message: str) -> RowError:
    """A RowError at the row's place in its file."""
    return RowError(name, row.source.row, column, message, page=row.source.page)


def dividend(row: RawRow, name: str, values: dict[str, str], columns: dict[str, str]) -> Dividend:
    """The Dividend for one row. values and columns are keyed by FIELDS: each value as text, and the
    name of the file's column it came from."""

    def value(field: str) -> str:
        text = values[field].strip()
        if not text:
            raise refuse(row, name, columns[field], "is empty")
        return text

    def matching(field: str, pattern: re.Pattern, what: str) -> str:
        text = value(field).upper()
        if not pattern.fullmatch(text):
            raise refuse(row, name, columns[field], f"{values[field]!r} is not {what}")
        return text

    def amount(field: str):
        try:
            return money.parse_decimal(value(field))
        except money.NotExact as exc:
            raise refuse(row, name, columns[field], str(exc)) from exc

    pay_date = value("pay_date")
    if not _DATE.fullmatch(pay_date):
        raise refuse(row, name, columns["pay_date"], f"{pay_date!r} is not a YYYY-MM-DD date")
    try:
        date.fromisoformat(pay_date)
    except ValueError as exc:
        raise refuse(row, name, columns["pay_date"], f"{pay_date!r} is not a real date") from exc
    currency = matching("currency", _CURRENCY, "a three-letter currency code")
    if currency == "INR":
        raise refuse(row, name, columns["currency"], "a dividend paid in rupees is not foreign-currency income")
    gross, tax = amount("gross"), amount("tax_withheld")
    if gross <= 0:
        raise refuse(row, name, columns["gross"], f"{values['gross']!r} is not a positive amount")
    if tax < 0 or tax > gross:
        what = f"{values['tax_withheld']!r} is not between 0 and the gross amount"
        raise refuse(row, name, columns["tax_withheld"], what)
    return Dividend(
        id=record_id("dividend", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        pay_date=pay_date,
        payer=value("payer"),
        isin=matching("isin", _ISIN, "an ISIN"),
        country=matching("country", _COUNTRY, "a two-letter country code"),
        gross=Money(gross, currency),
        tax_withheld=Money(tax, currency),
        source=row.source,
    )
