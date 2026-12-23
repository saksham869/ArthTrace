"""ArthTrace's foreign dividend schedule: a template, one row per dividend received, as a CSV file or an
Excel workbook (kernel/templates.py).

    pay_date,payer,isin,country,currency,gross,tax_withheld

It is ArthTrace's own template, filled in from a platform's statements, not a broker's format;
adapters for real statements come with consented files. Columns are matched by name, every row is
kept as written, and any other set of columns is refused. Amounts are plain decimals in the
dividend's own currency; a dividend paid in rupees does not belong here. In a workbook, a pay_date
cell reads as YYYY-MM-DD whatever date format Excel shows it in.
"""
from __future__ import annotations

from arth_engine.kernel import templates
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..model import Dividend
from . import fields

KIND = "foreign.dividends"
LAYOUT = "arthtrace.foreign_dividends/v1"
XLSX_LAYOUT = "arthtrace.foreign_dividends_xlsx/v1"
XLS_LAYOUT = "arthtrace.foreign_dividends_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = fields.FIELDS  # the template's columns are the fields themselves
NAMES = {field: field for field in fields.FIELDS}


class DividendSchedule:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        try:
            template = templates.read(blob)
        except templates.Unreadable:
            return None
        return None if template.differs(COLUMNS) else LAYOUTS[template.form]

    def explain(self, blob: bytes) -> str:
        try:
            template = templates.read(blob)
        except templates.Unreadable as exc:
            return f"layout {LAYOUT}, {XLSX_LAYOUT} or {XLS_LAYOUT}: {exc}"
        return f"layout {LAYOUTS[template.form]}; {template.differs(COLUMNS) or 'it matches'}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its row number. Rows with nothing in them are skipped."""
        template = templates.read(blob)
        return [
            RawRow(
                id=record_id("raw", document_sha256, None, number),
                kind=KIND,
                source=SourceLocation(document_sha256, None, number),
                cells=tuple(zip(template.header, cells)),
            )
            for number, cells in template.records(name)
        ]

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Dividend]:
        return [fields.dividend(row, name, dict(row.cells), NAMES) for row in rows]
