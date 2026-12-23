"""A bank statement in a layout a CA has mapped (kernel/maps.py), read into the same bank lines as
ArthTrace's template (bank_statement.py), with the same checks.

A map of kind bank.statement names these fields: date, narration and balance always; value_date and
reference when the bank prints them; and the amounts either as two columns, debit (money out) and
credit (money in), or as one amount column and a side column, whose markers the map's sides give,
such as {"DR": "debit", "CR": "credit"}. The account's currency is the map's. balance_marks, such as
{"Cr": "plus", "Dr": "minus"}, read a balance printed 1,20,000.00 Cr; a balance printed without a
mark keeps its own sign.

A PDF statement's map ("form": "pdf") may let the narration and reference wrap onto the lines below
them, as banks print a long description; no other field's column may wrap. A line of a PDF is cited
by its page and its line on the page.

The raw rows keep every cell under the file's own titles, exactly as printed, a wrapped value with
its line breaks. The map reads each value when the rows become bank lines, the narration and the
reference as one line, and a refusal names the file's own column.
"""
from __future__ import annotations

from collections.abc import Callable

from arth_engine.errors import RowError
from arth_engine.kernel import balance, maps
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation, StatementMap
from arth_engine.workflow import MapSummary

from ..model import BankLine
from . import bank_statement

KIND = bank_statement.KIND
REQUIRED = ("date", "narration", "balance")
OPTIONAL = ("value_date", "reference")
TWO_COLUMNS = ("debit", "credit")
ONE_COLUMN = ("amount", "side")
FIELDS = (
    "date, narration and balance; value_date and reference where the bank prints them; and debit and credit, "
    "or amount and side"
)
WRAPPING = ("narration", "reference")  # the fields a PDF map may let wrap onto the lines below


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read bank statements, or "" when it can."""
    definition = statement_map.definition
    if not definition["currency"]:
        return "a bank statement map gives the account's currency, such as INR"
    if definition["order"] not in maps.ORDERS:
        return f"a bank statement map says which line comes first: order is {' or '.join(maps.ORDERS)}"
    fields = set(definition["columns"])
    known = set(REQUIRED + OPTIONAL + TWO_COLUMNS + ONE_COLUMN)
    if fields - known:
        return f"a bank statement has no field {', '.join(sorted(fields - known))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in fields]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    two, one = fields & set(TWO_COLUMNS), fields & set(ONE_COLUMN)
    if two and one:
        return "the map names the amounts twice: give debit and credit columns, or an amount and a side column"
    if one and one != set(ONE_COLUMN):
        return "an amount column needs a side column that says debit or credit, and a side column an amount"
    if not one and two != set(TWO_COLUMNS):
        return "the map needs both a debit and a credit column, or an amount and a side column"
    sides = definition["sides"]
    if one and (set(sides.values()) != {"debit", "credit"}):
        return 'sides must say which markers mean debit and which credit, such as {"DR": "debit", "CR": "credit"}'
    if not one and sides:
        return "sides are for a side column, and the map has none"
    wraps = definition.get("wraps", [])
    held = sorted(field for field, title in definition["columns"].items() if title in wraps and field not in WRAPPING)
    if held:
        return f"only the narration and the reference may wrap onto the lines below; {', '.join(held)} may not"
    return ""


class MappedBankStatement:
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
        """Every line exactly as printed, under the file's own titles, with its row number (and a PDF's page)."""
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
            said = "the statement has no lines under its header"
            raise RowError(name, table.header_row, None, said, page=table.header_page)
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[BankLine]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        newest_first = definition["order"] == "newest first"
        return [
            self._line(row, name, len(rows) - index if newest_first else index + 1, at)
            for index, row in enumerate(rows)
        ]

    def _line(self, row: RawRow, name: str, sequence: int, at: dict[str, int]) -> BankLine:
        definition = self.statement_map.definition
        titles = [title for title, _ in row.cells]
        cells = [value.strip() for _, value in row.cells]
        columns = {field: titles[index] for field, index in at.items()}
        if "amount" in at:  # the line's one amount counts as its debit or its credit
            columns.update(debit=columns["amount"], credit=columns["amount"])
        columns["currency"] = "currency (the map's)"

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def refuse(field: str, message: str) -> RowError:
            return RowError(name, row.source.row, columns[field], message, page=row.source.page)

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""
            try:
                value = reader(text)
            except ValueError as exc:
                raise refuse(field, str(exc)) from exc
            return value if isinstance(value, str) else format(value, "f")

        if not cell("date"):
            raise refuse("date", "is empty: every line of a statement has its date")
        dates, numbers = definition["dates"], definition["numbers"]
        values = {
            "date": read("date", lambda text: maps.read_date(text, dates)),
            "value_date": read("value_date", lambda text: maps.read_date(text, dates)),
            "narration": maps.one_line(cell("narration")),
            "reference": maps.one_line(cell("reference")),
            "currency": definition["currency"],
            "balance": read("balance", lambda text: maps.read_marked(text, numbers, definition["balance_marks"])),
        }
        if "amount" in at:
            amount = read("amount", lambda text: maps.read_number(text, numbers))
            sides = {marker.casefold(): side for marker, side in definition["sides"].items()}
            side = sides.get(cell("side").casefold())
            if amount and side is None:
                markers = ", ".join(definition["sides"])
                raise refuse("side", f"{cell('side')!r} is not one of the map's sides ({markers})")
            values["debit"], values["credit"] = (amount, "") if side == "debit" else ("", amount)
        else:
            values["debit"] = read("debit", lambda text: maps.read_number(text, numbers))
            values["credit"] = read("credit", lambda text: maps.read_number(text, numbers))
        if not values["balance"]:
            raise refuse("balance", "is empty: every line of a statement prints the balance after it")
        return bank_statement.line(row, name, sequence, values, columns)


def summary(lines: list[BankLine]) -> MapSummary:
    """What a map read from a statement, oldest line first: each line, the balance before the first and
    after the last, and whether every balance follows from the one before (E3 in a run where it does not)."""
    ordered = sorted(lines, key=lambda line: line.sequence)
    first, last = ordered[0], ordered[-1]
    opening = first.balance.amount - first.credit.amount + first.debit.amount
    breaks = balance.breaks(ordered)
    currency = last.balance.currency
    follows = "every balance follows from the one before" if not breaks else f"{len(breaks)} balance(s) do not follow (E3)"

    def text(line: BankLine) -> str:
        amount = f"debit {line.debit.amount}" if line.debit.amount else f"credit {line.credit.amount}"
        where, after = maps.at(line.source.page, line.source.row), f"{line.balance.amount} {line.balance.currency}"
        return f"{where} {line.posted}  {amount:<18} balance {after}  {line.narration}"

    return MapSummary(
        lines=tuple(
            {"page": line.source.page, "row": line.source.row, "posted": line.posted, "narration": line.narration,
             "reference": line.reference, "debit": str(line.debit.amount), "credit": str(line.credit.amount),
             "balance": str(line.balance.amount), "currency": line.balance.currency}
            for line in ordered
        ),
        text=tuple(text(line) for line in ordered),
        facts={"balances_follow": not breaks, "breaks": len(breaks), "opening": str(opening),
               "closing": str(last.balance.amount), "currency": currency},
        said=f"Opening balance {opening} {currency}, closing balance {last.balance.amount} {currency}; {follows}",
    )
