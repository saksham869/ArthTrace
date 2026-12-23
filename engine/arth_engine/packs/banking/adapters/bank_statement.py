"""ArthTrace's bank statement: a template, one row per line of the account, oldest first, as a CSV file
or an Excel workbook (kernel/templates.py).

    date,value_date,narration,reference,currency,debit,credit,balance

It is ArthTrace's own template, for a statement exported from a bank or retyped from one; adapters
for real banks' statements come with consented files. Columns are matched by name, every row is kept
as written, and any other set of columns is refused. Dates are YYYY-MM-DD (value_date may be empty);
in a workbook, a date cell reads that way whatever date format Excel shows it in. Amounts are plain
decimals in the account's currency: debit is money out, credit is money in, at most one of them on a
line, and balance is the balance after the line, below zero for an overdraft. An empty debit or
credit is zero.

Two more columns may say whom the statement is for: account_holder, the holder's name, and
account_number, its digits, with any digit the bank hides written X or *. One statement is one
account, so every line that fills one fills it alike. They are read only for the holder check
(holder(), kernel/holders.py): the raw rows leave them out, and a run keeps their place, never their
value.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import money, templates
from arth_engine.kernel.holders import ACCOUNT, HIDDEN, NAME, HolderMark, name_words, normalised_id
from arth_engine.kernel.ids import record_id
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow, SourceLocation

from ..model import BankLine

KIND = "bank.statement"
LAYOUT = "arthtrace.bank_statement_csv/v1"
XLSX_LAYOUT = "arthtrace.bank_statement_xlsx/v1"
XLS_LAYOUT = "arthtrace.bank_statement_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = ("date", "value_date", "narration", "reference", "currency", "debit", "credit", "balance")
HOLDER = ("account_holder", "account_number")  # optional; read only for the holder check, never kept
ISSUER = "bank"  # the template does not name the bank, so its accounts compare only with each other
_ACCOUNT = re.compile(r"[0-9Xx*]+")

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY = re.compile(r"[A-Z]{3}")


def _template(blob: bytes) -> templates.Template | None:
    try:
        return templates.read(blob)
    except templates.Unreadable:
        return None


class BankStatementTemplate:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        template = _template(blob)
        if template is None or template.differs(COLUMNS, HOLDER):
            return None
        return LAYOUTS[template.form]

    def explain(self, blob: bytes) -> str:
        try:
            template = templates.read(blob)
        except templates.Unreadable as exc:
            return f"layout {LAYOUT}, {XLSX_LAYOUT} or {XLS_LAYOUT}: {exc}"
        return f"layout {LAYOUTS[template.form]}; {template.differs(COLUMNS, HOLDER) or 'it matches'}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its row number, less the holder's columns. Rows with nothing in
        them are skipped."""
        template = templates.read(blob)
        rows = [
            RawRow(
                id=record_id("raw", document_sha256, None, number),
                kind=KIND,
                source=SourceLocation(document_sha256, None, number),
                cells=tuple((column, value) for column, value in zip(template.header, cells) if column not in HOLDER),
            )
            for number, cells in template.records(name)
        ]
        if not rows:
            raise RowError(name, 1, None, "the statement has no lines")
        return rows

    def holder(self, blob: bytes, layout: str, document_sha256: str, name: str) -> tuple[HolderMark, ...]:
        """account_holder and account_number, each from the first line that fills it. A line that fills
        one differently is refused, by its row and column alone."""
        template = templates.read(blob)
        given = {column: template.header.index(column) for column in HOLDER if column in template.header}
        first: dict[str, tuple[str, int]] = {}
        for line, cells in template.records(name):
            for column, index in given.items():
                value = cells[index].strip()
                if not value:
                    continue
                if column == "account_number" and not _ACCOUNT.fullmatch(value.replace(" ", "")):
                    said = "is not an account number: digits, with any hidden digit written X or *"
                    raise RowError(name, line, column, said)
                same = name_words if column == "account_holder" else _account
                if column in first and same(first[column][0]) != same(value):
                    raise RowError(name, line, column, f"differs from row {first[column][1]}: one statement is one account")
                first.setdefault(column, (value, line))
        marks = []
        if "account_holder" in first:
            value, line = first["account_holder"]
            marks.append(HolderMark(NAME, "", "account_holder", SourceLocation(document_sha256, None, line), value))
        if "account_number" in first:
            value, line = first["account_number"]
            account = _account(value)
            source = SourceLocation(document_sha256, None, line)
            marks.append(HolderMark(ACCOUNT, ISSUER, "account_number", source, account, masked=HIDDEN in account))
        return tuple(marks)

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[BankLine]:
        same = {column: column for column in COLUMNS}
        lines = [
            line(row, name, sequence, {column: value.strip() for column, value in row.cells}, same)
            for sequence, row in enumerate(rows, start=1)
        ]
        currencies = sorted({item.balance.currency for item in lines})
        if len(currencies) > 1:
            said = f"one account has one currency, not {', '.join(currencies)}"
            raise RowError(name, rows[0].source.row, "currency", said)
        return lines


def _account(value: str) -> str:
    """An account number as compared: its digits, with each hidden one as HIDDEN."""
    return normalised_id("".join(HIDDEN if char in "Xx*" else char for char in value))


def line(row: RawRow, name: str, sequence: int, cells: dict[str, str], columns: dict[str, str]) -> BankLine:
    """A bank line, checked, from the template's fields as text: dates YYYY-MM-DD, amounts plain decimals.
    columns names the file's own column for each field, so a refusal points at what the file prints: the
    template's names here, a bank's own titles for a mapped statement (bank_map.py)."""

    def refuse(column: str, message: str) -> RowError:
        return RowError(name, row.source.row, columns.get(column, column), message, page=row.source.page)

    def day(column: str, *, optional: bool = False) -> str:
        text = cells[column]
        if optional and not text:
            return ""
        if not _DATE.fullmatch(text):
            raise refuse(column, f"{text!r} is not a YYYY-MM-DD date")
        try:
            date.fromisoformat(text)
        except ValueError as exc:
            raise refuse(column, f"{text!r} is not a real date") from exc
        return text

    def amount(column: str, currency: str, *, signed: bool = False) -> Money:
        text = cells[column] or "0"
        try:
            value = money.parse_decimal(text)
        except money.NotExact as exc:
            raise refuse(column, str(exc)) from exc
        if value < 0 and not signed:
            raise refuse(column, f"{text!r} is below zero; a debit and a credit are both written as positive amounts")
        return Money(value.quantize(Decimal("0.01")) if value.as_tuple().exponent >= -2 else value, currency)

    currency = cells["currency"].upper()
    if not _CURRENCY.fullmatch(currency):
        raise refuse("currency", f"{cells['currency']!r} is not a three-letter currency code")
    debit, credit = amount("debit", currency), amount("credit", currency)
    if debit.amount and credit.amount:
        raise refuse("credit", "a line has a debit or a credit, not both")
    if not cells["narration"]:
        raise refuse("narration", "is empty")
    return BankLine(
        id=record_id("bankline", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        posted=day("date"),
        value_date=day("value_date", optional=True),
        narration=cells["narration"],
        reference=cells["reference"],
        credit=credit,
        debit=debit,
        balance=amount("balance", currency, signed=True),
        source=row.source,
    )
