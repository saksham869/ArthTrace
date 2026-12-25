"""ArthTrace's template of tax deducted: one row per line of Form 26AS's part on tax deducted at source, as a CSV file
or an Excel workbook (kernel/templates.py).

    deductor,tan,section,transaction_date,booking_status,booking_date,amount_paid,tax_deducted,tds_deposited,remarks

It is ArthTrace's own template, for lines copied from Form 26AS (or the AIS's part on TDS) into these columns, with
the deductor's name and TAN on every line; a download whose rows each name the deductor is read through a map a CA of
the firm makes once (lines_map.py), with the same checks. Columns are matched by name, every row is kept as written,
and any other set of columns is refused.

deductor is the deductor's name and tan its TAN, four letters, five digits and a letter. section is the section or
section code as printed, such as 194A or 1029, kept as written. transaction_date is the date of payment or credit and
booking_date the date of booking, YYYY-MM-DD; in a workbook, a date cell reads that way whatever date format Excel
shows it in. booking_status is F, U, P or O, as the statement prints it. amount_paid, tax_deducted and tds_deposited
are rupees, zero or more. booking_status, booking_date, tds_deposited and remarks may be empty, since the AIS's lines
give no status of booking.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import money, templates
from arth_engine.kernel.ids import record_id
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow, SourceLocation

from ..model import STATUSES, TdsLine, income_kind, tan_problem

KIND = "tax.tds_lines"
LAYOUT = "arthtrace.tds_lines_csv/v1"
XLSX_LAYOUT = "arthtrace.tds_lines_xlsx/v1"
XLS_LAYOUT = "arthtrace.tds_lines_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = (
    "deductor", "tan", "section", "transaction_date", "booking_status", "booking_date", "amount_paid", "tax_deducted",
    "tds_deposited", "remarks",
)  # fmt: skip
CURRENCY = "INR"  # Form 26AS gives rupees

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _template(blob: bytes) -> templates.Template | None:
    try:
        return templates.read(blob)
    except templates.Unreadable:
        return None


class TdsLinesTemplate:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        template = _template(blob)
        if template is None or template.differs(COLUMNS):
            return None
        return LAYOUTS[template.form]

    def explain(self, blob: bytes) -> str:
        try:
            template = templates.read(blob)
        except templates.Unreadable as exc:
            return f"layout {LAYOUT}, {XLSX_LAYOUT} or {XLS_LAYOUT}: {exc}"
        return f"layout {LAYOUTS[template.form]}; {template.differs(COLUMNS) or 'it matches'}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its row number. Rows with nothing in them are skipped."""
        template = templates.read(blob)
        rows = [
            RawRow(
                id=record_id("raw", document_sha256, None, number),
                kind=KIND,
                source=SourceLocation(document_sha256, None, number),
                cells=tuple(zip(template.header, cells)),
            )
            for number, cells in template.records(name)
        ]
        if not rows:
            raise RowError(name, 1, None, "the file lists no lines of tax deducted")
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[TdsLine]:
        return lines_of(rows, lambda row, sequence: line(row, name, sequence, cells_of(row)))


def cells_of(row: RawRow) -> dict[str, str]:
    """A raw row's cells by their column, as text, trimmed."""
    return {column: value.strip() for column, value in row.cells}


def lines_of(rows: list[RawRow], read: Callable[[RawRow, int], TdsLine]) -> list[TdsLine]:
    """Each row's line, read by the template or a CA's map, in the file's order."""
    return [read(row, sequence) for sequence, row in enumerate(rows, start=1)]


def line(row: RawRow, name: str, sequence: int, cells: dict[str, str], columns: dict[str, str] | None = None) -> TdsLine:
    """A line, checked, from its fields as text: the template's cells, or what a CA's map read (its dates already
    YYYY-MM-DD and its numbers plain). A refusal names the file's own column for the field (columns; the template's
    name by default)."""
    titles = columns or {}

    def refuse(column: str, message: str) -> RowError:
        return RowError(name, row.source.row, titles.get(column, column), message, page=row.source.page)

    def text(column: str, what: str) -> str:
        value = cells.get(column, "")
        if not value:
            raise refuse(column, f"is empty; every line gives {what}")
        return value

    def day(column: str, *, required: bool) -> str:
        value = cells.get(column, "")
        if not value and not required:
            return ""
        if not _DATE.fullmatch(value):
            raise refuse(column, f"{value!r} is not a YYYY-MM-DD date")
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise refuse(column, f"{value!r} is not a real date") from exc
        return value

    def rupees(column: str, *, required: bool) -> Money | None:
        written = cells.get(column, "")
        if not written:
            if required:
                raise refuse(column, "is empty; every line gives the amount paid and the tax deducted")
            return None
        try:
            value = money.parse_decimal(written)
        except money.NotExact as exc:
            raise refuse(column, str(exc)) from exc
        if value < 0:
            raise refuse(column, f"{written!r} is below zero; Form 26AS writes amounts as zero or more")
        return Money(value.quantize(Decimal("0.01")) if value.as_tuple().exponent >= -2 else value, CURRENCY)

    deductor = text("deductor", "its deductor's name")
    tan = text("tan", "its deductor's TAN").upper()
    problem = tan_problem(tan)
    if problem:
        raise refuse("tan", problem)
    section = text("section", "the section the tax was deducted under")
    status = cells.get("booking_status", "").upper()
    if status and status not in STATUSES:
        legend = ", ".join(f"{code} ({words})" for code, words in STATUSES.items())
        raise refuse("booking_status", f"{cells['booking_status']!r} is not a status of booking: Form 26AS prints {legend}")
    amount_paid = rupees("amount_paid", required=True)
    tax_deducted = rupees("tax_deducted", required=True)
    assert amount_paid is not None and tax_deducted is not None
    return TdsLine(
        id=record_id("tds", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        deductor=deductor,
        tan=tan,
        section=section,
        kind=income_kind(section),
        paid_on=day("transaction_date", required=True),
        status=status,
        booked_on=day("booking_date", required=False),
        amount_paid=amount_paid,
        tax_deducted=tax_deducted,
        tds_deposited=rupees("tds_deposited", required=False),
        remarks=cells.get("remarks", ""),
        source=row.source,
    )
