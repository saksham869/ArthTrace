"""ArthTrace's AIS sales template: one row per sale of securities the AIS lists, as a CSV file or an Excel workbook
(kernel/templates.py).

    sold_on,isin,security,security_class,quantity,sale_consideration,cost_of_acquisition,information_code,reported_by

It is ArthTrace's own template, for sales copied from the AIS into these columns; the AIS's own download is read
through a map a CA of the firm makes once (sales_map.py), with the same checks. Columns are matched by name, every
row is kept as written, and any other set of columns is refused.

sold_on is the date of sale or transfer the AIS gives, YYYY-MM-DD; in a workbook, a date cell reads that way whatever
date format Excel shows it in. isin is the security's ISIN, checked with its check digit. quantity is the units
sold, more than zero, and may have decimals, since a mutual fund's units come in parts. sale_consideration is the
sale's value as the AIS gives it, in rupees, zero or more, and cost_of_acquisition the cost it estimates, which may be
empty. security, security_class, information_code and reported_by are kept as written and may be empty.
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

from ..model import AisSale, isin_problem

KIND = "ais.sale_of_securities"
LAYOUT = "arthtrace.ais_sales_csv/v1"
XLSX_LAYOUT = "arthtrace.ais_sales_xlsx/v1"
XLS_LAYOUT = "arthtrace.ais_sales_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = (
    "sold_on", "isin", "security", "security_class", "quantity", "sale_consideration", "cost_of_acquisition",
    "information_code", "reported_by",
)  # fmt: skip
CURRENCY = "INR"  # the AIS gives rupees

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _template(blob: bytes) -> templates.Template | None:
    try:
        return templates.read(blob)
    except templates.Unreadable:
        return None


class AisSalesTemplate:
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
            raise RowError(name, 1, None, "the file lists no sales")
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[AisSale]:
        return sales_of(rows, lambda row, sequence: sale(row, name, sequence, cells_of(row)))


def cells_of(row: RawRow) -> dict[str, str]:
    """A raw row's cells by their column, as text, trimmed."""
    return {column: value.strip() for column, value in row.cells}


def sales_of(rows: list[RawRow], read: Callable[[RawRow, int], AisSale]) -> list[AisSale]:
    """Each row's sale, read by the template or a CA's map, in the file's order."""
    return [read(row, sequence) for sequence, row in enumerate(rows, start=1)]


def sale(row: RawRow, name: str, sequence: int, cells: dict[str, str], columns: dict[str, str] | None = None) -> AisSale:
    """A sale, checked, from its fields as text: the template's cells, or what a CA's map read (its date already
    YYYY-MM-DD and its numbers plain). A refusal names the file's own column for the field (columns; the template's
    name by default)."""
    titles = columns or {}

    def refuse(column: str, message: str) -> RowError:
        return RowError(name, row.source.row, titles.get(column, column), message, page=row.source.page)

    def number(column: str) -> Decimal | None:
        text = cells.get(column, "")
        if not text:
            return None
        try:
            return money.parse_decimal(text)
        except money.NotExact as exc:
            raise refuse(column, str(exc)) from exc

    def rupees(column: str, *, required: bool) -> Money | None:
        value = number(column)
        if value is None:
            if required:
                raise refuse(column, "is empty; every sale gives its value")
            return None
        if value < 0:
            raise refuse(column, f"{cells[column]!r} is below zero; a sale's value and cost are written as zero or more")
        return Money(value.quantize(Decimal("0.01")) if value.as_tuple().exponent >= -2 else value, CURRENCY)

    sold_on = cells.get("sold_on", "")
    if not _DATE.fullmatch(sold_on):
        raise refuse("sold_on", f"{sold_on!r} is not a YYYY-MM-DD date")
    try:
        date.fromisoformat(sold_on)
    except ValueError as exc:
        raise refuse("sold_on", f"{sold_on!r} is not a real date") from exc
    isin = cells.get("isin", "").upper()
    problem = isin_problem(isin)
    if problem:
        raise refuse("isin", problem)
    quantity = number("quantity")
    if quantity is None or quantity <= 0:
        raise refuse("quantity", f"{cells.get('quantity', '')!r} is not more than zero; a sale sells some units")
    consideration = rupees("sale_consideration", required=True)
    assert consideration is not None
    return AisSale(
        id=record_id("aissale", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        sold_on=sold_on,
        isin=isin,
        security=cells.get("security", ""),
        security_class=cells.get("security_class", ""),
        quantity=quantity,
        consideration=consideration,
        cost=rupees("cost_of_acquisition", required=False),
        information_code=cells.get("information_code", ""),
        reported_by=cells.get("reported_by", ""),
        source=row.source,
    )
