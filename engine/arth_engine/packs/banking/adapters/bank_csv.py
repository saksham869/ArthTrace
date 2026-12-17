"""ArthTrace's bank statement: a CSV template, one row per line of the account, oldest first.

    date,value_date,narration,reference,currency,debit,credit,balance

It is ArthTrace's own template, for a statement exported from a bank or retyped from one; adapters
for real banks' statements come with consented files. Columns are matched by name, every row is kept
as written, and any other set of columns is refused. Dates are YYYY-MM-DD (value_date may be empty).
Amounts are plain decimals in the account's currency: debit is money out, credit is money in, at most
one of them on a line, and balance is the balance after the line, below zero for an overdraft.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import money
from arth_engine.kernel.ids import record_id
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow, SourceLocation

from ..model import BankLine

KIND = "bank.statement"
LAYOUT = "arthtrace.bank_statement_csv/v1"
COLUMNS = ("date", "value_date", "narration", "reference", "currency", "debit", "credit", "balance")

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY = re.compile(r"[A-Z]{3}")


def _decode(blob: bytes) -> str | None:
    try:
        return blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _header(blob: bytes) -> list[str] | None:
    text = _decode(blob)
    if text is None:
        return None
    try:
        first = next(csv.reader(io.StringIO(text, newline="")))
    except (StopIteration, csv.Error):
        return None
    return [name.strip().lower() for name in first]


class BankStatementCsv:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        header = _header(blob)
        if not header or len(set(header)) != len(header) or set(header) != set(COLUMNS):
            return None
        return LAYOUT

    def explain(self, blob: bytes) -> str:
        header = _header(blob)
        if header is None:
            return f"layout {LAYOUT}: not a UTF-8 CSV file"
        if not header or header == [""]:
            return f"layout {LAYOUT}: the file is empty"
        if len(set(header)) != len(header):
            return f"layout {LAYOUT}: a column name appears twice"
        missing = ", ".join(column for column in COLUMNS if column not in header) or "none"
        unexpected = ", ".join(sorted(set(header) - set(COLUMNS))) or "none"
        return f"layout {LAYOUT}; missing columns: {missing}; unexpected columns: {unexpected}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its line number. Blank lines are skipped."""
        text = _decode(blob)
        assert text is not None
        reader = csv.reader(io.StringIO(text, newline=""))
        header = [column.strip().lower() for column in next(reader)]
        rows: list[RawRow] = []
        for cells in reader:
            line = reader.line_num
            if not cells or all(not value.strip() for value in cells):
                continue
            if len(cells) != len(header):
                raise RowError(name, line, None, f"has {len(cells)} cells but the header has {len(header)}")
            rows.append(
                RawRow(
                    id=record_id("raw", document_sha256, None, line),
                    kind=KIND,
                    source=SourceLocation(document_sha256, None, line),
                    cells=tuple(zip(header, cells)),
                )
            )
        if not rows:
            raise RowError(name, 1, None, "the statement has no lines")
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[BankLine]:
        lines = [_line(row, name, sequence) for sequence, row in enumerate(rows, start=1)]
        currencies = sorted({line.balance.currency for line in lines})
        if len(currencies) > 1:
            said = f"one account has one currency, not {', '.join(currencies)}"
            raise RowError(name, rows[0].source.row, "currency", said)
        return lines


def _line(row: RawRow, name: str, sequence: int) -> BankLine:
    cells = {column: value.strip() for column, value in row.cells}

    def refuse(column: str, message: str) -> RowError:
        return RowError(name, row.source.row, column, message)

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
        id=record_id("bankline", row.source.document_sha256, None, row.source.row),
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
