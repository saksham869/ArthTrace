"""Form 26AS's lines of tax deducted in a download's own layout, as a CA has mapped it (kernel/maps.py), read into the
same lines as ArthTrace's template (lines.py), with the same checks.

TRACES offers Form 26AS as a PDF, an Excel workbook, a text file or a web page, and the department publishes no
layout for them, so ArthTrace ships none: a firm's CA maps a download whose rows each name the deductor once, on a
real file, and every case after reads by that map. A map of kind tax.tds_lines names the column for each of
deductor, tan, section, transaction_date, amount_paid and tax_deducted, and for booking_status, booking_date,
tds_deposited and remarks where the file prints them. Form 26AS gives rupees, so the map gives INR as its currency,
or none. A list of lines has no order, no balance marks, no sides and no markers: the status of booking is F, U, P or
O as printed. On a PDF, only the deductor's name and the remarks may wrap onto the lines below.

The raw rows keep every cell under the file's own titles, exactly as printed. The map reads each value when the rows
become lines, and a refusal names the file's own column.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation, StatementMap
from arth_engine.workflow import MapSummary

from ..model import DIVIDEND, INTEREST, TdsLine
from . import lines

KIND = lines.KIND
REQUIRED = ("deductor", "tan", "section", "transaction_date", "amount_paid", "tax_deducted")
OPTIONAL = ("booking_status", "booking_date", "tds_deposited", "remarks")
FIELDS = (
    "deductor, tan, section, transaction_date, amount_paid and tax_deducted; booking_status, booking_date, tds_deposited "
    "and remarks where the file prints them"
)
TEXTS = ("deductor", "tan", "section", "booking_status", "remarks")
DATES = ("transaction_date", "booking_date")
NUMBERS = ("amount_paid", "tax_deducted", "tds_deposited")
WRAPPING = ("deductor", "remarks")


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read Form 26AS's lines of tax deducted, or "" when it can."""
    definition = statement_map.definition
    named = set(definition["columns"])
    unknown = named - set(REQUIRED + OPTIONAL)
    if unknown:
        return f"a line of tax deducted has no field {', '.join(sorted(unknown))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in named]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    if definition["order"]:
        return "order is for a statement whose lines follow one another; a map of tax deducted has none"
    if definition["balance_marks"] or definition["sides"]:
        return "balance_marks and sides are for bank statements; a map of tax deducted has neither"
    if definition.get("types"):
        return "types are for a column of markers; the status of booking is F, U, P or O as Form 26AS prints it"
    if definition.get("tax_sign"):
        return "tax_sign is for a dividend report; a map of tax deducted has none"
    if definition["currency"] not in ("", lines.CURRENCY):
        return f"Form 26AS gives rupees: a map of tax deducted gives {lines.CURRENCY} as its currency, or none"
    wraps = definition.get("wraps", [])
    held = sorted(field for field, title in definition["columns"].items() if title in wraps and field not in WRAPPING)
    if held:
        return f"only the deductor's name and the remarks may wrap onto the lines below; {', '.join(held)} may not"
    return ""


class MappedTdsLines:
    kind = KIND

    def __init__(self, statement_map: StatementMap):
        self.statement_map = statement_map

    def detect(self, blob: bytes) -> str | None:
        try:
            maps.locate(blob, self.statement_map)
        except maps.NotThisLayout:
            return None
        return self.statement_map.layout

    def explain(self, blob: bytes) -> str:
        try:
            maps.locate(blob, self.statement_map)
        except maps.NotThisLayout as exc:
            return f"map {self.statement_map.id} v{self.statement_map.version}: {exc}"
        return f"map {self.statement_map.id} v{self.statement_map.version}: it fits"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every line exactly as printed, under the file's own titles, with its row (and a PDF's page)."""
        table = maps.locate(blob, self.statement_map)
        rows = [
            RawRow(
                id=record_id("raw", document_sha256, page, number),
                kind=KIND,
                source=SourceLocation(document_sha256, page, number),
                cells=tuple(zip(table.titles, cells)),
            )
            for page, number, cells in table.records(name)
        ]
        if not rows:
            raise RowError(name, table.header_row, None, "the file lists no lines of tax deducted under its header",
                           page=table.header_page)  # fmt: skip
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[TdsLine]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        columns = {field: rows[0].cells[index][0] for field, index in at.items()} if rows else {}
        return lines.lines_of(rows, lambda row, sequence: self._line(row, name, sequence, at, columns))

    def _line(self, row: RawRow, name: str, sequence: int, at: dict[str, int], columns: dict[str, str]) -> TdsLine:
        definition = self.statement_map.definition
        cells = [value.strip() for _, value in row.cells]

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""  # lines.line refuses an empty date or amount where one is needed, and keeps the rest empty
            try:
                value = reader(text)
            except ValueError as exc:
                raise RowError(name, row.source.row, columns[field], str(exc), page=row.source.page) from exc
            return value if isinstance(value, str) else format(value, "f")

        values = {field: maps.one_line(cell(field)) for field in TEXTS}
        for field in DATES:
            values[field] = read(field, lambda text: maps.read_date(text, definition["dates"]))
        for field in NUMBERS:
            values[field] = read(field, lambda text: maps.read_number(text, definition["numbers"]))
        return lines.line(row, name, sequence, values, columns)


def summary(found: list[TdsLine]) -> MapSummary:
    """What a map read from a download of Form 26AS, in the file's order: each line, how many deductors, the days the
    lines cover, what was paid and deducted, how many are interest or dividends, and how many are not marked final.
    How many lines it read is the tried map's own count, so the facts leave it out."""
    ordered = sorted(found, key=lambda item: (item.source.page or 0, item.source.row))
    paid = sum((item.amount_paid.amount for item in ordered), Decimal("0.00"))
    deducted = sum((item.tax_deducted.amount for item in ordered), Decimal("0.00"))
    tans = sorted({item.tan for item in ordered})
    days = sorted(item.paid_on for item in ordered)
    interest = sum(1 for item in ordered if item.kind == INTEREST)
    dividends = sum(1 for item in ordered if item.kind == DIVIDEND)
    others = len(ordered) - interest - dividends
    open_lines = [item for item in ordered if item.status and not item.final]

    def count(number: int, one: str, many: str) -> str:
        return f"{number} {one if number == 1 else many}"

    said = (f"{count(len(ordered), 'line', 'lines')} of tax deducted by {count(len(tans), 'deductor', 'deductors')} from "
            f"{days[0]} to {days[-1]}: {paid} paid or credited and {deducted} deducted, in rupees; "
            f"{interest} of interest, {count(dividends, 'of a dividend', 'of dividends')} and "
            f"{count(others, 'of another section', 'of other sections')}")  # fmt: skip
    if open_lines:
        said += f"; {count(len(open_lines), 'line is', 'lines are')} not marked final"

    def text(item: TdsLine) -> str:
        where = maps.at(item.source.page, item.source.row)
        status = f"  {item.status}" if item.status else ""
        return (f"{where} {item.paid_on}  {item.tan}  {item.section:<8} {item.amount_paid.amount:>14} "
                f"{item.tax_deducted.amount:>12} INR{status}  {item.deductor}")  # fmt: skip

    return MapSummary(
        lines=tuple(
            {"page": item.source.page, "row": item.source.row, "deductor": item.deductor, "tan": item.tan,
             "section": item.section, "kind": item.kind, "transaction_date": item.paid_on,
             "booking_status": item.status, "booking_date": item.booked_on,
             "amount_paid": str(item.amount_paid.amount), "tax_deducted": str(item.tax_deducted.amount),
             "tds_deposited": str(item.tds_deposited.amount) if item.tds_deposited is not None else "",
             "remarks": item.remarks}
            for item in ordered
        ),
        text=tuple(text(item) for item in ordered),
        facts={"deductors": len(tans), "interest": interest, "dividends": dividends,
               "others": others, "not_final": len(open_lines), "first": days[0], "last": days[-1],
               "amount_paid": str(paid), "tax_deducted": str(deducted)},
        said=said,
    )  # fmt: skip
