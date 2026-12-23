"""Cells from a web page saved under a spreadsheet's name, as some banks send their "Excel" downloads
(a kernel tool).

Some banks' download is an HTML page named .xls. Excel opens it, after warning that the file's format
and its name do not match, and shows the page's tables as rows and columns. read() reads the page into
the Workbook that xlsx.read() gives, with one sheet, so a statement map reads it as it reads a CSV file
or a workbook:

    a table row       one row; each cell, <td> or <th>, one column, from A. A cell that spans columns
                      (colspan) or rows (rowspan) keeps its text in its first column and row, and the
                      places it covers are empty, as in a merged cell
    other text        a row of its own, in column A, for each block of text outside a table's cells,
                      such as the bank's name in a heading; a line break outside a table starts a row
    a table in a cell its rows follow the row of the cell it sits in, so a page laid out in tables
                      inside tables reads as its rows in the order they start
    a cell's text     as the page shows it: entities read (&amp; as &, &nbsp; as a space), each run of
                      spaces and line breaks as one space, and none at either end

Rows are numbered from 1 down the page, each table row counted, those with nothing in them too, so a
row keeps the same number in the panel that teaches a map, in a tried map and in every citation. The
number is the page's own count: Excel may number some pages' rows differently, as when it puts a
line break inside a cell on a row of its own, and a CA finds the row by its number and its values.

Nothing on the page is run or fetched: scripts, styles, the page's title, comments, pictures and
links to other files are not read, and a style that hides a row does not hide it here. Python's own
HTML parser takes the page apart, and the same bytes always give the same cells.

The page's text is read in the encoding a byte order mark gives, else the one the page names in a
<meta> tag (charset, or a Content-Type) or an XML declaration: UTF-8, or Windows-1252, which pages
naming ISO-8859-1 or US-ASCII get too, as browsers read them. A page that names none is read as UTF-8,
or as Windows-1252 when its bytes are not UTF-8. Refused, with the reason: a page that names another
encoding, or whose bytes are not the one it names; and a page larger than xlsx.MAX_BYTES, of more than
xlsx.MAX_CELLS cells or xlsx.MAX_CHARACTERS characters, with a row past Excel's last row or column, a
cell longer than Excel's limit of xlsx.MAX_TEXT characters, or tables nested more than MAX_DEPTH deep.

An Excel 2003 XML file saved under a spreadsheet's name is not a web page: sniff() tells it apart,
and kernel/templates.py refuses it.
"""
from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from html.parser import HTMLParser

from . import xlsx
from .xlsx import Row, Sheet, Workbook, XlsxRefused

PAGE, SPREADSHEET_XML = "html", "xml"  # what sniff() finds under a spreadsheet's name
MAX_DEPTH = 32  # tables inside tables
MAX_SPAN = 1_000  # the widest colspan a page may give, as browsers read it
_SNIFF = 4096  # the bytes sniff() reads
_PRESCAN = 16384  # the bytes searched for the encoding the page names
_BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))
_SIGNS = ("<html", "<table", "<!doctype html")
_SPREADSHEET = "urn:schemas-microsoft-com:office:spreadsheet"
_META = re.compile(rb"<meta\b[^>]*?charset\s*=\s*[\"']?\s*([A-Za-z0-9._:-]+)", re.IGNORECASE)
_XML = re.compile(rb"\A\s*<\?xml[^>]*?\bencoding\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']", re.IGNORECASE)
_UTF8 = {"utf-8", "utf8", "unicode-1-1-utf-8"}
_WESTERN = {"windows-1252", "cp1252", "x-cp1252", "iso-8859-1", "iso8859-1", "iso_8859-1", "latin1", "latin-1", "l1",
            "us-ascii", "ascii"}  # fmt: skip
_NAMES = {"utf-8": "UTF-8", "utf-16-le": "UTF-16", "utf-16-be": "UTF-16", "cp1252": "Windows-1252"}
_IGNORED = {"script", "style", "title", "template", "noscript"}  # text a page does not show as cells
_CELLS = {"td", "th"}
_BLOCKS = {"address", "article", "aside", "blockquote", "br", "caption", "center", "dd", "div", "dl", "dt", "fieldset",
           "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "legend", "li",
           "main", "nav", "ol", "p", "pre", "section", "ul"}  # fmt: skip
_DIGITS = re.compile(r"\s*([0-9]+)")


def sniff(blob: bytes) -> str:
    """PAGE for a web page, SPREADSHEET_XML for an Excel 2003 XML file, "" for anything else: what a file
    under a spreadsheet's name is, from its first bytes."""
    head, encoding = blob[:_SNIFF], "utf-8"
    for mark, named in _BOMS:
        if head.startswith(mark):
            head, encoding = head[len(mark) :], named
            break
    text = head.decode(encoding, errors="ignore").lstrip().lower()
    if not text.startswith("<"):
        return ""
    if _SPREADSHEET in text:
        return SPREADSHEET_XML
    return PAGE if any(sign in text for sign in _SIGNS) else ""


def read(blob: bytes) -> Workbook:
    """The page's cells, as one sheet of rows. Raises XlsxRefused, with the reason, for a page it cannot read."""
    key = hashlib.sha256(blob).hexdigest()
    with _LOCK:
        if key in _KEPT:
            _KEPT.move_to_end(key)
            return _KEPT[key]
    book = _read(blob)
    with _LOCK:
        _KEPT[key] = book
        while len(_KEPT) > _KEEP:
            _KEPT.popitem(last=False)
    return book


_KEPT: OrderedDict[str, Workbook] = OrderedDict()  # the last few pages, by SHA-256: a run reads a file more than once
_KEEP = 8
_LOCK = threading.Lock()


def _read(blob: bytes) -> Workbook:
    if len(blob) > xlsx.MAX_BYTES:
        raise XlsxRefused(f"the page is larger than {xlsx.MAX_BYTES // (1024 * 1024)} MB")
    page = _Page()
    page.feed(_decode(blob))
    page.close()
    rows = tuple(Row(number, cells) for number, cells in page.finished() if cells)
    return Workbook((Sheet(1, "", False, rows),))


def _decode(blob: bytes) -> str:
    """The page's text, in the encoding its byte order mark or its own declaration gives (module docstring)."""
    for mark, encoding in _BOMS:
        if blob.startswith(mark):
            return _strict(blob[len(mark) :], encoding, "its byte order mark says")
    found = _META.search(blob[:_PRESCAN]) or _XML.search(blob[:_PRESCAN])
    if found is None:
        try:
            return blob.decode("utf-8")
        except UnicodeDecodeError:
            pass
        try:
            return blob.decode("cp1252")
        except UnicodeDecodeError:
            said = "the page does not say how its text is written, and it is neither UTF-8 nor Windows-1252"
            raise XlsxRefused(said) from None
    named = found.group(1).decode("ascii").strip().lower()
    if named in _UTF8 or named.startswith("utf-16"):  # a page whose declaration reads as ASCII is not UTF-16
        return _strict(blob, "utf-8", "the page says")
    if named in _WESTERN:
        return _strict(blob, "cp1252", "the page says")
    shown = found.group(1).decode("ascii")
    raise XlsxRefused(
        f'the page says its text is written in "{shown}", which ArthTrace does not read: open it in Excel and save '
        "a copy as .xlsx"
    )


def _strict(blob: bytes, encoding: str, said: str) -> str:
    try:
        return blob.decode(encoding)
    except UnicodeDecodeError as exc:
        raise XlsxRefused(f"{said} its text is {_NAMES[encoding]}, but byte {exc.start + 1} is not") from None


@dataclass
class _Table:
    row: dict[int, str] | None = None  # the open row's cells, by column from 0
    number: int = 0  # the open row's number
    cell: list[str] | None = None  # the open cell's text, piece by piece
    column: int = 0  # the open cell's column
    free: int = 0  # the next column a cell may take in the open row
    taken: set[int] = field(default_factory=set)  # columns of the open row a cell above covers
    covered: dict[int, int] = field(default_factory=dict)  # column: rows below the open one a cell covers


class _Page(HTMLParser):
    """The page's rows, in the order they start: each a dict of cells by column (_Table)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[int, str]] = []
        self.tables: list[_Table] = []  # the open tables, innermost last
        self.text: list[str] = []  # text outside a cell since the last block's start or end
        self.ignoring: list[str] = []  # the open elements whose text is not shown, innermost last
        self.cells = 0
        self.characters = 0

    def finished(self) -> list[tuple[int, tuple[str, ...]]]:
        """Each row's number and its cells, from column A to the last that holds anything."""
        done = []
        for number, row in enumerate(self.rows, start=1):
            last = max((column for column, text in row.items() if text), default=-1)
            done.append((number, tuple(row.get(column, "") for column in range(last + 1))))
        return done

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.ignoring:
            if tag in _IGNORED:
                self.ignoring.append(tag)
            return
        if tag in _IGNORED:
            self.ignoring.append(tag)
        elif tag == "table":
            self._break()
            if len(self.tables) >= MAX_DEPTH:
                raise XlsxRefused(f"the page nests tables more than {MAX_DEPTH} deep")
            self.tables.append(_Table())
        elif tag == "tr" and self.tables:
            self._end_row(self.tables[-1])
            self._flush()
            self._start_row(self.tables[-1])
        elif tag in _CELLS and self.tables:
            self._start_cell(self.tables[-1], dict(attrs))
        elif tag in _BLOCKS or tag in _CELLS or tag == "tr":
            self._break()

    def handle_endtag(self, tag: str) -> None:
        if self.ignoring:
            if tag == self.ignoring[-1]:
                self.ignoring.pop()
            return
        if tag == "table" and self.tables:
            self._end_row(self.tables.pop())
            self._break()
        elif tag == "tr" and self.tables:
            self._end_row(self.tables[-1])
        elif tag in _CELLS and self.tables:
            self._end_cell(self.tables[-1])
        elif tag in _BLOCKS or tag in _CELLS or tag == "tr":
            self._break()

    def handle_data(self, data: str) -> None:
        if self.ignoring:
            return
        table = self.tables[-1] if self.tables else None
        (table.cell if table is not None and table.cell is not None else self.text).append(data)

    def close(self) -> None:
        super().close()
        while self.tables:
            self._end_row(self.tables.pop())
        self._flush()

    def _break(self) -> None:
        """A block starts or ends: a space inside a cell; outside one, the text so far is a row of its own."""
        table = self.tables[-1] if self.tables else None
        if table is not None and table.cell is not None:
            table.cell.append(" ")
        else:
            self._flush()

    def _flush(self) -> None:
        text = _shown("".join(self.text))
        self.text.clear()
        if text:
            row = self._new_row()
            row[0] = self._counted(text, len(self.rows))

    def _new_row(self) -> dict[int, str]:
        if len(self.rows) >= xlsx.MAX_ROW:
            raise XlsxRefused(f"the page has more than {xlsx.MAX_ROW:,} rows, Excel's last row")
        row: dict[int, str] = {}
        self.rows.append(row)
        return row

    def _start_row(self, table: _Table) -> None:
        table.row, table.number = self._new_row(), len(self.rows)
        table.taken = {column for column, left in table.covered.items() if left > 0}
        table.covered = {column: left - 1 for column, left in table.covered.items() if left > 1}
        table.free = 0

    def _end_row(self, table: _Table) -> None:
        self._end_cell(table)
        table.row = None

    def _start_cell(self, table: _Table, attrs: dict[str, str | None]) -> None:
        self._end_cell(table)
        if table.row is None:
            self._flush()
            self._start_row(table)
        column = table.free
        while column in table.taken:
            column += 1
        across = min(max(_span(attrs.get("colspan")), 1), MAX_SPAN)
        down = max(_span(attrs.get("rowspan")), 1)
        if column + across > xlsx.MAX_COLUMN:
            last = xlsx.column_name(xlsx.MAX_COLUMN)
            raise XlsxRefused(f"row {table.number} reaches past column {last}, Excel's last")
        self.cells += across
        if self.cells > xlsx.MAX_CELLS:
            raise XlsxRefused(f"the page has more than {xlsx.MAX_CELLS:,} cells")
        if down > 1:
            for spanned in range(column, column + across):
                table.covered[spanned] = max(table.covered.get(spanned, 0), down - 1)
        table.column, table.free, table.cell = column, column + across, []

    def _end_cell(self, table: _Table) -> None:
        if table.cell is None or table.row is None:
            table.cell = None
            return
        text = _shown("".join(table.cell))
        table.cell = None
        if text:
            table.row[table.column] = self._counted(text, table.number)

    def _counted(self, text: str, number: int) -> str:
        if len(text) > xlsx.MAX_TEXT:
            raise XlsxRefused(f"a cell in row {number} holds more than {xlsx.MAX_TEXT:,} characters, Excel's limit")
        self.characters += len(text)
        if self.characters > xlsx.MAX_CHARACTERS:
            raise XlsxRefused(f"the page holds more than {xlsx.MAX_CHARACTERS:,} characters")
        return text


def _shown(text: str) -> str:
    """Text as a page shows it: each run of spaces, line breaks and no-break spaces as one space, none at either end."""
    return " ".join(text.split())


def _span(value: str | None) -> int:
    """A colspan or rowspan as browsers read it: the digits it starts with; 1 when it has none."""
    found = _DIGITS.match(value or "")
    return int(found.group(1)[:6]) if found else 1
