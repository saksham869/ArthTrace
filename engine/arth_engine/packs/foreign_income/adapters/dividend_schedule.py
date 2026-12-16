"""ArthTrace's foreign dividend schedule: a CSV template, one row per dividend received.

    pay_date,payer,isin,country,currency,gross,tax_withheld

It is ArthTrace's own template, filled in from a platform's statements, not a broker's format;
adapters for real statements come with consented files. Columns are matched by name, every row is
kept as written, and any other set of columns is refused. Amounts are plain decimals in the
dividend's own currency; a dividend paid in rupees does not belong here.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date

from arth_engine.errors import RowError
from arth_engine.kernel import money
from arth_engine.kernel.ids import record_id
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow, SourceLocation

from ..model import Dividend

KIND = "foreign.dividends"
LAYOUT = "arthtrace.foreign_dividends/v1"
COLUMNS = ("pay_date", "payer", "isin", "country", "currency", "gross", "tax_withheld")

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}\d")
_COUNTRY = re.compile(r"[A-Z]{2}")


def _decode(blob: bytes) -> str | None:
    try:
        return blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _header(blob: bytes) -> list[str] | None:
    text = _decode(blob)
    if text is None:
        return None
    try:
        first = next(csv.reader(io.StringIO(text, newline="")))
    except (StopIteration, csv.Error):
        return None
    return [name.strip().lower() for name in first]


class DividendSchedule:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        header = _header(blob)
        if not header or len(set(header)) != len(header) or set(header) != set(COLUMNS):
            return None
        return LAYOUT

    def explain(self, blob: bytes) -> str:
        header = _header(blob)
        if header is None:
            return "not a UTF-8 CSV file"
        if not header or header == [""]:
            return "the file is empty"
        if len(set(header)) != len(header):
            return "a column name appears twice"
        missing = ", ".join(sorted(set(COLUMNS) - set(header))) or "none"
        unexpected = ", ".join(sorted(set(header) - set(COLUMNS))) or "none"
        return f"layout {LAYOUT}; missing columns: {missing}; unexpected columns: {unexpected}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its line number. Blank lines are skipped."""
        text = _decode(blob)
        assert text is not None
        reader = csv.reader(io.StringIO(text, newline=""))
        header = [column.strip().lower() for column in next(reader)]
        rows: list[RawRow] = []
        for fields in reader:
            line = reader.line_num
            if not fields or all(not value.strip() for value in fields):
                continue
            if len(fields) != len(header):
                raise RowError(name, line, None, f"has {len(fields)} cells but the header has {len(header)}")
            rows.append(
                RawRow(
                    id=record_id("raw", document_sha256, None, line),
                    kind=KIND,
                    source=SourceLocation(document_sha256, None, line),
                    cells=tuple(zip(header, fields)),
                )
            )
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Dividend]:
        return [self._dividend(row, name) for row in rows]

    def _dividend(self, row: RawRow, name: str) -> Dividend:
        cells = dict(row.cells)
        line = row.source.row

        def value(column: str) -> str:
            text = cells[column].strip()
            if not text:
                raise RowError(name, line, column, "is empty")
            return text

        def matching(column: str, pattern: re.Pattern, what: str) -> str:
            text = value(column).upper()
            if not pattern.fullmatch(text):
                raise RowError(name, line, column, f"{cells[column]!r} is not {what}")
            return text

        def amount(column: str):
            try:
                return money.parse_decimal(value(column))
            except money.NotExact as exc:
                raise RowError(name, line, column, str(exc)) from exc

        pay_date = value("pay_date")
        if not _DATE.fullmatch(pay_date):
            raise RowError(name, line, "pay_date", f"{pay_date!r} is not a YYYY-MM-DD date")
        try:
            date.fromisoformat(pay_date)
        except ValueError as exc:
            raise RowError(name, line, "pay_date", f"{pay_date!r} is not a real date") from exc
        currency = matching("currency", re.compile(r"[A-Z]{3}"), "a three-letter currency code")
        if currency == "INR":
            raise RowError(name, line, "currency", "a dividend paid in rupees is not foreign-currency income")
        gross, tax = amount("gross"), amount("tax_withheld")
        if gross <= 0:
            raise RowError(name, line, "gross", f"{cells['gross']!r} is not a positive amount")
        if tax < 0 or tax > gross:
            what = f"{cells['tax_withheld']!r} is not between 0 and the gross amount"
            raise RowError(name, line, "tax_withheld", what)
        return Dividend(
            id=record_id("dividend", row.source.document_sha256, None, line),
            raw_row_id=row.id,
            pay_date=pay_date,
            payer=value("payer"),
            isin=matching("isin", _ISIN, "an ISIN"),
            country=matching("country", _COUNTRY, "a two-letter country code"),
            gross=Money(gross, currency),
            tax_withheld=Money(tax, currency),
            source=row.source,
        )
