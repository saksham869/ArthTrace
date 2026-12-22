"""Example Global Brokerage's dividend statement: a PDF in a made-up layout (testpack/pdf_samples.py).

No real platform issues this statement. It carries the PDF path end to end until a consented
statement arrives: the kernel's PDF reader finds the table on every page, each dividend keeps its
page and line, and the statement's own totals by currency must equal the sum of its rows, or the
file is refused. An adapter for a real platform's statement takes the same shape.

    Pay date | Security | ISIN | Country | Currency | Gross | Tax withheld

The header repeats on every page. Dates read "15 Sep 2025"; amounts read "1,234.56", in the
currency paid. After the last dividend, one line per currency reads "Total USD 163.45 40.86".

The account the statement is for, printed under the title, is read only for the holder check (holder(),
kernel/holders.py): no raw row holds it.
"""
from __future__ import annotations

import re
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import pdf
from arth_engine.kernel.holders import ACCOUNT, HolderMark
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..model import Dividend
from . import fields

KIND = "foreign.dividends"
LAYOUT = "example.dividend_statement_pdf/v1"
TITLE = "Example Global Brokerage"
SUBTITLE = "Dividend and withholding statement"
COLUMNS = ("Pay date", "Security", "ISIN", "Country", "Currency", "Gross", "Tax withheld")
NAMES = dict(zip(fields.FIELDS, COLUMNS))  # each field and the statement's column for it
END = re.compile(r"^Total\b")
ACCOUNT_LINE = re.compile(r"Account (\S+)(?: \(made up\))?")  # the made-up statement says so after its account
ISSUER = "example.global_brokerage"
SKIP = re.compile(r"^Made-up statement\b|\bPage \d+ of \d+$")  # the page footer

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DATE = re.compile(r"(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})")
_AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})*\.\d{2}")


class SampleDividendStatement:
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
        """Every dividend line as printed, with its page and line. The statement's totals are checked
        against them here, so a statement that does not add up never reaches a computation."""
        found = _table(pdf.read(blob))
        rows = [
            RawRow(
                id=record_id("raw", document_sha256, item.page, item.line),
                kind=KIND,
                source=SourceLocation(document_sha256, item.page, item.line),
                cells=item.cells,
            )
            for item in found.rows
        ]
        _check_totals(found, rows, name)
        return rows

    def holder(self, blob: bytes, layout: str, document_sha256: str, name: str) -> tuple[HolderMark, ...]:
        """The account the statement is for, from the first page."""
        for line in pdf.read(blob).pages[0].lines:
            found = ACCOUNT_LINE.fullmatch(line.text.strip())
            if found:
                source = SourceLocation(document_sha256, line.page, line.number)
                return (HolderMark(ACCOUNT, ISSUER, "Account", source, found.group(1)),)
        return ()

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Dividend]:
        return [_dividend(row, name) for row in rows]


def _table(text: pdf.PdfText) -> pdf.Table:
    return pdf.table(text, COLUMNS, end=END, skip=SKIP)


def _problem(text: pdf.PdfText) -> str | None:
    """Why this is not the layout, or None if it is."""
    first = [line.text for line in text.pages[0].lines]
    if TITLE not in first:
        return f"the first page does not carry the title {TITLE!r}"
    if SUBTITLE not in first:
        return f"the first page does not say {SUBTITLE!r}"
    if _table(text).columns is None:
        return f"no table with the columns {' | '.join(COLUMNS)}"
    return None


def _dividend(row: RawRow, name: str) -> Dividend:
    cells = dict(row.cells)
    values = {field: cells[column] for field, column in NAMES.items()}
    values["pay_date"] = _iso_date(row, name, cells["Pay date"])
    values["gross"] = _plain(row, name, "Gross", cells["Gross"])
    values["tax_withheld"] = _plain(row, name, "Tax withheld", cells["Tax withheld"])
    return fields.dividend(row, name, values, NAMES)


def _iso_date(row: RawRow, name: str, text: str) -> str:
    """'15 Sep 2025' as '2025-09-15'; an empty cell stays empty for fields.dividend to refuse."""
    if not text.strip():
        return ""
    found = _DATE.fullmatch(text.strip())
    if found is None or found.group(2) not in MONTHS:
        raise fields.refuse(row, name, "Pay date", f"{text!r} is not a date like 15 Sep 2025")
    day, month, year = int(found.group(1)), MONTHS.index(found.group(2)) + 1, found.group(3)
    return f"{year}-{month:02d}-{day:02d}"


def _plain(row: RawRow, name: str, column: str, text: str) -> str:
    """'1,234.56' as '1234.56'; an empty cell stays empty for fields.dividend to refuse."""
    if not text.strip():
        return ""
    if not _AMOUNT.fullmatch(text.strip()):
        raise fields.refuse(row, name, column, f"{text!r} is not an amount like 1,234.56")
    return text.strip().replace(",", "")


def _check_totals(found: pdf.Table, rows: list[RawRow], name: str) -> None:
    """The statement's own gross and tax totals for each currency must equal the sum of its rows."""
    sums: dict[str, list[Decimal]] = {}
    for row in rows:
        entry = sums.setdefault(row.cell("Currency").strip().upper(), [Decimal(0), Decimal(0)])
        entry[0] += Decimal(_plain(row, name, "Gross", row.cell("Gross")) or "0")
        entry[1] += Decimal(_plain(row, name, "Tax withheld", row.cell("Tax withheld")) or "0")
    stated: dict[str, tuple[Decimal, Decimal, pdf.Line]] = {}
    for line in found.after:
        if not END.search(line.text) or found.columns is None:
            continue
        cells = dict(zip(COLUMNS, found.columns.split(line)))
        currency = cells["Currency"].strip().upper()
        amounts = []
        for column in ("Gross", "Tax withheld"):
            text = cells[column].strip()
            if not _AMOUNT.fullmatch(text):
                raise RowError(name, line.number, column, f"{text!r} is not a total like 1,234.56", page=line.page)
            amounts.append(Decimal(text.replace(",", "")))
        if currency in stated:
            raise RowError(name, line.number, "Currency", f"a second total for {currency or 'no currency'}", page=line.page)
        stated[currency] = (amounts[0], amounts[1], line)
    if rows and not stated:
        last = rows[-1].source
        raise RowError(name, last.row, None, "no totals follow the last dividend", page=last.page)
    for currency in sorted(set(sums) | set(stated)):
        if currency not in stated:
            last = rows[-1].source
            raise RowError(name, last.row, "Currency", f"the statement gives no total for {currency}", page=last.page)
        gross, tax, line = stated[currency]
        if currency not in sums:
            raise RowError(name, line.number, "Currency", f"a total for {currency}, but no dividend in it", page=line.page)
        for column, total, added in (("Gross", gross, sums[currency][0]), ("Tax withheld", tax, sums[currency][1])):
            if total != added:
                message = (
                    f"the statement's {currency} total is {total:,.2f}, but its dividends add up to {added:,.2f}; "
                    "refused rather than guessed"
                )
                raise RowError(name, line.number, column, message, page=line.page)
