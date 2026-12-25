"""ArthTrace's settlement report: a template, one row per line of a payment gateway's settlement report, as a
CSV file or an Excel workbook (kernel/templates.py).

    type,entity_id,order_id,created_on,currency,amount,fee,tax,debit,credit,settlement_id,settlement_utr,settled_on

It is ArthTrace's own template, for a report downloaded from a gateway and put into these columns; a
gateway's own report is read through a map a CA of the firm makes once (settlement_map.py), with the same
checks. Columns are matched by name, every row is kept as written, and any other set of columns is refused.

type is payment, refund, chargeback or adjustment. entity_id is the gateway's id for the line and order_id
the merchant's order, which may be empty. Dates are YYYY-MM-DD; in a workbook, a date cell reads that way
whatever date format Excel shows it in. Amounts are plain decimals, zero or more, in one currency: amount
is what the line was for, fee the gateway's charge for it without tax, tax the tax on that fee, credit what
the line gave its settlement and debit what it took. A payment gives, so its debit is zero; a refund or a
chargeback takes, so its credit is; an adjustment does either; no line does both. An empty fee, tax, debit
or credit is zero. A line not settled yet leaves settlement_id, settlement_utr and settled_on empty; a
settled line gives its settlement and the date it was settled, and the settlement's UTR where the report
gives one. The same line twice in one report is refused.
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

from ..model import PAYMENT, TAKES, TYPES, SettlementLine

KIND = "gateway.settlement_report"
LAYOUT = "arthtrace.settlement_report_csv/v1"
XLSX_LAYOUT = "arthtrace.settlement_report_xlsx/v1"
XLS_LAYOUT = "arthtrace.settlement_report_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = (
    "type", "entity_id", "order_id", "created_on", "currency", "amount", "fee", "tax", "debit", "credit",
    "settlement_id", "settlement_utr", "settled_on",
)  # fmt: skip
SETTLEMENT = ("settlement_id", "settlement_utr", "settled_on")

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY = re.compile(r"[A-Z]{3}")


def _template(blob: bytes) -> templates.Template | None:
    try:
        return templates.read(blob)
    except templates.Unreadable:
        return None


class SettlementReportTemplate:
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
            raise RowError(name, 1, None, "the report has no lines")
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[SettlementLine]:
        return lines_of(rows, name, lambda row, sequence: line(row, name, sequence, cells_of(row)))


def cells_of(row: RawRow) -> dict[str, str]:
    """A raw row's cells by their column, as text, trimmed."""
    return {column: value.strip() for column, value in row.cells}


def lines_of(rows: list[RawRow], name: str, read: Callable[[RawRow, int], SettlementLine],
             columns: dict[str, str] | None = None) -> list[SettlementLine]:  # fmt: skip
    """Each row's line, read by the template or a CA's map: one report gives each line once, in one currency. A
    refusal names the file's own column (columns, by field; the template's names by default)."""
    titles = columns or {}
    lines: list[SettlementLine] = []
    seen: dict[tuple[str, str], int] = {}
    for sequence, row in enumerate(rows, start=1):
        item = read(row, sequence)
        key = (item.type, item.entity_id)
        if key in seen:
            said = f"repeats row {seen[key]}: the same {item.type} twice in one report"
            raise RowError(name, row.source.row, titles.get("entity_id", "entity_id"), said, page=row.source.page)
        seen[key] = row.source.row
        lines.append(item)
    currencies = sorted({item.amount.currency for item in lines})
    if len(currencies) > 1:
        said = f"one report is in one currency, not {', '.join(currencies)}"
        raise RowError(name, rows[0].source.row, titles.get("currency", "currency"), said, page=rows[0].source.page)
    return lines


def line(row: RawRow, name: str, sequence: int, cells: dict[str, str], columns: dict[str, str] | None = None) -> SettlementLine:
    """A settlement line, checked, from its fields as text: the template's cells, or what a CA's map read (its
    dates already YYYY-MM-DD, its numbers plain and its type one of TYPES). A refusal names the file's own column
    for the field (columns; the template's name by default)."""
    titles = columns or {}

    def refuse(column: str, message: str) -> RowError:
        return RowError(name, row.source.row, titles.get(column, column), message, page=row.source.page)

    def day(column: str) -> str:
        text = cells[column]
        if not _DATE.fullmatch(text):
            raise refuse(column, f"{text!r} is not a YYYY-MM-DD date")
        try:
            date.fromisoformat(text)
        except ValueError as exc:
            raise refuse(column, f"{text!r} is not a real date") from exc
        return text

    def amount(column: str, currency: str, *, required: bool = False) -> Money:
        text = cells[column]
        if not text and required:
            raise refuse(column, "is empty")
        try:
            value = money.parse_decimal(text or "0")
        except money.NotExact as exc:
            raise refuse(column, str(exc)) from exc
        if value < 0:
            raise refuse(column, f"{text!r} is below zero; amounts, fees, debits and credits are written as zero or more")
        return Money(value.quantize(Decimal("0.01")) if value.as_tuple().exponent >= -2 else value, currency)

    kind = cells["type"].lower()
    if kind not in TYPES:
        raise refuse("type", f"{cells['type']!r} is not one of {', '.join(TYPES)}")
    if not cells["entity_id"]:
        raise refuse("entity_id", "is empty")
    currency = cells["currency"].upper()
    if not _CURRENCY.fullmatch(currency):
        raise refuse("currency", f"{cells['currency']!r} is not a three-letter currency code")
    figures = {column: amount(column, currency, required=column == "amount") for column in ("amount", "fee", "tax",
                                                                                          "debit", "credit")}  # fmt: skip
    debit, credit = figures["debit"].amount, figures["credit"].amount
    if kind == PAYMENT and debit:
        raise refuse("debit", "a payment gives its settlement money, so its debit is zero")
    if kind in TAKES and credit:
        raise refuse("credit", f"a {kind} takes money from its settlement, so its credit is zero")
    if debit and credit:
        raise refuse("credit", "a line gives its settlement money or takes it, not both, and this one has a debit and a credit")
    created = day("created_on")
    settlement_id = cells["settlement_id"]
    if not settlement_id:
        given = next((column for column in SETTLEMENT[1:] if cells[column]), None)
        if given:
            raise refuse(given, "is given for a line with no settlement_id; a line not settled leaves all three empty")
        settled = ""
    else:
        if not cells["settled_on"]:
            raise refuse("settled_on", "is empty; a settled line gives the date it was settled")
        settled = day("settled_on")
        if settled < created:
            raise refuse("settled_on", f"{settled} is before the line was created on {created}")
    return SettlementLine(
        id=record_id("settlementline", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        type=kind,
        entity_id=cells["entity_id"],
        order_id=cells["order_id"],
        created_on=created,
        amount=figures["amount"],
        fee=figures["fee"],
        tax=figures["tax"],
        debit=figures["debit"],
        credit=figures["credit"],
        settlement_id=settlement_id,
        settlement_utr=cells["settlement_utr"],
        settled_on=settled,
        source=row.source,
    )
