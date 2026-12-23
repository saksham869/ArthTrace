"""Made-up PDFs for the engine's PDF reader, written byte by byte by pdf_writer.py (no PDF library), so
every machine gets the same files.

    STATEMENT   Example Global Brokerage's dividend statement for 2025-26, on two pages: the three
                dividends of fsi_samples.py, the table header on both pages, page footers, totals by
                currency, and a diagonal MADE-UP watermark that the reader must leave out. At the
                sample SBI rates it gives what the CSV schedule gives: US 13,261.18, GB 8,420.00.
    LOCKED      the same statement, which opens only with the password 1234 (RC4, 40-bit)
    SCANNED     one page holding only a picture and no text, as a scan would
    OTHER       a PDF from the same made-up platform in a layout no adapter knows
    TAMPERED    the statement with one gross amount changed, so its own totals no longer agree

Example Global Brokerage is made up: no real company issued these statements.

    python3 testpack/pdf_samples.py    writes them to testpack/out/pdf
"""
from __future__ import annotations

import csv
import io
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import fsi_samples
import pdf_writer

PASSWORD = "1234"

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # not the locale's
TITLE = "Example Global Brokerage"
SUBTITLE = "Dividend and withholding statement"
FOOTER = "Made-up statement for ArthTrace tests. Not issued by any real company."
# Column title, x of the title, and where values sit: ("left", x) or ("right", right edge).
COLUMNS = (
    ("Pay date", 50, ("left", 50)),
    ("Security", 118, ("left", 118)),
    ("ISIN", 238, ("left", 238)),
    ("Country", 318, ("left", 318)),
    ("Currency", 372, ("left", 372)),
    ("Gross", 436, ("right", 470)),
    ("Tax withheld", 492, ("right", 545)),
)


def _watermark() -> bytes:
    return b"q 0.85 g BT /F2 72 Tf 0.7071 0.7071 -0.7071 0.7071 150 260 Tm (MADE-UP) Tj ET Q\n"


def _footer(page: int, pages: int) -> bytes:
    return pdf_writer.text("F1", 8, 50, 40, FOOTER) + pdf_writer.text("F1", 8, 500, 40, f"Page {page} of {pages}")


def _header(y: float) -> bytes:
    return b"".join(pdf_writer.text("F2", 9, x, y, title) for title, x, _ in COLUMNS) + pdf_writer.rule(y - 6)


def _row(y: float, cells: tuple[str, ...], font: str = "F1") -> bytes:
    out = b""
    for cell, (_, _, (align, x)) in zip(cells, COLUMNS):
        if cell:
            out += pdf_writer.text(font, 9, x, y, cell, align)
    return out


def dividend_rows() -> list[tuple[str, ...]]:
    """The dividends of fsi_samples.py as the statement prints them: '15 Sep 2025', '1,234.56'."""
    rows = []
    for item in csv.DictReader(io.StringIO(fsi_samples.DIVIDENDS.decode("utf-8"))):
        paid = date.fromisoformat(item["pay_date"])
        rows.append(
            (
                f"{paid.day} {MONTHS[paid.month - 1]} {paid.year}",
                item["payer"],
                item["isin"],
                item["country"],
                item["currency"],
                f"{Decimal(item['gross']):,.2f}",
                f"{Decimal(item['tax_withheld']):,.2f}",
            )
        )
    return rows


def totals(rows: list[tuple[str, ...]]) -> list[tuple[str, str, str]]:
    """(currency, gross, tax withheld) per currency, in the order the currencies first appear."""
    sums: dict[str, list[Decimal]] = {}
    for row in rows:
        gross, tax = (Decimal(value.replace(",", "")) for value in row[5:7])
        sums.setdefault(row[4], [Decimal(0), Decimal(0)])
        sums[row[4]][0] += gross
        sums[row[4]][1] += tax
    return [(currency, f"{gross:,.2f}", f"{tax:,.2f}") for currency, (gross, tax) in sums.items()]


def statement_pages(rows: list[tuple[str, ...]], stated: list[tuple[str, str, str]]) -> list[bytes]:
    """Page 1: the title, the account, the header and the first two dividends. Page 2: the header
    again, the rest, and the totals by currency."""
    first = (
        _watermark()
        + pdf_writer.text("F2", 14, 50, 790, TITLE)
        + pdf_writer.text("F1", 11, 50, 772, SUBTITLE)
        + pdf_writer.text("F1", 9, 50, 750, "Account EX-0001 (made up)")
        + pdf_writer.text("F1", 9, 50, 737, "Period 1 April 2025 to 31 March 2026")
        + pdf_writer.text("F1", 9, 50, 724, "Amounts are in the currency each dividend was paid in.")
        + _header(696)
        + b"".join(_row(676 - 15 * i, row) for i, row in enumerate(rows[:2]))
        + _footer(1, 2)
    )
    y = 728
    second = (
        _watermark()
        + pdf_writer.text("F2", 11, 50, 790, TITLE)
        + pdf_writer.text("F1", 9, 50, 776, f"{SUBTITLE}, continued")
        + _header(748)
    )
    for row in rows[2:]:
        second += _row(y, row)
        y -= 15
    second += pdf_writer.rule(y + 4)
    for currency, gross, tax in stated:
        y -= 14
        second += _row(y, ("Total", "", "", "", currency, gross, tax), font="F2")
    said = "Totals are by currency. Nothing on this statement is converted to rupees."
    second += pdf_writer.text("F1", 9, 50, y - 28, said)
    second += _footer(2, 2)
    return [first, second]


ROWS = dividend_rows()
STATEMENT = pdf_writer.build(statement_pages(ROWS, totals(ROWS)))
LOCKED = pdf_writer.build(statement_pages(ROWS, totals(ROWS)), password=PASSWORD)
CHANGED = [ROWS[0], ROWS[1][:5] + ("123.54",) + ROWS[1][6:], *ROWS[2:]]  # one gross amount changed
TAMPERED = pdf_writer.build(statement_pages(CHANGED, totals(ROWS)))
SCANNED = pdf_writer.build([b"q 400 0 0 500 100 200 cm /Im1 Do Q\n"], image=bytes(range(0, 256, 4)))
OTHER = pdf_writer.build(
    [
        pdf_writer.text("F2", 14, 50, 790, TITLE)
        + pdf_writer.text("F1", 11, 50, 772, "Account summary")
        + pdf_writer.text("F1", 9, 50, 740, "Opening cash balance")
        + pdf_writer.text("F1", 9, 470, 740, "1,000.00", "right")
        + pdf_writer.text("F1", 8, 50, 40, FOOTER)
    ]
)
FILES = {
    "statement.pdf": STATEMENT,
    "statement-locked.pdf": LOCKED,
    "statement-tampered.pdf": TAMPERED,
    "scanned.pdf": SCANNED,
    "other.pdf": OTHER,
}


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in FILES.items():
        (folder / name).write_bytes(blob)
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "pdf")
    print(f"Wrote {where}")
