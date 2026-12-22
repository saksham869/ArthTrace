"""Groww's "Statement of accounts of funds": a client's funds ledger, as a PDF.

The layout was read from a real statement its owner shared; testpack/ledger_samples.py writes a
made-up one in the same layout. A landscape page, or more: a title giving the statement's period, the
client's codes, then a table under a header printed over two lines:

    Transaction Date | Settlement Date | Exchange | Segment Type | Settlement Number | Bill Cheque No.
    | Transaction Type | Particulars/narration | Voucher No. | Credit(Rs.) | Debit(Rs.) | Closing Balance

Entries run newest first, so the last one printed is the oldest. A payment reference or a voucher
number too long for its column wraps onto the line below, and its pieces join without a space. Dates
read 01/04/2025; amounts read 1234.56, 1234.5 or 0, in rupees.

The client's codes, PAN and name, printed above the table as label and value pairs, are read only for
the holder check (holder(), kernel/holders.py), which keeps their places, never their values; the raw
rows leave the block out. A real statement's settlement numbers and bill references begin with the
client's code, and the entries keep them as printed.

An entry's kind comes from its segment type: GROWW_UPI is a deposit, GROWW_WITHDRAW a withdrawal and
STOCKS_SETTLEMENT a settlement bill. A segment type not seen yet is kept as "other", with its code,
for the CA to classify; it is never guessed.

Refused, with the page and line: a value that does not read as its column's (a date, an amount, a
code, a reference or a voucher number), a line in the table that is neither an entry nor the wrapped
end of one, an entry printed where the table's header is not, and a statement with no entries.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import pdf
from arth_engine.kernel.holders import ACCOUNT, NAME, TAX_ID, HolderMark
from arth_engine.kernel.ids import record_id
from arth_engine.kernel.money import Money
from arth_engine.model import RawRow, SourceLocation

from ..model import DEPOSIT, OTHER, SETTLEMENT, WITHDRAWAL, LedgerEntry

KIND = "broker.funds_ledger"
LAYOUT = "groww.funds_ledger_pdf/v1"
CURRENCY = "INR"
TITLE = re.compile(r"Statement of accounts of funds for the period dated from (\d{2}/\d{2}/\d{4}) to (\d{2}/\d{2}/\d{4})")
COLUMNS = (
    "Transaction Date", "Settlement Date", "Exchange", "Segment Type", "Settlement Number", "Bill Cheque No.",
    "Transaction Type", "Particulars/narration", "Voucher No.", "Credit(Rs.)", "Debit(Rs.)", "Closing Balance",
)  # fmt: skip
KEY = "Transaction Date"  # every entry fills it on its first line
WRAPS = ("Bill Cheque No.", "Voucher No.")  # the columns whose values wrap onto the next line
STATEMENT = "Statement"  # the raw row holding the title line, from which every entry takes the period
KINDS = {"GROWW_UPI": DEPOSIT, "GROWW_WITHDRAW": WITHDRAWAL, "STOCKS_SETTLEMENT": SETTLEMENT}
NOT_GIVEN = "N/A"
CLIENT = {  # each label printed above the table, and the holder mark its value gives
    "Unique Client Code:": (ACCOUNT, "groww.ucc"),
    "PAN:": (TAX_ID, "IN"),
    "Client Name:": (NAME, ""),
    "Back-office Client Code:": (ACCOUNT, "groww.back_office"),
}

_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_AMOUNT = re.compile(r"\d+(?:\.\d{1,2})?")
_BALANCE = re.compile(r"-?\d+(?:\.\d{1,2})?")
_CODE = re.compile(r"[A-Z][A-Z0-9_]*")
_TYPE = re.compile(r"[A-Za-z]+")
_EXCHANGE = re.compile(r"[A-Z]{2,4}")
_TOKEN = re.compile(r"[A-Za-z0-9_|-]+")
_VOUCHER = re.compile(r"[A-Z]+[0-9]+")
_PAISA = Decimal("0.01")


class GrowwFundsLedger:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        if not pdf.is_pdf(blob):
            return None
        try:
            text = pdf.read(blob)
        except pdf.PdfRefused:
            return None
        return LAYOUT if _problem(text) is None else None

    def explain(self, blob: bytes) -> str:
        if not pdf.is_pdf(blob):
            return f"layout {LAYOUT}: not a PDF file"
        try:
            return f"layout {LAYOUT}: {_problem(pdf.read(blob))}"
        except pdf.PdfRefused as exc:
            return f"layout {LAYOUT}: {exc}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """The title line, then every entry as printed, newest first, each with its page and the line it
        starts on. A wrapped value keeps its line break here, exactly as the statement prints it."""
        text = pdf.read(blob)
        title = text.pages[0].lines[0]
        found = _table(text)
        starts = {(row.page, row.line) for row in found.rows}
        for line in text.lines():  # an entry outside the table would be lost, so it stops the run
            segments = line.segments()
            if segments and _DATE.fullmatch(segments[0].text) and (line.page, line.number) not in starts:
                raise RowError(name, line.number, None, "an entry printed where the table's header is not", page=line.page)
        if not found.rows:
            raise RowError(name, title.number, None, "the statement lists no entries", page=title.page)

        def raw(page: int, line: int, cells: tuple[tuple[str, str], ...]) -> RawRow:
            source = SourceLocation(document_sha256, page, line)
            return RawRow(record_id("raw", document_sha256, page, line), KIND, source, cells)

        return [raw(title.page, title.number, ((STATEMENT, title.text),))] + [
            raw(row.page, row.line, row.cells) for row in found.rows
        ]

    def holder(self, blob: bytes, layout: str, document_sha256: str, name: str) -> tuple[HolderMark, ...]:
        """The client's codes, PAN and name: each label above the table, and the value printed after it on
        its line. A label printed without a value gives nothing."""
        marks: list[HolderMark] = []
        seen: set[str] = set()
        for line in pdf.read(blob).pages[0].lines[1:]:
            segments = [segment.text.strip() for segment in line.segments()]
            if segments and segments[0] == KEY.split()[0]:  # the table's header: the client's block is above it
                break
            for index, label in enumerate(segments):
                if label not in CLIENT or label in seen or index + 1 >= len(segments) or segments[index + 1] in CLIENT:
                    continue
                seen.add(label)
                kind, issuer = CLIENT[label]
                source = SourceLocation(document_sha256, line.page, line.number)
                marks.append(HolderMark(kind, issuer, label.rstrip(":"), source, segments[index + 1]))
        return tuple(marks)

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[LedgerEntry]:
        """Every entry, numbered oldest first, with the period from the title."""
        titles = [row for row in rows if row.cells[0][0] == STATEMENT]
        entries = [row for row in rows if row.cells[0][0] != STATEMENT]
        if len(titles) != 1:
            raise RowError(name, rows[0].source.row if rows else 1, None, "the statement's title is missing")
        period = _period(titles[0], name)
        return [_entry(row, name, period, len(entries) - index) for index, row in enumerate(entries)]


def _table(text: pdf.PdfText) -> pdf.Table:
    return pdf.table(text, COLUMNS, key=KEY, wraps=WRAPS)


def _problem(text: pdf.PdfText) -> str | None:
    """Why this is not the layout, or None if it is."""
    first = text.pages[0].lines[0].text if text.pages[0].lines else ""
    if not TITLE.fullmatch(first):
        return "the first line is not 'Statement of accounts of funds for the period dated from DD/MM/YYYY to DD/MM/YYYY'"
    if _table(text).columns is None:
        return f"no table with the columns {' | '.join(COLUMNS)}"
    return None


def _refuse(row: RawRow, name: str, column: str | None, message: str) -> RowError:
    return RowError(name, row.source.row, column, message, page=row.source.page)


def _iso(row: RawRow, name: str, column: str, text: str) -> str:
    found = _DATE.fullmatch(text)
    if found is None:
        raise _refuse(row, name, column, f"{text!r} is not a date like 01/04/2025")
    day, month, year = (int(part) for part in found.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError as exc:
        raise _refuse(row, name, column, f"{text!r} is not a real date") from exc


def _period(row: RawRow, name: str) -> tuple[str, str]:
    found = TITLE.fullmatch(row.cell(STATEMENT))
    if found is None:
        raise _refuse(row, name, None, "the title does not give the statement's period")
    start, end = (_iso(row, name, STATEMENT, part) for part in found.groups())
    if end < start:
        raise _refuse(row, name, None, f"the period ends on {found.group(2)}, before it starts")
    return start, end


def _entry(row: RawRow, name: str, period: tuple[str, str], sequence: int) -> LedgerEntry:
    cells = dict(row.cells)

    def text(column: str) -> str:
        value = cells[column].strip()
        if not value:
            raise _refuse(row, name, column, "is empty")
        return value

    def matching(column: str, pattern: re.Pattern[str], what: str, *, optional: bool = False) -> str:
        value = "".join(cells[column].split("\n")).strip()  # a wrapped value's pieces join without a space
        if optional and value in ("", NOT_GIVEN):
            return ""
        if not pattern.fullmatch(value):
            raise _refuse(row, name, column, f"{value!r} is not {what}")
        return value

    def rupees(column: str, pattern: re.Pattern[str]) -> Money:
        value = text(column)
        if not pattern.fullmatch(value):
            raise _refuse(row, name, column, f"{value!r} is not an amount like 1234.56")
        return Money(Decimal(value).quantize(_PAISA), CURRENCY)

    if not cells[KEY].strip():
        raise _refuse(row, name, KEY, "no date here: this line is neither an entry nor the wrapped end of one")
    traded = _iso(row, name, KEY, text(KEY))
    code = matching("Segment Type", _CODE, "a segment type like STOCKS_SETTLEMENT")
    narration = text("Particulars/narration")
    return LedgerEntry(
        id=record_id("ledger", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        period=period,
        traded=traded,
        settled=_iso(row, name, "Settlement Date", text("Settlement Date")),
        kind=KINDS.get(code, OTHER),
        code=code,
        entry_type=matching("Transaction Type", _TYPE, "a transaction type like bill"),
        exchange=matching("Exchange", _EXCHANGE, "an exchange segment like CM", optional=True),
        settlement_number=matching("Settlement Number", _TOKEN, "a settlement number", optional=True),
        reference=matching("Bill Cheque No.", _TOKEN, "a bill or payment reference", optional=True),
        narration="" if narration == NOT_GIVEN else narration,
        voucher=matching("Voucher No.", _VOUCHER, "a voucher number like SET0123456789"),
        credit=rupees("Credit(Rs.)", _AMOUNT),
        debit=rupees("Debit(Rs.)", _AMOUNT),
        balance=rupees("Closing Balance", _BALANCE),
        source=row.source,
    )
