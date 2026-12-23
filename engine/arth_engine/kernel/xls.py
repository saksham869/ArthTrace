"""Cells from Excel 97-2003 workbooks (.xls), with the sheet and row each came from (a kernel tool).

xlrd, an open-source reader of the binary format Excel wrote before 2007, takes the file apart; what
each cell means is ArthTrace's, the same as for an .xlsx workbook (kernel/xlsx.py): text as stored, a
number to Excel's 15 significant digits, a date as YYYY-MM-DD in either of Excel's date systems, TRUE
and FALSE, and errors such as #N/A as Excel shows them. A number format decides whether a number is a
date by the same rules (xlsx.shape), and a formula reads as the result Excel saved with it. read()
gives the same Workbook as xlsx.read(), so a template or a map reads either form alike.

Refused, with the reason: a workbook locked with a password; an OLE file that holds no workbook, such
as an .xlsx locked with a password or a Word file; a duration ([h]:mm); a date Excel's calendar does
not have, such as 29 February 1900; and a file larger than xlsx.MAX_BYTES, or of more than
xlsx.MAX_CELLS cells or xlsx.MAX_CHARACTERS characters. A file xlrd cannot take apart is refused
whatever went wrong inside it. Nothing in the file is run: xlrd reads no macros, and the warnings it
would print are kept from the screen, so no cell's text reaches a log.
"""
from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict

import xlrd

from . import xlsx
from .xlsx import Row, Sheet, Workbook, XlsxRefused

LOCKED = (
    "the workbook is locked with a password: ArthTrace does not unlock workbooks, so open it in Excel and "
    "save a copy without a password"
)
NOT_A_WORKBOOK = (
    "an Office file that holds no Excel 97-2003 workbook, such as an .xlsx workbook locked with a password: "
    "open it in Excel and save a copy as .xlsx without a password"
)
DAMAGED = "the file is damaged, or is not an Excel 97-2003 workbook: open it in Excel and save a copy as .xlsx"
_KEPT: OrderedDict[str, Workbook] = OrderedDict()  # the last few workbooks read: a run reads one file more than once
_KEEP = 8
_LOCK = threading.Lock()


def read(blob: bytes) -> Workbook:
    """The cells of a workbook, by sheet and row. Raises XlsxRefused, with the reason, for one it cannot read."""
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


def _read(blob: bytes) -> Workbook:
    if len(blob) > xlsx.MAX_BYTES:
        raise XlsxRefused(f"the workbook is larger than {xlsx.MAX_BYTES // (1024 * 1024)} MB")
    try:
        book = xlrd.open_workbook(file_contents=blob, formatting_info=True, ragged_rows=True, logfile=io.StringIO(),
                                  verbosity=0)  # fmt: skip
    except xlrd.XLRDError as exc:
        said = str(exc)
        if "encrypted" in said.lower():
            raise XlsxRefused(LOCKED) from None
        if "Can't find workbook in OLE2" in said:
            raise XlsxRefused(NOT_A_WORKBOOK) from None
        raise XlsxRefused(f"{DAMAGED} ({said[:120]})") from None
    except Exception as exc:  # noqa: BLE001 -- a damaged file can fail anywhere inside xlrd; none is read in part
        raise XlsxRefused(f"{DAMAGED} ({type(exc).__name__})") from None
    try:
        return _workbook(book)
    finally:
        book.release_resources()


def _workbook(book: xlrd.book.Book) -> Workbook:
    shapes = [xlsx.shape(_code(book, style.format_key), style.format_key) for style in book.xf_list]
    date1904 = book.datemode == 1
    sheets: list[Sheet] = []
    cells = characters = 0
    for number, sheet in enumerate(book.sheets(), start=1):
        rows: list[Row] = []
        for index in range(sheet.nrows):
            values: list[str] = []
            for column in range(sheet.row_len(index)):
                try:
                    text = _cell(sheet.cell(index, column), shapes, date1904)
                except ValueError as bad:
                    place = f"{xlsx.column_name(column + 1)}{index + 1}"
                    raise XlsxRefused(f'sheet "{sheet.name}", cell {place}: {bad}') from None
                if text:
                    values.extend([""] * (column - len(values)))
                    values.append(text)
                    characters += len(text)
            cells += len(values)
            if cells > xlsx.MAX_CELLS:
                raise XlsxRefused(f"the workbook holds more than {xlsx.MAX_CELLS:,} cells")
            if characters > xlsx.MAX_CHARACTERS:
                raise XlsxRefused(f"the workbook holds more than {xlsx.MAX_CHARACTERS:,} characters of text")
            if values:
                rows.append(Row(index + 1, tuple(values)))
        sheets.append(Sheet(number, sheet.name, sheet.visibility != 0, tuple(rows)))
    return Workbook(tuple(sheets))


def _code(book: xlrd.book.Book, key: int) -> str | None:
    """A cell style's number format code, as the file or Excel's built-in list gives it."""
    found = book.format_map.get(key)
    return found.format_str if found is not None else None


def _cell(cell: xlrd.sheet.Cell, shapes: list[str], date1904: bool) -> str:
    """One cell's text, as xlsx.read() gives the same cell; "" for an empty one. Raises ValueError."""
    kind = cell.ctype
    if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    if kind == xlrd.XL_CELL_TEXT:
        if len(cell.value) > xlsx.MAX_TEXT:
            raise ValueError(f"more than {xlsx.MAX_TEXT:,} characters, more than Excel holds in a cell")
        return cell.value
    if kind == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if cell.value else "FALSE"
    if kind == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(cell.value, f"#ERROR({cell.value})")
    if kind in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE):  # the style decides a date, as for .xlsx, not xlrd
        shape = shapes[cell.xf_index] if 0 <= cell.xf_index < len(shapes) else ""
        return xlsx.number_cell(cell.value, shape, date1904)
    raise ValueError(f"a cell of a kind this reader does not know ({kind})")
