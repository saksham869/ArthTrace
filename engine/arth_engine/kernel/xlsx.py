"""Cells from Excel workbooks (.xlsx), with the sheet and row each came from (a kernel tool).

read() turns a workbook into its sheets, in the order of their tabs, and each sheet's rows that hold
anything, numbered as Excel numbers them. A row's cells run from column A to the last one that holds
anything, each as text:

    text            as it is stored
    a number        as the file writes it, to Excel's 15 significant digits: 2350.4, -12, 0.000125
    a date          2025-04-01, or 2025-04-01T10:30:00 when the cell holds a time as well; a time alone, 10:30:00
    TRUE, FALSE     and errors such as #N/A, as Excel shows them
    a formula       the result Excel saved with it, read the same way

Excel keeps a number in binary, to 15 significant digits of precision. A number typed in, or
written by a program, has at most 15 and is read exactly as written. Binary arithmetic can leave a
longer one behind (0.1 + 0.2 is stored as 0.30000000000000004), which Excel shows to 15 digits, and
so does this reader: 0.3. A stored number that falls exactly halfway at the 15th digit is refused,
not rounded either way. A whole number of 16 digits, such as a card number kept as a number, is
exact in binary and read in full, although Excel shows only 15 of its digits. Nothing here
calculates with these numbers: each is only written out as a decimal.

A number format changes how Excel shows a number, not the number, so it is not applied: 2350.456
shown as 2,350.46 reads 2350.456, and the adapter decides what an extra digit means. A date format
is what makes a number a date, so it is read, in both of Excel's date systems (1900 and 1904).

Refused, with the reason: a file that is not an Excel workbook; an Excel 97-2003 file (.xls), which
kernel/xls.py reads through the same rules (shape() and number_cell()), or a workbook locked with a
password, neither of which is a zip; a binary workbook (.xlsb); a formula
with no saved result (a program wrote the file without calculating it: open it in Excel or
LibreOffice and save it); a date Excel's calendar does not have, such as 29 February 1900; a
duration ([h]:mm); and a file this reader will not unpack: larger than MAX_BYTES, of more than
MAX_PARTS parts, MAX_UNPACKED bytes unpacked or MAX_CELLS cells, with a part that declares a document
type (<!DOCTYPE, where entity tricks hide), or with a part not in UTF-8.

Only the parts that hold cells are unpacked: the list of sheets, each sheet, the shared strings and
the styles that say which numbers are dates. Macros, pictures, comments and the rest are never
read, and nothing in the file is run. The same bytes always give the same cells.
"""
from __future__ import annotations

import functools
import hashlib
import io
import math
import posixpath
import re
import struct
import threading
import zipfile
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal, localcontext
from urllib.parse import unquote
from xml.etree import ElementTree

from ..errors import ArthError

MAX_BYTES = 20 * 1024 * 1024  # the workbook file
MAX_PARTS = 2_000  # entries in its zip
MAX_UNPACKED = 100 * 1024 * 1024  # the parts read, unpacked, all together
MAX_CELLS = 2_000_000  # over every sheet, counting the empty cells a row's width takes up
MAX_CHARACTERS = 100_000_000  # the text of every cell, all together
MAX_TEXT = 32_767  # Excel's own limit on one cell's text
MAX_ROW, MAX_COLUMN = 1_048_576, 16_384  # Excel's last row and column (XFD)
DIGITS = 15  # Excel's precision: the significant digits it keeps and shows
WHOLE = 2**53  # below this, every whole number is exact in binary
SMALLEST = Decimal("1e-20")  # a smaller number, other than zero, is refused rather than written out in full

OLD = (
    "an Excel 97-2003 workbook (.xls) or a workbook locked with a password: ArthTrace reads .xlsx files, "
    "so open it in Excel and save a copy as .xlsx without a password"
)
UNSAVED = (
    "the formula has no saved result: open the workbook in Excel or LibreOffice and save it, "
    "so each formula keeps its result"
)

DATE, TIME, DATETIME, ELAPSED = "date", "time", "datetime", "elapsed"  # what a number format makes a number
_BUILTIN = {
    **{number: DATE for number in (14, 15, 16, 17, 27, 28, 29, 30, 31, 36, 50, 51, 52, 53, 54, 57, 58)},
    **{number: TIME for number in (18, 19, 20, 21, 32, 33, 34, 35, 45, 47, 55, 56)},
    22: DATETIME,
    46: ELAPSED,
}  # ECMA-376 Part 1, 18.8.30: the built-in formats a workbook names by number alone

_ZIP = b"PK\x03\x04"
_OLE = bytes.fromhex("d0cf11e0a1b11ae1")
_END = b"PK\x05\x06"  # the zip's end of central directory record
_MAIN = (
    "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "http://purl.oclc.org/ooxml/spreadsheetml/main",  # Strict Open XML
)
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,4})?")
_REF = re.compile(r"([A-Za-z]{1,3})([1-9][0-9]{0,6})")
_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
_DECLARED = re.compile(rb"\A(?:\xef\xbb\xbf)?\s*<\?xml[^>]*?\sencoding\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']")
_UTF8 = (b"utf-8", b"utf8", b"us-ascii", b"ascii")
_LITERAL = re.compile(r'"[^"]*"|\\.|_.|\*.')  # quoted text, an escaped character, padding and fill in a format
_BRACKET = re.compile(r"\[[^\]]*\]")  # a colour, a condition or a locale in a format
_LAPSE = re.compile(r"\[(?:h+|m+|s+)\]", re.IGNORECASE)  # [h]:mm and the like: a duration


class XlsxRefused(ArthError):
    """A workbook ArthTrace cannot read, and why."""


class _Bad(Exception):
    """A cell that cannot be read, and why; its row names the sheet and cell, so no cell builds that text."""


@dataclass(frozen=True)
class Row:
    number: int  # Excel's row number, from 1
    cells: tuple[str, ...]  # columns A, B, ... to the last that holds anything; "" for an empty cell

    def cell(self, index: int) -> str:
        """The cell in column index (0 for A), "" when it is empty."""
        return self.cells[index] if index < len(self.cells) else ""


@dataclass(frozen=True)
class Sheet:
    number: int  # from 1, in the order of the workbook's tabs
    name: str
    hidden: bool  # hidden in Excel
    rows: tuple[Row, ...]  # top to bottom; only the rows that hold something


@dataclass(frozen=True)
class Workbook:
    sheets: tuple[Sheet, ...]

    def with_cells(self) -> tuple[Sheet, ...]:
        """The sheets that hold anything."""
        return tuple(sheet for sheet in self.sheets if sheet.rows)


def is_zip(blob: bytes) -> bool:
    """True for a zip, as every .xlsx is. Whether it holds a workbook is read() to say."""
    return blob[:4] == _ZIP


def is_ole(blob: bytes) -> bool:
    """True for an OLE file: an Excel 97-2003 workbook, or any Office file locked with a password."""
    return blob[:8] == _OLE


def column_name(index: int) -> str:
    """A column's letters: 1 is A, 27 is AA."""
    letters = ""
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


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


def forget() -> None:
    """Drops the kept workbooks, so the next read parses again."""
    with _LOCK:
        _KEPT.clear()


# Detection and parsing read the same file more than once, so the last few workbooks are kept, by the
# file's SHA-256 (never the file itself).
_KEPT: OrderedDict[str, Workbook] = OrderedDict()
_KEEP = 8
_LOCK = threading.Lock()


def _read(blob: bytes) -> Workbook:
    if is_ole(blob):
        raise XlsxRefused(OLD)
    if not is_zip(blob):
        raise XlsxRefused("not an Excel workbook (.xlsx)")
    if len(blob) > MAX_BYTES:
        raise XlsxRefused(f"the workbook is larger than {MAX_BYTES // 2**20} MB")
    _count_parts(blob)
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, NotImplementedError, struct.error, OSError) as exc:
        raise XlsxRefused("the workbook's zip cannot be read") from exc
    with archive:
        return _Book(_Package(archive)).read()


def _count_parts(blob: bytes) -> None:
    """Refuses a zip that lists more than MAX_PARTS parts, before the zip library reads the list. The end
    record is found as the library finds it: at the very end, or the last one in the final 64 KiB."""
    at = len(blob) - 22 if blob[-22:-18] == _END else blob.rfind(_END, max(0, len(blob) - 65_557))
    if at < 0 or at + 22 > len(blob):
        raise XlsxRefused("the workbook's zip cannot be read")
    total = struct.unpack("<H", blob[at + 10 : at + 12])[0]
    locator = at - 20
    if total == 0xFFFF and locator >= 0 and blob[locator : locator + 4] == b"PK\x06\x07":  # zip64
        offset = struct.unpack("<Q", blob[locator + 8 : locator + 16])[0]
        if blob[offset : offset + 4] == b"PK\x06\x06":
            total = struct.unpack("<Q", blob[offset + 32 : offset + 40])[0]
    if total > MAX_PARTS:
        raise XlsxRefused(f"the workbook's zip holds more than {MAX_PARTS} parts")


class _Package:
    """The zip's parts, by name in any case. Everything unpacked counts towards MAX_UNPACKED."""

    def __init__(self, archive: zipfile.ZipFile):
        self.archive = archive
        self.parts: dict[str, zipfile.ZipInfo] = {}
        infos = archive.infolist()
        if len(infos) > MAX_PARTS:
            raise XlsxRefused(f"the workbook's zip holds more than {MAX_PARTS} parts")
        for info in infos:
            key = info.filename.lower()
            if key in self.parts:
                raise XlsxRefused(f"the workbook's zip holds {info.filename} twice")
            self.parts[key] = info
        self.unpacked = 0

    def has(self, name: str) -> bool:
        return name.lower() in self.parts

    def raw(self, name: str) -> bytes:
        info = self.parts.get(name.lower())
        if info is None:
            raise XlsxRefused(f"the workbook names a part it does not hold ({name})")
        if info.flag_bits & 0x1:
            raise XlsxRefused("the workbook's zip is encrypted")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise XlsxRefused("the workbook's zip is compressed in a way Excel does not use")
        self.unpacked += info.file_size
        if self.unpacked > MAX_UNPACKED:
            raise XlsxRefused(f"the workbook unpacks to more than {MAX_UNPACKED // 2**20} MB")
        try:
            data = self.archive.read(info)
        except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, NotImplementedError, RuntimeError, OSError) as exc:
            raise XlsxRefused(f"the workbook's part {name} is damaged") from exc
        if len(data) != info.file_size:
            raise XlsxRefused(f"the workbook's part {name} is damaged")
        return data

    def xml(self, name: str) -> bytes:
        """A part's XML, refused unless it is UTF-8 and declares no document type."""
        data = self.raw(name)
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            raise XlsxRefused(f"the workbook's part {name} is not UTF-8")
        declared = _DECLARED.match(data)
        if declared and declared.group(1).lower() not in _UTF8:
            raise XlsxRefused(f"the workbook's part {name} is not UTF-8")
        if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            raise XlsxRefused(f"the workbook's part {name} declares a document type, which a workbook never needs")
        return data

    def tree(self, name: str) -> ElementTree.Element:
        try:
            return ElementTree.fromstring(self.xml(name))
        except ElementTree.ParseError as exc:
            raise XlsxRefused(f"the workbook's part {name} is not well-formed XML") from exc

    def relations(self, source: str) -> dict[str, tuple[str, str]]:
        """A part's relationships: each id's type and the part it points at. Links outside the file are left out."""
        folder, base = posixpath.split(source)
        rels = posixpath.join(folder, "_rels", base + ".rels")
        if not self.has(rels):
            return {}
        found: dict[str, tuple[str, str]] = {}
        for item in self.tree(rels):
            if _split(item.tag)[1] != "Relationship" or item.get("TargetMode") == "External":
                continue
            target = _resolve(folder, item.get("Target", ""))
            if target is not None and item.get("Id"):
                found[item.get("Id", "")] = (item.get("Type", ""), target)
        return found


def _resolve(folder: str, target: str) -> str | None:
    """A relationship's target as a part name: from the zip's root when it starts with /, else from folder."""
    target = unquote(target)
    path = target[1:] if target.startswith("/") else posixpath.join(folder, target)
    path = posixpath.normpath(path)
    return None if path in (".", "..") or path.startswith("../") or path.startswith("/") else path


def _split(tag: str) -> tuple[str, str]:
    """An XML name's namespace and local name."""
    if tag.startswith("{"):
        namespace, _, local = tag[1:].partition("}")
        return namespace, local
    return "", tag


class _Tags:
    """The element names of one SpreadsheetML namespace."""

    def __init__(self, namespace: str):
        for local in ("sheets", "sheet", "workbookPr", "sheetData", "row", "c", "v", "f", "t", "r", "rPh",
                      "si", "numFmts", "numFmt", "cellXfs", "xf"):  # fmt: skip
            setattr(self, local, f"{{{namespace}}}{local}")
        self.inline = f"{{{namespace}}}is"  # "is" is a Python keyword


class _Book:
    def __init__(self, package: _Package):
        self.package = package
        self.cells = 0
        self.characters = 0

    def read(self) -> Workbook:
        package = self.package
        office = next((part for kind, part in package.relations("").values() if kind.endswith("/officeDocument")), None)
        if office is None and package.has("xl/workbook.xml"):
            office = "xl/workbook.xml"  # a writer that left out the package's relationships; where Excel puts it
        if office is None:
            if package.has("mimetype") and b"spreadsheet" in package.raw("mimetype")[:200]:
                raise XlsxRefused("an OpenDocument spreadsheet (.ods): ArthTrace reads .xlsx files, so save a copy as .xlsx")
            raise XlsxRefused("not an Excel workbook (.xlsx): the zip holds no workbook")
        if office.lower().endswith(".bin"):
            raise XlsxRefused("an Excel binary workbook (.xlsb): ArthTrace reads .xlsx files, so save a copy as .xlsx")
        root = package.tree(office)
        namespace, local = _split(root.tag)
        if local != "workbook" or namespace not in _MAIN:
            raise XlsxRefused("not an Excel workbook (.xlsx): the zip holds another kind of document")
        tags = _Tags(namespace)
        properties = root.find(tags.workbookPr)
        self.date1904 = properties is not None and properties.get("date1904", "").lower() in ("1", "true")
        relations = package.relations(office)
        parts = {kind.rsplit("/", 1)[-1]: part for kind, part in relations.values()}
        self.strings = self._strings(parts["sharedStrings"]) if "sharedStrings" in parts else ()
        self.forms = self._styles(parts["styles"]) if "styles" in parts else ()
        listed = root.find(tags.sheets)
        sheets = []
        tabs = [item for item in (listed if listed is not None else ()) if item.tag == tags.sheet]
        for number, item in enumerate(tabs, start=1):
            name = item.get("name") or f"Sheet{number}"
            target = relations.get(_relationship_id(item) or "")
            if target is None:
                raise XlsxRefused(f'the workbook lists sheet "{name}" but does not hold it')
            hidden = item.get("state", "visible") in ("hidden", "veryHidden")
            sheets.append(Sheet(number, name, hidden, self._rows(target[1], name)))
        if not sheets:
            raise XlsxRefused("the workbook has no sheets")
        return Workbook(tuple(sheets))

    def _strings(self, part: str) -> tuple[str, ...]:
        """The shared strings, in order: each one's text runs joined, without its phonetic guide."""
        found: list[str] = []
        root = tags = None
        try:
            for event, element in ElementTree.iterparse(io.BytesIO(self.package.xml(part)), events=("start", "end")):
                if root is None:
                    root = element
                    namespace, local = _split(element.tag)
                    if local != "sst" or namespace not in _MAIN:
                        raise XlsxRefused("the workbook's shared strings cannot be read")
                    tags = _Tags(namespace)
                    continue
                if event == "end" and element.tag == tags.si:
                    found.append(_text(element, tags))
                    if len(found) > MAX_CELLS:
                        raise XlsxRefused(f"the workbook holds more than {MAX_CELLS:,} strings")
                    root.clear()
        except ElementTree.ParseError as exc:
            raise XlsxRefused("the workbook's shared strings are not well-formed XML") from exc
        return tuple(found)

    def _styles(self, part: str) -> tuple[str, ...]:
        """What each cell style's number format makes a number: DATE, TIME, DATETIME, ELAPSED, or "" for a number."""
        root = self.package.tree(part)
        namespace, local = _split(root.tag)
        if local != "styleSheet" or namespace not in _MAIN:
            raise XlsxRefused("the workbook's styles cannot be read")
        tags = _Tags(namespace)
        listed, styles = root.find(tags.numFmts), root.find(tags.cellXfs)
        try:
            codes = {int(item.get("numFmtId", "")): item.get("formatCode", "")
                     for item in (listed if listed is not None else ()) if item.tag == tags.numFmt}  # fmt: skip
            numbers = [int(item.get("numFmtId", "0"))
                       for item in (styles if styles is not None else ()) if item.tag == tags.xf]  # fmt: skip
        except ValueError as exc:
            raise XlsxRefused("the workbook's styles cannot be read") from exc
        return tuple(shape(codes.get(number), number) for number in numbers)

    def _rows(self, part: str, sheet: str) -> tuple[Row, ...]:
        if not self.package.has(part):
            raise XlsxRefused(f'the workbook lists sheet "{sheet}" but does not hold it')
        rows: list[Row] = []
        tags = data = None
        last = 0
        try:
            for event, element in ElementTree.iterparse(io.BytesIO(self.package.xml(part)), events=("start", "end")):
                if tags is None:
                    namespace, _ = _split(element.tag)
                    if namespace not in _MAIN:
                        raise XlsxRefused(f'sheet "{sheet}" is a kind of sheet this reader does not know')
                    tags = _Tags(namespace)
                    continue
                if event == "start":
                    if element.tag == tags.sheetData:
                        data = element
                    continue
                if element.tag != tags.row or data is None:
                    continue
                row = self._row(element, last, sheet, tags)
                last = row.number
                if row.cells:
                    rows.append(row)
                data.clear()
        except ElementTree.ParseError as exc:
            raise XlsxRefused(f'sheet "{sheet}" is not well-formed XML') from exc
        return tuple(rows)

    def _row(self, element: ElementTree.Element, last: int, sheet: str, tags: _Tags) -> Row:
        given = element.get("r")
        if given is None:
            number = last + 1
        elif given.isdigit() and 1 <= int(given) <= MAX_ROW:
            number = int(given)
        else:
            raise XlsxRefused(f'sheet "{sheet}": {given!r} is not a row number')
        if number <= last or number > MAX_ROW:
            raise XlsxRefused(f'sheet "{sheet}": row {number} comes after row {last}, so the rows are out of order')
        cells: list[str] = []
        column = 0
        for cell in element:
            if cell.tag != tags.c:
                continue
            reference = cell.get("r")
            if reference is None:
                column += 1
            else:
                at = _REF.fullmatch(reference)
                place = _column(at.group(1).upper()) if at else 0
                if at is None or int(at.group(2)) != number or not 1 <= place <= MAX_COLUMN:
                    raise XlsxRefused(f'sheet "{sheet}", row {number}: {reference!r} is not a cell of this row')
                if place <= column:
                    raise XlsxRefused(f'sheet "{sheet}", row {number}: the cells are out of order at {reference}')
                column = place
            if column > MAX_COLUMN:
                raise XlsxRefused(f'sheet "{sheet}", row {number}: more cells than Excel has columns')
            try:
                text = self._cell(cell, tags)
            except _Bad as bad:
                raise XlsxRefused(f'sheet "{sheet}", cell {column_name(column)}{number}: {bad}') from None
            if text:
                cells.extend([""] * (column - 1 - len(cells)))
                cells.append(text)
                self.characters += len(text)
        self.cells += len(cells)
        if self.cells > MAX_CELLS:
            raise XlsxRefused(f"the workbook holds more than {MAX_CELLS:,} cells")
        if self.characters > MAX_CHARACTERS:
            raise XlsxRefused(f"the workbook holds more than {MAX_CHARACTERS:,} characters of text")
        return Row(number, tuple(cells))

    def _cell(self, cell: ElementTree.Element, tags: _Tags) -> str:
        """One cell's text, as the module docstring describes; "" for an empty cell. Raises _Bad."""
        value = formula = inline = None
        for child in cell:
            if child.tag == tags.v:
                value = child
            elif child.tag == tags.f:
                formula = child
            elif child.tag == tags.inline:
                inline = child
        kind = cell.get("t", "n")
        if kind == "inlineStr":
            if inline is None:  # a writer that put the text in v
                return _checked(_unescape(value.text or "")) if value is not None else ""
            return _checked(_text(inline, tags))
        if value is None or (kind != "str" and not (value.text or "").strip()):
            # Only a formula whose result is text can save an empty result (type str); an empty v under any
            # other formula means the file was written without calculating it.
            if formula is not None:
                raise _Bad(UNSAVED)
            return ""
        raw = (value.text or "").strip() if kind != "str" else value.text or ""
        if kind == "s":
            if not raw.isdigit() or int(raw) >= len(self.strings):
                raise _Bad("the cell points at a shared string the workbook does not hold")
            return _checked(self.strings[int(raw)])
        if kind == "str":
            return _checked(_unescape(raw))
        if kind == "b":
            if raw not in ("0", "1"):
                raise _Bad(f"{raw[:40]!r} is not TRUE or FALSE")
            return "TRUE" if raw == "1" else "FALSE"
        if kind == "e":
            return _checked(raw)
        if kind == "d":
            return _iso(raw)
        if kind != "n":
            raise _Bad(f"a cell of type {kind[:20]!r}, which this reader does not know")
        style = cell.get("s", "0")
        if not style.isdigit() or (self.forms and int(style) >= len(self.forms)):
            raise _Bad("the cell's style is not in the workbook")
        shape = self.forms[int(style)] if self.forms else ""
        if shape == ELAPSED:
            raise _Bad("the cell is a duration ([h]:mm), which ArthTrace does not read")
        exact = _exact(raw)
        return _when(exact, shape, self.date1904, raw) if shape else _number(exact, raw)


@functools.lru_cache(maxsize=4096)
def _column(letters: str) -> int:
    """A column's number from its letters: A is 1, AA is 27. The same few letters come on every row."""
    return sum((ord(char) - 64) * 26**power for power, char in enumerate(reversed(letters)))


def _relationship_id(element: ElementTree.Element) -> str | None:
    for key, value in element.attrib.items():
        namespace, local = _split(key)
        if local == "id" and namespace.endswith("/relationships"):
            return value
    return None


def _text(node: ElementTree.Element, tags: _Tags) -> str:
    """A string's text: its own t, or the t of each run, joined; a phonetic guide (rPh) is left out."""
    parts: list[str] = []
    for child in node:
        if child.tag == tags.t:
            parts.append(child.text or "")
        elif child.tag == tags.r:
            parts.extend(part.text or "" for part in child if part.tag == tags.t)
    return _unescape("".join(parts))


def _unescape(text: str) -> str:
    """Excel writes a character XML cannot hold, such as a carriage return, as _x000D_; this gives it back.
    _x005F_ is the underscore itself, so _x005F_x000D_ stays the text _x000D_."""
    if "_x" not in text:
        return text

    def one(found: re.Match[str]) -> str:
        code = int(found.group(1), 16)
        return found.group(0) if 0xD800 <= code <= 0xDFFF else chr(code)

    return _ESCAPE.sub(one, text)


def _checked(text: str) -> str:
    if len(text) > MAX_TEXT:
        raise _Bad(f"more than {MAX_TEXT:,} characters, more than Excel holds in a cell")
    return text


def _exact(raw: str) -> Decimal:
    """A stored number's exact value: as written when it has at most 15 significant digits, else the binary
    number Excel holds, exactly, which can only be learned by reading the text as Excel does."""
    if not _NUMBER.fullmatch(raw):
        raise _Bad(f"{raw[:40]!r} is not a number")
    written = Decimal(raw)
    digits = written.as_tuple().digits
    significant = len(digits)
    while significant and digits[significant - 1] == 0:
        significant -= 1
    if significant <= DIGITS:
        return written
    binary = float(raw)  # the one use of a float: the binary number the text names, to be written out exactly
    if binary in (float("inf"), float("-inf")):
        raise _Bad(f"{raw} is larger than Excel holds")
    return Decimal(binary)


def _number(exact: Decimal, raw: str) -> str:
    """A stored number as Excel shows it, written out in full: to 15 significant digits, or every digit of a
    whole number too long for Excel to show but exact in binary."""
    if exact.is_zero():
        return "0"
    if abs(exact) >= 10**DIGITS:
        if exact == exact.to_integral_value() and abs(exact) < WHOLE:
            return str(int(exact))
        raise _Bad(f"{raw} has more digits than Excel keeps")
    if abs(exact) < SMALLEST:
        raise _Bad(f"{raw} is too small to write out in full")
    with localcontext() as context:
        context.prec = 1_000  # wide enough to hold every binary number in range exactly
        unit = Decimal(1).scaleb(exact.adjusted() - DIGITS + 1)
        if abs(exact - exact.quantize(unit, rounding=ROUND_DOWN)) * 2 == unit:
            raise _Bad(f"{raw} falls exactly halfway at Excel's 15th digit, so it is not rounded either way")
        shown = exact.quantize(unit, rounding=ROUND_HALF_EVEN).normalize()
    return format(shown, "f")


def _when(exact: Decimal, shape: str, date1904: bool, raw: str) -> str:
    """A number under a date or time format, as ISO 8601: the date, the time of day, or both."""
    if exact < 0:
        raise _Bad(f"{raw} is before the first day of Excel's calendar")
    if exact >= 3_000_000:  # past 9999 in either date system
        raise _Bad(f"{raw} is after 31 December 9999, the last day of Excel's calendar")
    days = whole = int(exact)
    with localcontext() as context:
        context.prec = 1_000
        milliseconds = int(((exact - days) * 86_400_000).to_integral_value(rounding=ROUND_HALF_EVEN))
    if milliseconds == 86_400_000:  # a hair before midnight, stored in binary: midnight, the next day
        days, milliseconds = days + 1, 0
    if milliseconds % 1000:
        raise _Bad("the time has a fraction of a second, which ArthTrace does not read")
    seconds = milliseconds // 1000
    clock = f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
    if shape == TIME and whole == 0:  # a time of day alone
        return clock
    day = _day(days, date1904).isoformat()
    return day if shape == DATE and seconds == 0 else f"{day}T{clock}"


def _day(days: int, date1904: bool) -> date:
    """A date serial as a day, in the 1904 system or the 1900 one, where Excel counts 29 February 1900."""
    if date1904:
        start = date(1904, 1, 1)
    elif days == 0:
        raise _Bad("0 is the day before Excel's calendar starts")
    elif days == 60:
        raise _Bad("60 is 29 February 1900, a day Excel counts but the calendar never had")
    else:
        start = date(1899, 12, 31) if days < 60 else date(1899, 12, 30)
    try:
        return start + timedelta(days=days)
    except OverflowError as exc:
        raise _Bad(f"{days} is after 31 December 9999, the last day of Excel's calendar") from exc


def _iso(raw: str) -> str:
    """A date cell stored as ISO 8601 text (type d), as the same day or day and time."""
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise _Bad(f"{raw[:40]!r} is not a date") from exc
    if moment.tzinfo is not None or moment.microsecond:
        raise _Bad(f"{raw[:40]!r} has a time zone or a fraction of a second, which ArthTrace does not read")
    return moment.date().isoformat() if moment.time() == moment.min.time() else moment.isoformat()


def shape(code: str | None, number: int) -> str:
    """What a cell style's number format makes a number: its format code's form(), or, for a format the file
    names by number alone, Excel's built-in one (DATE, TIME, DATETIME, ELAPSED, or "" for a number)."""
    return form(code) if code is not None else _BUILTIN.get(number, "")


def number_cell(value: float, kind: str, date1904: bool) -> str:
    """A number stored in binary, as read() gives a number cell whose format has this shape ("" for a plain
    number): to Excel's 15 significant digits, or as a date or time. The reader of Excel 97-2003 workbooks
    (kernel/xls.py) reads every number through this, so both forms read a cell alike. Raises ValueError
    with the reason."""
    said = repr(value)
    try:
        if kind == ELAPSED:
            raise _Bad("the cell is a duration ([h]:mm), which ArthTrace does not read")
        if not math.isfinite(value):
            raise _Bad(f"{said} is not a number")
        exact = Decimal(value)  # the binary number exactly, as _exact() learns it for a long number in an .xlsx
        return _when(exact, kind, date1904, said) if kind else _number(exact, said)
    except _Bad as bad:
        raise ValueError(str(bad)) from None


def form(code: str) -> str:
    """What a number format makes a number: DATE, TIME, DATETIME, ELAPSED, or "" for a plain number. Only the
    format's first section counts, without quoted text, escapes, colours, conditions or locales; d and y
    are a date, h and s a time, and m a month unless the format holds an hour or a second."""
    section = _first_section(code)
    unquoted = _LITERAL.sub("", section)
    if _LAPSE.search(unquoted):
        return ELAPSED
    plain = _BRACKET.sub("", unquoted).lower().replace("general", "")
    clock = "am/pm" in plain or "a/p" in plain
    plain = plain.replace("am/pm", "").replace("a/p", "")
    timed = clock or "h" in plain or "s" in plain
    dated = "d" in plain or "y" in plain or ("m" in plain and not timed)
    return DATETIME if dated and timed else DATE if dated else TIME if timed else ""


def _first_section(code: str) -> str:
    """A format's first section: up to the first ; outside quotes and escapes."""
    quoted = escaped = False
    for index, char in enumerate(code):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == ";" and not quoted:
            return code[:index]
    return code
