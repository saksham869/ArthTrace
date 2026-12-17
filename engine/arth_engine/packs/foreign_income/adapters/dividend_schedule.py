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

from arth_engine.errors import RowError
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..model import Dividend
from . import fields

KIND = "foreign.dividends"
LAYOUT = "arthtrace.foreign_dividends/v1"
COLUMNS = fields.FIELDS  # the template's columns are the fields themselves
NAMES = {field: field for field in fields.FIELDS}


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
        for cells in reader:
            line = reader.line_num
            if not cells or all(not value.strip() for value in cells):
                continue
            if len(cells) != len(header):
                raise RowError(name, line, None, f"has {len(cells)} cells but the header has {len(header)}")
            rows.append(
                RawRow(
                    id=record_id("raw", document_sha256, None, line),
                    kind=KIND,
                    source=SourceLocation(document_sha256, None, line),
                    cells=tuple(zip(header, cells)),
                )
            )
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Dividend]:
        return [fields.dividend(row, name, dict(row.cells), NAMES) for row in rows]
