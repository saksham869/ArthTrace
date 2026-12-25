"""A company's approved payments in a layout a CA has mapped (kernel/maps.py), such as the payment run an ERP or a
treasury system exports, read into the same approved payments as ArthTrace's template (approved_payments.py),
with the same checks.

A map of kind company.approved_payments names the column for each of payment_id, beneficiary,
beneficiary_account, beneficiary_bank_code, amount, pay_from, approved_by and approved_on; and for batch_id,
source_account, pay_until, prepared_by and currency where the file prints them. Where the file prints no
currency, the map gives the one currency every payment is in; a map gives one or the other, never both. A
file with one date for each payment, such as a value date, maps it to pay_from, and each payment's window
is that one day. A file that names no preparer, or no account the payments are paid from, cannot show who
prepared a payment or where it should come from: those checks (E24, E32) are not made for its payments, and
a tried map says so. An approved payment list has no order, no balance marks and no sides or types.

A list in PDF has a PDF map ("form": "pdf"), which may let the beneficiary's name wrap onto the lines
below it; no other field's column may wrap. A payment in a PDF is cited by its page and its line.

The raw rows keep every cell under the file's own titles, exactly as printed. The map reads each value when
the rows become approved payments, and a refusal names the file's own column.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation, StatementMap
from arth_engine.workflow import MapSummary

from ..model import ApprovedPayment
from . import approved_payments

KIND = approved_payments.KIND
REQUIRED = ("payment_id", "beneficiary", "beneficiary_account", "beneficiary_bank_code", "amount", "pay_from",
            "approved_by", "approved_on")  # fmt: skip
OPTIONAL = ("batch_id", "source_account", "pay_until", "prepared_by", "currency")
FIELDS = (
    "payment_id, beneficiary, beneficiary_account, beneficiary_bank_code, amount, pay_from, approved_by and "
    "approved_on; batch_id, source_account, pay_until, prepared_by and currency where the file prints them"
)
WRAPPING = ("beneficiary",)  # the one field a PDF map may let wrap onto the lines below
DATES = ("pay_from", "pay_until", "approved_on")


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read a list of approved payments, or "" when it can."""
    definition = statement_map.definition
    named = set(definition["columns"])
    unknown = named - set(REQUIRED + OPTIONAL)
    if unknown:
        return f"an approved payment list has no field {', '.join(sorted(unknown))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in named]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    if definition["order"]:
        return "order is for a statement whose lines follow one another; an approved payment list has none"
    if definition["balance_marks"] or definition["sides"]:
        return "balance_marks and sides are for bank statements; an approved payment map has neither"
    if definition.get("types") or definition.get("tax_sign"):
        return "types and tax_sign are for reports with rows of different kinds; an approved payment map has neither"
    if "currency" in named and definition["currency"]:
        return "the map gives a currency and a currency column; give the column, or the one currency when the file prints none"
    if "currency" not in named and not definition["currency"]:
        return "the map needs the payments' currency: a currency column, or the one currency they are all in"
    wraps = definition.get("wraps", [])
    held = sorted(field for field, title in definition["columns"].items() if title in wraps and field not in WRAPPING)
    if held:
        return f"only the beneficiary may wrap onto the lines below; {', '.join(held)} may not"
    return ""


class MappedApprovedPayments:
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
        """Every payment row exactly as printed, under the file's own titles, with its row (and a PDF's page)."""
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
            said = "the list has no payments under its header"
            raise RowError(name, table.header_row, None, said, page=table.header_page)
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[ApprovedPayment]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        columns = {field: rows[0].cells[index][0] for field, index in at.items()} if rows else {}
        if "currency" not in at:
            columns["currency"] = "currency (the map's)"
        given = tuple(at) + ("currency",)
        return approved_payments.payments_of(
            rows, name, lambda row, sequence: self._payment(row, name, sequence, at, columns, given), columns
        )

    def _payment(self, row: RawRow, name: str, sequence: int, at: dict[str, int], columns: dict[str, str],
                 given: tuple[str, ...]) -> ApprovedPayment:  # fmt: skip
        definition = self.statement_map.definition
        cells = [value.strip() for _, value in row.cells]

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""  # approved_payments.approved refuses an empty value at its column
            try:
                value = reader(text)
            except ValueError as exc:
                raise RowError(name, row.source.row, columns[field], str(exc), page=row.source.page) from exc
            return value if isinstance(value, str) else format(value, "f")

        values = {field: maps.one_line(cell(field)) for field in at}
        for field in DATES:
            if field in at:
                values[field] = read(field, lambda text: maps.read_date(text, definition["dates"]))
        values["amount"] = read("amount", lambda text: maps.read_number(text, definition["numbers"]))
        values["currency"] = cell("currency") if "currency" in at else definition["currency"]
        return approved_payments.approved(row, name, sequence, values, columns, given)


def summary(payments: list[ApprovedPayment]) -> MapSummary:
    """What a map read from a list, in the file's order: each payment, their total, the days they are to be paid on,
    and whether the file names who prepared each payment and the account it is paid from."""
    ordered = sorted(payments, key=lambda payment: (payment.source.page or 0, payment.source.row))
    currency = ordered[0].amount.currency
    total = sum((payment.amount.amount for payment in ordered), Decimal("0.00"))
    first, last = min(payment.pay_from for payment in ordered), max(payment.pay_until for payment in ordered)
    preparers = all(payment.prepared_by for payment in ordered)
    sources = all(payment.source_account for payment in ordered)
    missing = [(words, check) for words, check, given in (
        ("who prepared each payment", "a payment approved by its preparer (E24)", preparers),
        ("the account each is paid from", "a payment from another account (E32)", sources)) if not given]  # fmt: skip
    said = f"{len(ordered)} approved payments for {total} {currency}, to be paid from {first} to {last}"
    if missing:
        said += ("; the file does not name " + " or ".join(words for words, _ in missing)
                 + ", so a run cannot check for " + " or ".join(check for _, check in missing))
    else:
        said += "; each names who prepared it and the account it is paid from"

    def text(payment: ApprovedPayment) -> str:
        where = maps.at(payment.source.page, payment.source.row)
        window = payment.pay_from if payment.pay_from == payment.pay_until else f"{payment.pay_from} to {payment.pay_until}"
        money = f"{payment.amount.amount} {payment.amount.currency}"
        return f"{where} {payment.payment_id:<14} {money:<18} to {payment.account} at {payment.bank_code}  {window}  {payment.beneficiary}"

    return MapSummary(
        lines=tuple(
            {"page": payment.source.page, "row": payment.source.row, "payment_id": payment.payment_id,
             "beneficiary": payment.beneficiary, "account": payment.account, "bank_code": payment.bank_code,
             "source_account": payment.source_account, "amount": str(payment.amount.amount),
             "currency": payment.amount.currency, "pay_from": payment.pay_from, "pay_until": payment.pay_until,
             "prepared_by": payment.prepared_by, "approved_by": payment.approved_by,
             "approved_on": payment.approved_on}
            for payment in ordered
        ),
        text=tuple(text(payment) for payment in ordered),
        facts={"currency": currency, "approved_total": str(total), "window_first": first, "window_last": last,
               "names_preparer": preparers, "names_source_account": sources},
        said=said,
    )  # fmt: skip
