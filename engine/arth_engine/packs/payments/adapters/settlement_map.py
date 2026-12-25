"""A payment gateway's own settlement report in a layout a CA has mapped (kernel/maps.py), such as a gateway
dashboard's settlement or transaction export, read into the same lines as ArthTrace's settlement report
template (settlement_report.py), with the same checks.

A map of kind gateway.settlement_report names the column for each of entity_id, created_on, amount, fee,
settlement_id and settled_on; for what each line gave its settlement or took from it, a debit and a credit
column, or one net column; and for type, order_id, tax, settlement_utr and currency where the file prints
them. Where the file prints no currency, the map gives the one currency every line is in; a map gives one or
the other, never both.

A type column's markers mean payment, refund, chargeback or adjustment, as the map's types give them, such
as {"Sale": "payment", "Refund": "refund", "Dispute": "chargeback"}; a marker the map does not name is
refused at its row, so no line is read as a payment it may not be. A file with no type column lists only
payments: every line reads as a payment, and its map has no types.

A net column gives what a line gave its settlement, written below zero for what a line took, as a refund
does: a net of 976.40 is a credit and one of -799.00 a debit. Amounts, fees and taxes are written as zero or
more, as in the template, so a file that writes a refund's amount below zero is refused at its row. The fee
is always mapped, since every line is checked against its amount, fee and tax (SETTLEMENT-LINES); a
gateway whose fee already includes its tax maps no tax column, and the tax then reads as zero. A line not
settled yet leaves its settlement id, UTR and date empty. A settlement report has no order, no balance marks
and no sides, and none of its fields wraps onto the lines below.

The raw rows keep every cell under the file's own titles, exactly as printed. The map reads each value when
the rows become lines, and a refusal names the file's own column.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation, StatementMap
from arth_engine.workflow import MapSummary

from ..model import PAYMENT, TYPES, SettlementLine
from . import settlement_report

KIND = settlement_report.KIND
REQUIRED = ("entity_id", "created_on", "amount", "fee", "settlement_id", "settled_on")
TWO = ("debit", "credit")  # what a line took from its settlement and what it gave it, in two columns
ONE = ("net",)  # or in one column, below zero for what it took
OPTIONAL = ("type", "order_id", "tax", "settlement_utr", "currency")
FIELDS = (
    "entity_id, created_on, amount, fee, settlement_id and settled_on; a debit and a credit column, or one net "
    "column; type, order_id, tax, settlement_utr and currency where the file prints them"
)
TEXTS = ("entity_id", "order_id", "settlement_id", "settlement_utr")
NUMBERS = ("amount", "fee", "tax", "debit", "credit")


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read a gateway's settlement report, or "" when it can."""
    definition = statement_map.definition
    named = set(definition["columns"])
    unknown = named - set(REQUIRED + TWO + ONE + OPTIONAL)
    if unknown:
        return f"a settlement report has no field {', '.join(sorted(unknown))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in named]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    two = [field for field in TWO if field in named]
    if "net" in named and two:
        return (f"the map names a net column and a {' and a '.join(two)} column; name a debit and a credit column, or "
                "one net column")  # fmt: skip
    if "net" not in named and len(two) < 2:
        return ("the map needs what each line gave its settlement or took from it: a debit and a credit column, or one "
                "net column")  # fmt: skip
    types = definition.get("types", {})
    if "type" in named and (not types or not set(types.values()) <= set(TYPES) or PAYMENT not in types.values()):
        return ("types must say what each marker in the type column means, payment, refund, chargeback or adjustment, "
                'with at least one meaning payment, such as {"Sale": "payment", "Refund": "refund"}')  # fmt: skip
    if "type" not in named and types:
        return "types are for a type column, and the map has none: a report without one lists only payments"
    if definition["order"]:
        return "order is for a statement whose lines follow one another; a settlement report map has none"
    if definition["balance_marks"] or definition["sides"]:
        return "balance_marks and sides are for bank statements; a settlement report map has neither"
    if definition.get("tax_sign"):
        return "tax_sign is for a dividend report; a settlement report map has none"
    if "currency" in named and definition["currency"]:
        return "the map gives a currency and a currency column; give the column, or the one currency when the file prints none"
    if "currency" not in named and not definition["currency"]:
        return "the map needs the lines' currency: a currency column, or the one currency they are all in"
    if definition.get("wraps"):
        return "none of a settlement report's fields wraps onto the lines below; its map has no wraps"
    return ""


class MappedSettlementReport:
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
            said = "the report has no lines under its header"
            raise RowError(name, table.header_row, None, said, page=table.header_page)
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[SettlementLine]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        columns = {field: rows[0].cells[index][0] for field, index in at.items()} if rows else {}
        if "net" in columns:
            columns["debit"] = columns["credit"] = columns["net"]  # a debit or a credit read from the net is refused there
        if "currency" not in at:
            columns["currency"] = "currency (the map's)"
        return settlement_report.lines_of(rows, name, lambda row, sequence: self._line(row, name, sequence, at, columns),
                                          columns)  # fmt: skip

    def _line(self, row: RawRow, name: str, sequence: int, at: dict[str, int], columns: dict[str, str]) -> SettlementLine:
        definition = self.statement_map.definition
        cells = [value.strip() for _, value in row.cells]

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def refuse(field: str, message: str) -> RowError:
            return RowError(name, row.source.row, columns[field], message, page=row.source.page)

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""  # settlement_report.line reads an empty number as zero and refuses an empty date
            try:
                value = reader(text)
            except ValueError as exc:
                raise refuse(field, str(exc)) from exc
            return value if isinstance(value, str) else format(value, "f")

        values = {field: maps.one_line(cell(field)) for field in TEXTS}
        for field in ("created_on", "settled_on"):
            values[field] = read(field, lambda text: maps.read_date(text, definition["dates"]))
        for field in NUMBERS:
            values[field] = read(field, lambda text: maps.read_number(text, definition["numbers"]))
        if "net" in at:
            net = Decimal(read("net", lambda text: maps.read_number(text, definition["numbers"])) or "0")
            values["credit"], values["debit"] = (format(net, "f"), "0") if net >= 0 else ("0", format(-net, "f"))
        values["currency"] = cell("currency") if "currency" in at else definition["currency"]
        if "type" in at:
            types = {marker.casefold(): meaning for marker, meaning in definition["types"].items()}
            meaning = types.get(cell("type").casefold())
            if meaning is None:
                markers = ", ".join(definition["types"])
                raise refuse("type", f"{cell('type')!r} is not one of the map's types ({markers}); a map says what each "
                                     "type means: payment, refund, chargeback or adjustment")  # fmt: skip
            values["type"] = meaning
        else:
            values["type"] = PAYMENT  # a report with no type column lists only payments
        return settlement_report.line(row, name, sequence, values, columns)


def summary(lines: list[SettlementLine]) -> MapSummary:
    """What a map read from a report, in the file's order: each line, the lines of each type, the settlements they
    were paid out in and how many give a UTR to pair with the bank by, and the lines not settled yet."""
    ordered = sorted(lines, key=lambda line: (line.source.page or 0, line.source.row))
    currency = ordered[0].amount.currency
    of_type = {kind: [line for line in ordered if line.type == kind] for kind in TYPES}
    settlements: dict[str, list[SettlementLine]] = {}
    for line in ordered:
        if line.settlement_id:
            settlements.setdefault(line.settlement_id, []).append(line)
    with_utr = sum(1 for chosen in settlements.values() if any(line.settlement_utr for line in chosen))
    settled_net = sum((line.net for chosen in settlements.values() for line in chosen), Decimal("0.00"))
    waiting = [line for line in ordered if not line.settlement_id]

    def total(chosen: list[SettlementLine]) -> Decimal:
        return sum((line.amount.amount for line in chosen), Decimal("0.00"))

    parts = [f"{len(chosen)} {kind}{'' if len(chosen) == 1 else 's'} for {total(chosen)}"
             for kind, chosen in of_type.items() if chosen]  # fmt: skip
    said = (f"{len(ordered)} lines in {currency}: {', '.join(parts)}; {len(settlements)} "
            f"settlement{'' if len(settlements) == 1 else 's'} paying {settled_net} net")  # fmt: skip
    if waiting:
        said += f", and {len(waiting)} {'line' if len(waiting) == 1 else 'lines'} not settled yet"
    if with_utr < len(settlements):
        missing = len(settlements) - with_utr
        said += (f"; {missing} of the settlements {'gives' if missing == 1 else 'give'} no UTR, so "
                 f"{'it pairs' if missing == 1 else 'they pair'} with the bank by amount and date")  # fmt: skip

    def text(line: SettlementLine) -> str:
        where, money = maps.at(line.source.page, line.source.row), f"{line.amount.amount} {line.amount.currency}"
        paid = f"{line.settlement_id} on {line.settled_on}" if line.settlement_id else "(not settled)"
        return f"{where} {line.created_on}  {line.type:<10} {money:<16} net {line.net:<10} {line.entity_id}  {paid}"

    return MapSummary(
        lines=tuple(
            {"page": line.source.page, "row": line.source.row, "type": line.type, "entity_id": line.entity_id,
             "order_id": line.order_id, "created_on": line.created_on, "amount": str(line.amount.amount),
             "fee": str(line.fee.amount), "tax": str(line.tax.amount), "net": str(line.net),
             "currency": line.amount.currency, "settlement_id": line.settlement_id,
             "settlement_utr": line.settlement_utr, "settled_on": line.settled_on}
            for line in ordered
        ),
        text=tuple(text(line) for line in ordered),
        facts={"currency": currency, "settlements": len(settlements), "with_utr": with_utr,
               "settled_net": str(settled_net),
               "not_settled": {"count": len(waiting), "amount": str(total(waiting))},
               **{kind: {"count": len(chosen), "amount": str(total(chosen))} for kind, chosen in of_type.items()}},
        said=said,
    )  # fmt: skip
