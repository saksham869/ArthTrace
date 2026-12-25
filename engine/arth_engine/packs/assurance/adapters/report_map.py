"""A bank's report of the payments it made in a layout a CA has mapped (kernel/maps.py), such as a bulk payment
status report or a corporate banking portal's download, read into the same lines as ArthTrace's bank payment
report template (payment_report.py), with the same checks.

A map of kind bank.payment_report names the column for each of beneficiary_account, beneficiary_bank_code,
amount and executed_on; and for payment_id, bank_reference, debit_account, beneficiary, status, reason and
currency where the file prints them. Where the file prints no currency, the map gives the one currency every
line is in; a map gives one or the other, never both.

A status column's markers mean paid, rejected or returned, as the map's types give them, such as
{"SUCCESS": "paid", "FAILED": "rejected", "RETURNED": "returned"}; a marker the map does not name is refused
at its row, so a line still in process is never read as paid or as not paid. A file with no status column
lists only payments the bank made: every line reads as paid, and its map has no types. A report that names
no account the payments came from cannot show it: that check (E32) is not made for its lines. A payment
report has no order, no balance marks and no sides.

A report in PDF has a PDF map ("form": "pdf"), which may let the beneficiary's name and the reason wrap onto
the lines below them; no other field's column may wrap. A line in a PDF is cited by its page and its line.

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

from ..model import PAID, STATUSES, BankPayment
from . import payment_report

KIND = payment_report.KIND
REQUIRED = ("beneficiary_account", "beneficiary_bank_code", "amount", "executed_on")
OPTIONAL = ("payment_id", "bank_reference", "debit_account", "beneficiary", "status", "reason", "currency")
FIELDS = (
    "beneficiary_account, beneficiary_bank_code, amount and executed_on; payment_id, bank_reference, debit_account, "
    "beneficiary, status, reason and currency where the file prints them"
)
WRAPPING = ("beneficiary", "reason")  # the fields a PDF map may let wrap onto the lines below


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read a bank's payment report, or "" when it can."""
    definition = statement_map.definition
    named = set(definition["columns"])
    unknown = named - set(REQUIRED + OPTIONAL)
    if unknown:
        return f"a payment report has no field {', '.join(sorted(unknown))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in named]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    types = definition.get("types", {})
    if "status" in named and (not types or not set(types.values()) <= set(STATUSES) or PAID not in types.values()):
        return ('types must say what each marker in the status column means, paid, rejected or returned, with at least '
                'one meaning paid, such as {"SUCCESS": "paid", "FAILED": "rejected", "RETURNED": "returned"}')  # fmt: skip
    if "status" not in named and types:
        return "types are for a status column, and the map has none: a report without one lists only payments made"
    if definition["order"]:
        return "order is for a statement whose lines follow one another; a payment report map has none"
    if definition["balance_marks"] or definition["sides"]:
        return "balance_marks and sides are for bank statements; a payment report map has neither"
    if definition.get("tax_sign"):
        return "tax_sign is for a dividend report; a payment report map has none"
    if "currency" in named and definition["currency"]:
        return "the map gives a currency and a currency column; give the column, or the one currency when the file prints none"
    if "currency" not in named and not definition["currency"]:
        return "the map needs the payments' currency: a currency column, or the one currency they are all in"
    wraps = definition.get("wraps", [])
    held = sorted(field for field, title in definition["columns"].items() if title in wraps and field not in WRAPPING)
    if held:
        return f"only the beneficiary and the reason may wrap onto the lines below; {', '.join(held)} may not"
    return ""


class MappedPaymentReport:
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
            said = "the report has no payments under its header"
            raise RowError(name, table.header_row, None, said, page=table.header_page)
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[BankPayment]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        columns = {field: rows[0].cells[index][0] for field, index in at.items()} if rows else {}
        if "currency" not in at:
            columns["currency"] = "currency (the map's)"
        given = tuple(at) + ("currency",)
        return payment_report.lines_of(
            rows, name, lambda row, sequence: self._line(row, name, sequence, at, columns, given), columns
        )

    def _line(self, row: RawRow, name: str, sequence: int, at: dict[str, int], columns: dict[str, str],
              given: tuple[str, ...]) -> BankPayment:  # fmt: skip
        definition = self.statement_map.definition
        cells = [value.strip() for _, value in row.cells]

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def refuse(field: str, message: str) -> RowError:
            return RowError(name, row.source.row, columns[field], message, page=row.source.page)

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""  # payment_report.bank_payment refuses an empty value at its column
            try:
                value = reader(text)
            except ValueError as exc:
                raise refuse(field, str(exc)) from exc
            return value if isinstance(value, str) else format(value, "f")

        values = {field: maps.one_line(cell(field)) for field in at}
        values["executed_on"] = read("executed_on", lambda text: maps.read_date(text, definition["dates"]))
        values["amount"] = read("amount", lambda text: maps.read_number(text, definition["numbers"]))
        values["currency"] = cell("currency") if "currency" in at else definition["currency"]
        if "status" in at:
            types = {marker.casefold(): meaning for marker, meaning in definition["types"].items()}
            meaning = types.get(cell("status").casefold())
            if meaning is None:
                markers = ", ".join(definition["types"])
                raise refuse("status", f"{cell('status')!r} is not one of the map's types ({markers}); a map says what "
                                       "each status means: paid, rejected or returned")  # fmt: skip
            values["status"] = meaning
        else:
            values["status"] = PAID  # a report with no status column lists only payments the bank made
        return payment_report.bank_payment(row, name, sequence, values, columns, given)


def summary(lines: list[BankPayment]) -> MapSummary:
    """What a map read from a report, in the file's order: each line, what the bank did with them, and how many give
    a payment id to pair by."""
    ordered = sorted(lines, key=lambda line: (line.source.page or 0, line.source.row))
    currency = ordered[0].amount.currency
    done = {status: [line for line in ordered if line.status == status] for status in STATUSES}
    with_id = sum(1 for line in ordered if line.payment_id)
    named = all(line.debit_account for line in ordered)
    parts = [f"{len(chosen)} {status} for {sum((line.amount.amount for line in chosen), Decimal('0.00'))}"
             for status, chosen in done.items() if chosen]  # fmt: skip
    said = f"{len(ordered)} lines in {currency}: {', '.join(parts)}; {with_id} give a payment id"
    if not named:
        said += ("; the report does not name the account each was paid from, so a run cannot check for a payment from "
                 "another account (E32)")  # fmt: skip

    def text(line: BankPayment) -> str:
        where, money = maps.at(line.source.page, line.source.row), f"{line.amount.amount} {line.amount.currency}"
        return f"{where} {line.executed_on}  {line.status:<8} {money:<18} to {line.account} at {line.bank_code}  {line.payment_id or '(no payment id)'}"

    return MapSummary(
        lines=tuple(
            {"page": line.source.page, "row": line.source.row, "executed_on": line.executed_on, "status": line.status,
             "amount": str(line.amount.amount), "currency": line.amount.currency, "account": line.account,
             "bank_code": line.bank_code, "debit_account": line.debit_account, "beneficiary": line.beneficiary,
             "payment_id": line.payment_id, "bank_reference": line.bank_reference, "reason": line.reason}
            for line in ordered
        ),
        text=tuple(text(line) for line in ordered),
        facts={"currency": currency, "with_payment_id": with_id, "names_debit_account": named,
               **{status: {"count": len(chosen), "amount": str(sum((line.amount.amount for line in chosen), Decimal("0.00")))}
                  for status, chosen in done.items()}},
        said=said,
    )  # fmt: skip
