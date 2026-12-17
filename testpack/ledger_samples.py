"""A made-up funds ledger, in the layout of Groww's "Statement of accounts of funds" PDF, for the funds
ledger workflow. Written byte by byte with pdf_samples.build, so every machine gets the same files.

A funds ledger is a broker's account of a client's money: deposits, withdrawals and the settlement
bills for trades, each with the balance after it. The layout here follows a real statement its owner
shared, read privately and never stored in this repository. Every value is made up, the client is
"Sample Client (made up)" and a MADE-UP watermark crosses each page. No broker issued these files.

    LEDGER      2025-26 on one landscape page: 13 entries, newest first, under a header printed over
                two lines, with payment references and voucher numbers wrapping onto a second line.
                Opening balance 2,500.00 (implied by the oldest entry), deposits 40,000.00, withdrawals
                37,000.00, settlement bills 1,249.50 net, closing balance 6,749.50.
    BROKEN      the same ledger with one settlement bill's debit changed from 10250.65 to 10205.65,
                so the balance printed after it no longer follows from the one before
    TWO_PAGES   the same entries over two pages, the header repeated on the second, and one entry's
                voucher number wrapping across the page break (not written to out/ledger)

    CASE        a case.json for LEDGER, with synthetic consent

    python3 testpack/ledger_samples.py    writes LEDGER, BROKEN and the case to testpack/out/ledger
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pdf_samples

SIZE = (1648, 1190)  # points: the real statement's landscape page
WRAP = 109.5  # a value wider than this, in points at 8 points, wraps onto the next line
PERIOD = (date(2025, 4, 1), date(2026, 3, 31))
OPENING = Decimal("2500.00")
CLIENT = (
    ("Unique Client Code:", "1234567890", "PAN:", "ABCDE1234F"),
    ("Client Name:", "Sample Client (made up)", "Back-office Client Code:", "SAMPLE0000000001"),
)
# Each column: the header's first line, its second line, and the middle of the column (points).
COLUMNS = (
    ("Transaction", "Date", 101.67),
    ("Settlement", "Date", 233.0),
    ("Exchange", "", 364.34),
    ("Segment", "Type", 495.67),
    ("Settlement", "Number", 627.0),
    ("Bill Cheque", "No.", 758.33),
    ("Transaction", "Type", 889.67),
    ("Particulars/", "narration", 1021.0),
    ("Voucher", "No.", 1152.33),
    ("Credit(Rs.)", "", 1283.67),
    ("Debit(Rs.)", "", 1415.0),
    ("Closing", "Balance", 1546.33),
)
TOP = 760  # baseline of the header's first line
FIRST = 688  # baseline of the newest entry
STEP = 38  # from one entry to the next
WRAPPED = 8  # from an entry's line to the line its long values wrap onto


@dataclass(frozen=True)
class Entry:
    traded: date
    settled: date
    exchange: str  # "CM" for a settlement bill, "N/A" otherwise
    code: str  # the statement's segment type
    settlement: str  # the settlement number, "N/A" for money in or out
    bill: str  # the bill or payment reference; empty for a deposit
    kind: str  # the statement's transaction type: bill, Payment or JV
    voucher: str
    credit: Decimal
    debit: Decimal


def _digits(seed: str, count: int) -> str:
    return str(int(hashlib.sha256(seed.encode()).hexdigest(), 16))[:count]


def _payment(seed: str) -> str:
    return f"PAYMENT|{uuid.UUID(bytes=hashlib.sha256(seed.encode()).digest()[:16], version=4)}"


def _next_weekday(day: date) -> date:
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def bill(traded: str, number: int, *, credit: str = "0", debit: str = "0") -> Entry:
    """A settlement bill for a day's trades in the cash market, settled the next weekday."""
    day = date.fromisoformat(traded)
    settlement = f"1000000001_{day.year}{number:03d}M"
    return Entry(day, _next_weekday(day), "CM", "STOCKS_SETTLEMENT", settlement, settlement, "bill",
                 f"SET{_digits('bill' + traded, 23)}", Decimal(credit), Decimal(debit))  # fmt: skip


def deposit(day: str, amount: str) -> Entry:
    when = date.fromisoformat(day)
    return Entry(when, when, "N/A", "GROWW_UPI", "N/A", "", "JV", f"DEP{_digits('deposit' + day, 23)}",
                 Decimal(amount), Decimal(0))  # fmt: skip


def withdrawal(day: str, amount: str) -> Entry:
    when = date.fromisoformat(day)
    return Entry(when, when, "N/A", "GROWW_WITHDRAW", "N/A", _payment("withdrawal" + day), "Payment",
                 f"WTD{_digits('withdrawal' + day, 23)}", Decimal(0), Decimal(amount))  # fmt: skip


# The year, oldest first. Two pairs share a settlement date, as on the real statement.
ENTRIES = (
    bill("2025-04-03", 1, credit="4210.50"),
    deposit("2025-04-07", "25000.00"),
    bill("2025-04-08", 4, debit="18432.40"),
    bill("2025-04-15", 9, credit="9876.15"),
    withdrawal("2025-05-02", "5000.00"),
    bill("2025-06-19", 52, debit="10250.65"),
    deposit("2025-08-01", "15000.00"),
    bill("2025-08-04", 80, debit="14820.30"),
    bill("2025-09-22", 115, credit="21305.55"),
    withdrawal("2025-09-23", "20000.00"),
    bill("2025-12-10", 170, credit="12480.90"),
    withdrawal("2025-12-11", "12000.00"),
    bill("2026-03-16", 232, debit="3120.25"),
)


def balances(entries: tuple[Entry, ...], opening: Decimal = OPENING) -> list[Decimal]:
    """The balance after each entry, oldest first."""
    out, balance = [], opening
    for entry in entries:
        balance += entry.credit - entry.debit
        out.append(balance)
    return out


def amount(value: Decimal) -> str:
    """As the statement prints amounts: no thousands separators and no trailing zeros, "0" for none."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def wrap(text: str) -> tuple[str, str]:
    """A value as printed: what fits on its line, and the rest. A value breaks after a hyphen when it
    has one, and between any two characters otherwise."""
    if pdf_samples._width(text, 8) <= WRAP:
        return text, ""
    pieces = re.findall(r"[^-]*-|[^-]+$", text) if "-" in text else list(text)
    first = ""
    for piece in pieces:
        if pdf_samples._width(first + piece, 8) > WRAP:
            break
        first += piece
    return first, text[len(first) :]


def _centred(size: float, middle: float, y: float, text: str, font: str = "F1") -> bytes:
    return pdf_samples._text(font, size, middle - pdf_samples._width(text, size) / 2, y, text) if text else b""


def _watermark() -> bytes:
    return b"q 0.85 g BT /F2 150 Tf 0.8660 0.5 -0.5 0.8660 560 250 Tm (MADE-UP) Tj ET Q\n"


def _header(y: float) -> bytes:
    return b"".join(
        _centred(19, middle, y, top, "F2") + _centred(19, middle, y - 19, below, "F2") for top, below, middle in COLUMNS
    )


def _lines(entry: Entry, balance: Decimal) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """An entry's printed line, and the line its wrapped values continue on."""
    values = (
        entry.traded.strftime("%d/%m/%Y"),
        entry.settled.strftime("%d/%m/%Y"),
        entry.exchange,
        entry.code,
        entry.settlement,
        entry.bill,
        entry.kind,
        "N/A",
        entry.voucher,
        amount(entry.credit),
        amount(entry.debit),
        amount(balance),
    )
    split = [wrap(value) for value in values]
    return tuple(first for first, _ in split), tuple(rest for _, rest in split)


def _row(y: float, values: tuple[str, ...]) -> bytes:
    return b"".join(_centred(8, middle, y, value) for value, (_, _, middle) in zip(values, COLUMNS))


def printed(entries: tuple[Entry, ...] = ENTRIES, opening: Decimal = OPENING) -> list[tuple[Entry, Decimal]]:
    """Each entry with the balance after it, as the statement prints them: newest first."""
    return list(zip(entries, balances(entries, opening)))[::-1]


def pages(rows: list[tuple[Entry, Decimal]], *, first_page: int | None = None, repeat_header: bool = True) -> list[bytes]:
    """The statement's pages. With first_page, page 1 holds that many entries and the last one's
    wrapped values continue at the top of page 2, under the header printed again (unless
    repeat_header is False)."""
    start, end = (value.strftime("%d/%m/%Y") for value in PERIOD)
    page = _watermark() + pdf_samples._text(
        "F2", 16, 38, 930, f"Statement of accounts of funds for the period dated from {start} to {end}"
    )
    for i, labels in enumerate(CLIENT):
        places = zip((48, 205.6, 520.8, 678.4), labels)
        page += b"".join(pdf_samples._text("F1", 12, x, 870 - 36 * i, text) for x, text in places)
    page += _header(TOP)
    out, y = [], FIRST
    for index, (entry, balance) in enumerate(rows):
        line, rest = _lines(entry, balance)
        page += _row(y, line)
        if first_page is not None and index + 1 == first_page:
            out.append(page)
            page, y = _watermark() + (_header(TOP) if repeat_header else b"") + _row(FIRST, rest), FIRST - WRAPPED
        else:
            page += _row(y - WRAPPED, rest)
        y -= STEP
    out.append(page)
    return out


def build(rows: list[tuple[Entry, Decimal]], *, first_page: int | None = None) -> bytes:
    return pdf_samples.build(pages(rows, first_page=first_page), size=SIZE)


def broken() -> list[tuple[Entry, Decimal]]:
    """LEDGER's lines with one debit changed and every printed balance kept as it was."""
    rows = printed()
    entry, balance = rows[7]  # the bill of 19 June 2025
    rows[7] = (replace(entry, debit=Decimal("10205.65")), balance)
    return rows


LEDGER = build(printed())
BROKEN = build(broken())
TWO_PAGES = build(printed(), first_page=7)
FILES = {"ledger.pdf": LEDGER, "ledger-broken.pdf": BROKEN}
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-LEDGER-001",
    "tax_year": "2025-26",
    "consent": {
        "notice_version": "synthetic-v1",
        "purposes": ["tax_working_paper"],
        "data_categories": ["broker_statements"],
        "given_at": "2026-12-18T00:00:00+05:30",
        "channel": "synthetic test case",
    },
    "documents": ["ledger.pdf"],
}


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in FILES.items():
        (folder / name).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(CASE, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "ledger")
    print(f"Wrote {where}")
