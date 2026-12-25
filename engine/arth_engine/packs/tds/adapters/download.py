"""Form 26AS as TRACES gives it to a taxpayer: the Text download, or the HTML view saved from the browser. Part I, the
details of tax deducted at source, read as downloaded, with no template and no map.

Through the e-filing portal a taxpayer views Form 26AS on TRACES as HTML or downloads it as Text. The text file puts a
^ between columns, and each part prints its own column titles; the HTML view shows the same tables. The department
publishes no file layout, so this reader is built from public descriptions of the statement and finds its way by the
titles each table prints, never by fixed positions:

    a part's heading   a row whose first text starts PART: PART-I and its older name, PART A, hold the tax deducted
                       at source, and every other part, such as PART-II (15G/15H) or PART-VI (TCS), is passed over
    a deductor         under a header naming the Sr. No., Name of Deductor, TAN of Deductor, Total Amount Paid /
                       Credited and Total Tax Deducted (and Total TDS Deposited where printed): a row with a TAN in
                       its TAN column
    a line             under a header naming the Section, Transaction Date, Amount Paid / Credited and Tax Deducted
                       (and the Status of Booking, Date of Booking, Remarks and TDS Deposited where printed): a row
                       with a date in its Transaction Date column. It belongs to the deductor above it

A title is matched by its letters alone, so Total Tax Deducted # and Status of Booking* read as their titles, and a
table may sit in any columns, as its header row places it. Another table's header, any row naming a Sr. No. that is
not one of these two, ends the tables above it. Rows with no digit, such as No Transactions Present or a legend, are
passed over. A dated row in Part I that is neither a deductor nor a line, a line above any deductor, and a
deductor with no lines are refused at their row, as is any line whose fields fail the template's checks
(adapters/lines.py): every line is read, or none.

Form 26AS prints each deductor's totals above its lines. The lines under a deductor must add up to them, the amount
paid or credited, the tax deducted and, where every line gives it, the TDS deposited; a deductor whose lines do not is
refused at its row, since a line could have been missed, and no figure is read from part of a statement. Dates are
read as written, 31-Mar-2026, 31-03-2026 or 31/03/2026, and rupees plain or grouped the Indian way.

Each deductor's row and each line's row is kept exactly as written, under its own header's titles (a column with no
title is named by its place, column 4), and each line cites its own row.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import maps, pdf, webpage, xlsx
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..model import TdsLine, tan_problem
from .lines import KIND, line

TEXT_LAYOUT = "traces.form_26as_text/v1"
PAGE_LAYOUT = "traces.form_26as_page/v1"
TDS_PARTS = ("I", "A")  # PART-I from FY 2022-23, PART A before: the details of tax deducted at source

# Each field, by the letters of the title Form 26AS prints over it.
DEDUCTOR = {"name": "nameofdeductor", "tan": "tanofdeductor", "paid": "totalamountpaidcredited",
            "tax": "totaltaxdeducted", "deposited": "totaltdsdeposited"}  # fmt: skip
DEDUCTOR_NEEDS = ("name", "tan", "paid", "tax")
LINE = {"section": "section", "transaction_date": "transactiondate", "booking_status": "statusofbooking",
        "booking_date": "dateofbooking", "remarks": "remarks", "amount_paid": "amountpaidcredited",
        "tax_deducted": "taxdeducted", "tds_deposited": "tdsdeposited"}  # fmt: skip
LINE_NEEDS = ("section", "transaction_date", "amount_paid", "tax_deducted")
DATES = ("DD-MMM-YYYY", "DD-MM-YYYY", "DD/MM/YYYY")
NUMBERS = "1,23,456.78"  # or plain: maps.read_number takes a number with no commas in every style

_PART = re.compile(r"^\s*part\s*[-–—:.]?\s*([ivx]+|[a-h]\d?)\b", re.IGNORECASE)
_TAN = re.compile(r"[A-Za-z]{4}[0-9]{5}[A-Za-z]")
_DIGIT = re.compile(r"\d")
_LETTERS = re.compile(r"[^a-z]")
NO_LINES = "Part I of this Form 26AS lists no lines of tax deducted, such as when it says No Transactions Present"


def key(title: str) -> str:
    """A title by its letters alone, lower case: Total Tax Deducted # and Total Tax Deducted read alike."""
    return _LETTERS.sub("", title.lower())


@dataclass(frozen=True)
class Header:
    """A table's header: its titles as printed, and the column of each field it names."""

    number: int
    titles: tuple[str, ...]
    at: dict[str, int]

    def get(self, cells: tuple[str, ...], field: str) -> str:
        index = self.at.get(field)
        return cells[index].strip() if index is not None and index < len(cells) else ""


def _header(number: int, cells: tuple[str, ...], fields: dict[str, str], needs: tuple[str, ...]) -> Header | None:
    keys = [key(cell) for cell in cells]
    at = {field: keys.index(title) for field, title in fields.items() if title in keys}
    if not all(field in at for field in needs):
        return None
    titles = tuple(" ".join(cell.split()) or f"column {index}" for index, cell in enumerate(cells, start=1))
    return Header(number, titles, at)


@dataclass(frozen=True)
class Found:
    """Part I's rows: each deductor's row and each line's row, in file order, with the header each sits under."""

    rows: tuple[tuple[str, int, tuple[str, ...], Header], ...]  # ("deductor" or "line", row number, cells, header)
    problem: str  # why the file is not this layout, or ""


def _rows(blob: bytes) -> tuple[str, list[tuple[int, tuple[str, ...]]]] | None:
    """The layout and the file's rows with text, numbered as a person finds them, or None for another kind of file."""
    if pdf.is_pdf(blob) or xlsx.is_zip(blob) or xlsx.is_ole(blob):
        return None
    if webpage.sniff(blob) == webpage.PAGE:
        try:
            book = webpage.read(blob)
        except xlsx.XlsxRefused:
            return None
        return PAGE_LAYOUT, [(row.number, row.cells) for sheet in book.sheets for row in sheet.rows]
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = blob.decode("cp1252", errors="replace")
    lines = text.splitlines()
    if not any("^" in line for line in lines[:200]):
        return None
    return TEXT_LAYOUT, [(number, tuple(line.split("^"))) for number, line in enumerate(lines, start=1) if line.strip()]


def _find(rows: list[tuple[int, tuple[str, ...]]], name: str = "") -> Found:
    """Part I's deductors and lines. Refuses (RowError) a dated row it cannot place, once it has found Part I's tables;
    gives the problem instead while the file may still be another kind."""
    part: str | None = None
    deductors: Header | None = None
    lines: Header | None = None
    found: list[tuple[str, int, tuple[str, ...], Header]] = []
    for number, cells in rows:
        first = next((cell.strip() for cell in cells if cell.strip()), "")
        heading = _PART.match(first)
        if heading:
            part, deductors, lines = heading.group(1).upper(), None, None
            continue
        if part is not None and part not in TDS_PARTS:
            continue
        header = _header(number, cells, DEDUCTOR, DEDUCTOR_NEEDS)
        if header is not None:
            deductors, lines = header, None
            continue
        header = _header(number, cells, LINE, LINE_NEEDS)
        if header is not None:
            lines = header
            continue
        if any(key(cell) == "srno" for cell in cells):
            deductors, lines = None, None  # another table's header: its rows are not Part I's
            continue
        if not any(_DIGIT.search(cell) for cell in cells):
            continue  # No Transactions Present, a legend, a note
        if lines is not None and _dated(lines.get(cells, "transaction_date")):
            found.append(("line", number, cells, lines))
        elif deductors is not None and _TAN.fullmatch(deductors.get(cells, "tan")):
            found.append(("deductor", number, cells, deductors))
        elif deductors is not None or lines is not None:
            said = ("a row of Part I that is neither a deductor's (no TAN under TAN of Deductor) nor a line's (no date "
                    "under Transaction Date); refused rather than passed over")  # fmt: skip
            raise RowError(name, number, None, said)
    if not found:
        return Found((), "no Part I table: no header naming Name of Deductor, TAN of Deductor and the totals, with rows "
                         "under it")  # fmt: skip
    return Found(tuple(found), "")


def _dated(text: str) -> bool:
    for written in DATES:
        try:
            maps.read_date(text, written)
        except ValueError:
            continue
        return True
    return False


def _date(text: str) -> str:
    """YYYY-MM-DD from a date as Form 26AS writes it, or "" for an empty cell or a dash; the text as written when it is
    no date, for the template's check to refuse."""
    if text.strip() in ("", "-"):
        return ""
    for written in DATES:
        try:
            return maps.read_date(text, written)
        except ValueError:
            continue
    return text.strip()


def _number(text: str) -> str:
    """A plain number from rupees as Form 26AS writes them, "" for an empty cell or a dash; the text as written when it
    is no number, for the template's check to refuse."""
    if text.strip() in ("", "-"):
        return ""
    try:
        return str(maps.read_number(text, NUMBERS))
    except ValueError:
        return text.strip()


class Form26asDownload:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        read = _rows(blob)
        if read is None:
            return None
        layout, rows = read
        try:
            found = _find(rows)
        except RowError:
            return layout  # Part I is there, with a row it cannot place: the run refuses it at that row
        return None if found.problem else layout

    def explain(self, blob: bytes) -> str:
        read = _rows(blob)
        if read is None:
            return f"layout {TEXT_LAYOUT} or {PAGE_LAYOUT}: not a text file with ^ between its columns, or a saved web page"
        layout, rows = read
        try:
            found = _find(rows)
        except RowError as exc:
            return f"layout {layout}: {exc}"
        return f"layout {layout}: {found.problem or 'it matches'}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Each deductor's row and each line's row in Part I, exactly as written under its header's titles."""
        read = _rows(blob)
        assert read is not None
        found = _find(read[1], name)
        if not found.rows:
            raise RowError(name, 1, None, NO_LINES)
        return [
            RawRow(
                id=record_id("raw", document_sha256, None, number),
                kind=KIND,
                source=SourceLocation(document_sha256, None, number),
                cells=_cells(header, cells),
            )
            for _, number, cells, header in found.rows
        ]

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[TdsLine]:
        """Each line, with the name and TAN of the deductor above it; each deductor's lines checked against its totals."""
        out: list[TdsLine] = []
        current: tuple[RawRow, dict[str, str], list[TdsLine]] | None = None

        def close() -> None:
            if current is not None:
                _check_totals(current[0], current[1], current[2], name)

        for row in rows:
            fields = {key(title): value.strip() for title, value in row.cells}
            if DEDUCTOR["tan"] in fields:
                close()
                deductor = {field: fields.get(title, "") for field, title in DEDUCTOR.items()}
                problem = tan_problem(deductor["tan"].upper())
                if problem:
                    raise RowError(name, row.source.row, _title(row, DEDUCTOR["tan"]), problem)
                current = (row, deductor, [])
                continue
            if current is None:
                raise RowError(name, row.source.row, None, "a line of tax deducted above any deductor's row; refused")
            deductor = current[1]
            cells = {field: fields.get(title, "") for field, title in LINE.items()}
            for field in ("transaction_date", "booking_date"):
                cells[field] = _date(cells[field])
            for field in ("amount_paid", "tax_deducted", "tds_deposited"):
                cells[field] = _number(cells[field])
            cells["remarks"] = "" if cells["remarks"] == "-" else cells["remarks"]
            cells.update(deductor=deductor["name"], tan=deductor["tan"])
            columns = {field: _title(row, title) for field, title in LINE.items()}
            columns.update(deductor=_title(current[0], DEDUCTOR["name"]), tan=_title(current[0], DEDUCTOR["tan"]))
            read = line(row, name, len(out) + 1, cells, columns)
            current[2].append(read)
            out.append(read)
        close()
        return out


def _cells(header: Header, cells: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """A row's cells under its header's titles, every cell kept: one past the header's last title is named by its
    place, and a title with no cell under it reads as empty."""
    titles = header.titles + tuple(f"column {index}" for index in range(len(header.titles) + 1, len(cells) + 1))
    return tuple(zip(titles, cells + ("",) * (len(titles) - len(cells))))


def _title(row: RawRow, title: str) -> str:
    """The file's own title for a field, as its header printed it."""
    return next((printed for printed, _ in row.cells if key(printed) == title), title)


def _check_totals(row: RawRow, deductor: dict[str, str], lines: list[TdsLine], name: str) -> None:
    """A deductor's lines add up to the totals Form 26AS prints above them, or the deductor is refused at its row."""
    if not lines:
        raise RowError(name, row.source.row, None, f"{deductor['name']} ({deductor['tan']}) has no lines under it")
    sums = {
        "paid": sum((line.amount_paid.amount for line in lines), Decimal("0")),
        "tax": sum((line.tax_deducted.amount for line in lines), Decimal("0")),
    }
    if all(line.tds_deposited is not None for line in lines):
        sums["deposited"] = sum((line.tds_deposited.amount for line in lines if line.tds_deposited), Decimal("0"))
    said = {"paid": "amount paid or credited", "tax": "tax deducted", "deposited": "TDS deposited"}
    for field, total in sums.items():
        written = deductor.get(field, "")
        if not written:
            continue
        try:
            printed = maps.read_number(written, NUMBERS)
        except ValueError:
            raise RowError(name, row.source.row, _title(row, DEDUCTOR[field]), f"{written!r} is not a number") from None
        if printed != total:
            message = (f"{deductor['name']} ({deductor['tan']}): its {len(lines)} lines add up to {total:.2f} of "
                       f"{said[field]}, and Form 26AS prints a total of {printed:.2f}; a line may have been missed, so "
                       "the file is refused rather than read in part")  # fmt: skip
            raise RowError(name, row.source.row, _title(row, DEDUCTOR[field]), message)
