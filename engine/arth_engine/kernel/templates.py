"""ArthTrace's own templates: a first row that names the columns, then one row per record, as a CSV
file or an Excel workbook (a kernel tool).

A pack defines a template by its columns, which adapters match by name, in any order. read() gives
the header and every row under it with its number, so each record and each refusal points at the
row a person finds in the file:

    CSV      UTF-8; the header is line 1, and a row's number is its line
    Excel    an .xlsx workbook, or an Excel 97-2003 .xls one, with one sheet that holds cells (other
             sheets may be empty, or charts); the header is row 1, and a row's number is Excel's.
             kernel/xlsx.py and kernel/xls.py read each cell as Excel shows it: a date as YYYY-MM-DD,
             a number as the file writes it, a formula as its saved result.

A workbook with cells on more than one sheet is refused, not read in part: a row number alone would
not say which sheet a line is on, and a second sheet left unread could hold lines the CA meant to
include. Rows with nothing in them are skipped in both forms.

Reading a workbook directly is more exact than asking for a CSV: Excel's own CSV export writes what
each cell shows rather than what it holds (a rounded amount, a date in the computer's own order),
which this reader never does.

grid() also reads a web page saved under a spreadsheet's name, as some banks send their "Excel"
downloads (kernel/webpage.py), for a statement map to read: its rows are numbered down the page and
its columns lettered as in a workbook. A template is never a web page, so read() refuses one. An
Excel 2003 XML file saved under a spreadsheet's name is refused as what it is, not read as a CSV file.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass

from ..errors import RowError
from . import webpage, xls, xlsx

CSV, XLSX, XLS, HTML = "csv", "xlsx", "xls", "html"
WORKBOOKS = (XLSX, XLS)
LETTERED = (XLSX, XLS, HTML)  # the forms whose columns a person finds by letter, as Excel shows them
NEITHER = "not a UTF-8 CSV file or an Excel workbook (.xlsx or .xls)"
PAGE = (
    "the file is a web page (HTML) saved under a spreadsheet's name, as some banks send their Excel downloads: "
    "a map of its layout reads it, and ArthTrace's own templates are a CSV file or an Excel workbook"
)
XML = (
    "the file is an Excel 2003 XML file saved under a spreadsheet's name, as some banks send their Excel downloads, "
    "and ArthTrace does not read it: open it in Excel and save a copy as .xlsx or as a CSV file"
)


class Unreadable(ValueError):
    """A file that is not a template in either form, and why."""


@dataclass(frozen=True)
class Template:
    form: str  # CSV, XLSX or XLS
    header: tuple[str, ...]  # the first row, each title stripped and in lower case
    rows: tuple[tuple[int, tuple[str, ...]], ...]  # every later row with any text in it: its number and cells

    def differs(self, columns: Sequence[str], optional: Collection[str] = ()) -> str:
        """Why the header is not exactly these columns, each once and in any order, with any of optional:
        "" when it is."""
        if not any(self.header):
            return "the workbook is empty" if self.form in WORKBOOKS else "the file is empty"
        if len(set(self.header)) != len(self.header):
            return "a column name appears twice"
        missing = [column for column in columns if column not in self.header]
        unexpected = sorted(set(self.header) - set(columns) - set(optional))
        if not missing and not unexpected:
            return ""
        shown = [title or "(a column with no title)" for title in unexpected]
        return f"missing columns: {', '.join(missing) or 'none'}; unexpected columns: {', '.join(shown) or 'none'}"

    def records(self, name: str) -> Iterator[tuple[int, tuple[str, ...]]]:
        """Each row's number and its cells, one under each title. A CSV row with more or fewer cells than
        the header has, or a workbook row with a value beyond the header's last column, is refused at its
        row; a workbook row's empty cells at the end are its own."""
        width = len(self.header)
        for number, cells in self.rows:
            if self.form == CSV:
                if len(cells) != width:
                    raise RowError(name, number, None, f"has {len(cells)} cells but the header has {width}")
                yield number, cells
                continue
            beyond = next((index for index in range(width, len(cells)) if cells[index].strip()), None)
            if beyond is not None:
                column = xlsx.column_name(beyond + 1)
                raise RowError(name, number, None, f"has a value in column {column}, past the header's {width} columns")
            yield number, cells[:width] + ("",) * (width - len(cells))


@dataclass(frozen=True)
class Grid:
    """Every row with any text in it: of a CSV file, of a workbook's one sheet that holds cells, or of a web page."""

    form: str  # CSV, XLSX, XLS or HTML
    rows: tuple[tuple[int, tuple[str, ...]], ...]  # each row's number, as a person finds it, and its cells
    sheet: str = ""  # the sheet's name, for a workbook


def read(blob: bytes) -> Template:
    """The template's header and rows, from a CSV file or a workbook. Raises Unreadable with the reason."""
    found = grid(blob)
    if found.form == HTML:
        raise Unreadable(PAGE)
    first = found.rows[0] if found.rows else None
    if first is None or first[0] != 1:
        if found.form in WORKBOOKS and first is not None:
            raise Unreadable(f'row 1 of sheet "{found.sheet}" is empty: the template\'s first row names its columns')
        return Template(found.form, (), ())  # nothing in row 1: an empty file, as the header says
    return Template(found.form, tuple(title.strip().lower() for title in first[1]), found.rows[1:])


def grid(blob: bytes) -> Grid:
    """The rows of a CSV file, a workbook or a web page, with their numbers. Raises Unreadable with the reason."""
    if xlsx.is_zip(blob) or xlsx.is_ole(blob):
        return _workbook(blob, XLS if xlsx.is_ole(blob) else XLSX)  # OLE: Excel 97-2003, or a locked Office file
    sniffed = webpage.sniff(blob)
    if sniffed == webpage.PAGE:
        return _workbook(blob, HTML)
    if sniffed == webpage.SPREADSHEET_XML:
        raise Unreadable(XML)
    return _csv(blob)


def _csv(blob: bytes) -> Grid:
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Unreadable(NEITHER) from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        rows = tuple((reader.line_num, tuple(cells)) for cells in reader if any(value.strip() for value in cells))
    except csv.Error as exc:
        raise Unreadable(f"line {reader.line_num} is not valid CSV ({exc})") from exc
    return Grid(CSV, rows)


_READERS = {XLSX: xlsx.read, XLS: xls.read, HTML: webpage.read}


def _workbook(blob: bytes, form: str) -> Grid:
    try:
        book = _READERS[form](blob)
    except xlsx.XlsxRefused as exc:
        raise Unreadable(str(exc)) from exc
    filled = book.with_cells()
    if len(filled) > 1:
        names = ", ".join(f'"{sheet.name}"' + (" (hidden)" if sheet.hidden else "") for sheet in filled)
        raise Unreadable(
            f"{len(filled)} sheets hold cells ({names}); a template is one sheet, so move the other sheets "
            "to another workbook or clear them"
        )
    if not filled:
        return Grid(form, ())
    sheet = filled[0]
    if sheet.hidden:
        said = f'the sheet that holds cells, "{sheet.name}", is hidden in Excel: unhide it, so ArthTrace reads what you see'
        raise Unreadable(said)
    rows = tuple((row.number, row.cells) for row in sheet.rows if any(value.strip() for value in row.cells))
    return Grid(form, rows, sheet.name)
