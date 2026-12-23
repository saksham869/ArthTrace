"""Text from PDF statements, with the page and line each piece came from (a kernel tool).

read() turns a PDF into its pages, each page's lines from top to bottom numbered from 1, and each
line's characters with their x positions. A value's source in a PDF is its page and line, as
SourceLocation keeps it. Adapters find their own layout in this text; table() reads the usual
case, a table under a header that may repeat on every page and may take two lines, whose values
may wrap onto the lines below them. A statement map (kernel/maps.py) reads a PDF through table() too.

Refused, with the reason: a file that is not a PDF; a PDF that needs a password to open; a PDF with
no text on any page (a scan), unless the run has its reading (below); more than MAX_PAGES pages; and a
file the PDF parser cannot read. Text drawn at an angle, such as a watermark, is left out and counted per page,
and a character drawn again over itself (a common way to fake bold) is kept once. unlock() turns a
password-protected PDF into an unlocked copy: the password is used once, in memory, and kept
nowhere, so a run never needs it.

A scan's text comes from its reading: words OCR read once and the case keeps (kernel/scans.py). Inside
a scans() block, read() gives a scan's text from its reading, its lines built from the words as they
are built here from characters, so a table or a map reads a scan as it reads a PDF with text.

Only the characters and their positions come from the parser (pdfminer.six). Lines and columns are
built here, so they do not depend on the parser's layout guesses. The same bytes give the same text,
with positions rounded to a hundredth of a point. Unlocking uses pypdf, and the same file and
password always give the same copy.
"""
from __future__ import annotations

import bisect
import hashlib
import io
import threading
from collections import OrderedDict
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol

from ..errors import ArthError

MAX_PAGES = 500
WORD_GAP = 0.2  # a gap wider than this share of the font size between two characters reads as a space
COLUMN_GAP = 1.0  # a gap wider than this share of the font size, spaces aside, separates two columns
LOCKED = "the PDF is password-protected: give its password when you upload it, or unlock a copy with arth unlock"
SCANNED = (
    "the PDF has no text, only pictures (a scan?): ArthTrace reads a scan once with OCR and keeps the reading "
    "with the case (arth ocr)"
)


class PdfRefused(ArthError):
    """A PDF that ArthTrace cannot read, and why."""


class Scanned(PdfRefused):
    """A PDF with no text on any page: a scan, which reads only through its reading (kernel/scans.py)."""


class Finds(Protocol):
    """What table() matches a line's text with: a compiled pattern, or anything with a search method."""

    def search(self, text: str, /) -> object: ...


@dataclass(frozen=True)
class Char:
    text: str
    x0: float  # points from the left edge of the page
    x1: float
    size: float  # the font size it was drawn at

    @property
    def middle(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass(frozen=True)
class Segment:
    """A run of text on one line, set apart from its neighbours by at least a column gap."""

    text: str
    x0: float
    x1: float


@dataclass(frozen=True)
class Line:
    page: int
    number: int  # from 1 at the top of its page
    top: float  # points from the top of the page
    chars: tuple[Char, ...]  # left to right

    @property
    def text(self) -> str:
        return _join(self.chars)

    def segments(self, gap: float = COLUMN_GAP) -> tuple[Segment, ...]:
        groups: list[list[Char]] = []
        last: Char | None = None
        for char in self.chars:
            if char.text.isspace():
                if groups:
                    groups[-1].append(char)
                continue
            if last is None or char.x0 - last.x1 > gap * max(char.size, last.size):
                groups.append([])
            groups[-1].append(char)
            last = char
        segments = []
        for group in groups:
            solid = [char for char in group if not char.text.isspace()]
            segments.append(Segment(_join(group), solid[0].x0, solid[-1].x1))
        return tuple(segments)

    def cut(self, boundaries: Sequence[float]) -> tuple[str, ...]:
        """The text between the given x positions, by each character's middle: one more column than
        boundaries, left to right."""
        columns: list[list[Char]] = [[] for _ in range(len(boundaries) + 1)]
        for char in self.chars:
            columns[bisect.bisect_right(boundaries, char.middle)].append(char)
        return tuple(_join(column) for column in columns)


@dataclass(frozen=True)
class Page:
    number: int  # from 1
    width: float
    height: float
    lines: tuple[Line, ...]
    angled: int  # characters drawn at an angle, such as a watermark, left out of the lines


@dataclass(frozen=True)
class PdfText:
    pages: tuple[Page, ...]

    def lines(self) -> Iterator[Line]:
        for page in self.pages:
            yield from page.lines


@dataclass(frozen=True)
class Columns:
    """A table's columns, from its header line: each title and where it is printed."""

    titles: tuple[str, ...]
    spans: tuple[tuple[float, float], ...]

    @classmethod
    def find(cls, line: Line, titles: Sequence[str], below: Line | None = None) -> Columns | None:
        """The columns, if this line is the header: exactly these titles, in this order. Spaces do not
        count, so "Credit (Rs.)" matches "Credit(Rs.)". A header printed over two lines is found from
        its first line and the line below: each piece of the second line joins the title it sits
        under, or is a title of its own where nothing is printed above it, so "Voucher" over "No."
        reads "Voucher No."."""
        found = _titled(line, below)
        if tuple(_plain(text) for _, _, text in found) != tuple(_plain(title) for title in titles):
            return None
        return cls(tuple(titles), tuple((x0, x1) for x0, x1, _ in found))

    def split(self, line: Line) -> tuple[str, ...]:
        """The line's text under each title, "" where it has none. Each segment goes to the title it
        overlaps most or, overlapping none, lies nearest to; right-aligned amounts usually stick out
        of their title on the left and still land under it."""
        cells: list[list[str]] = [[] for _ in self.titles]
        for segment in line.segments():
            cells[self._place(segment)].append(segment.text)
        return tuple(" ".join(parts) for parts in cells)

    def _place(self, segment: Segment) -> int:
        def overlap(index: int) -> float:  # negative: the gap between them
            low, high = self.spans[index]
            return min(segment.x1, high) - max(segment.x0, low)

        return max(range(len(self.spans)), key=lambda index: (overlap(index), -index))


def header_titles(line: Line, below: Line | None = None) -> tuple[str, ...]:
    """The titles a line gives as a table's header, joined with the line below for a header printed over
    two lines, as Columns.find joins them: what a screen offers a CA to map a PDF from."""
    return tuple(text for _, _, text in _titled(line, below))


def _titled(line: Line, below: Line | None) -> list[list[Any]]:
    """Each title of a header line with where it is printed: [x0, x1, text], left to right."""
    found: list[list[Any]] = [[segment.x0, segment.x1, segment.text] for segment in line.segments()]
    if below is not None:
        tops = [(x0, x1) for x0, x1, _ in found]
        for segment in below.segments():
            overlaps = [min(segment.x1, x1) - max(segment.x0, x0) for x0, x1 in tops]
            index = max(range(len(tops)), key=overlaps.__getitem__, default=None)
            if index is None or overlaps[index] <= 0:
                found.append([segment.x0, segment.x1, segment.text])
                continue
            title = found[index]
            title[:] = [min(title[0], segment.x0), max(title[1], segment.x1), f"{title[2]} {segment.text}"]
        found.sort(key=lambda title: title[0])
    return found


@dataclass(frozen=True)
class TableRow:
    page: int
    line: int  # the line the row starts on
    cells: tuple[tuple[str, str], ...]  # (title, text), in header order; a wrapped value keeps its line breaks


@dataclass(frozen=True)
class Table:
    rows: tuple[TableRow, ...]
    columns: Columns | None  # from the last header found; None if the header never appears
    after: tuple[Line, ...]  # the line that ended the table, and every line after it
    headers: tuple[tuple[int, int], ...] = ()  # the page and line of each header found
    skipped: tuple[Line, ...] = ()  # the table's lines that matched skip, and were passed over


def table(
    text: PdfText,
    titles: Sequence[str],
    *,
    end: Finds | None = None,
    skip: Finds | None = None,
    key: str | None = None,
    wraps: Collection[str] = (),
    carry: bool = False,
) -> Table:
    """The rows of a table whose header has these titles, on one line or two. On each page, rows
    start under the header and run to the page's end; lines matching skip (page footers) are passed
    over, and the first line matching end, if one is given, closes the table. A page without the
    header adds no rows, unless carry is set: then such a page, once the table has begun, goes on
    under the columns found before it, so none of its lines is passed over unread.

    A value too long for its column can wrap onto the lines below it. key names the column every row
    fills on its first line, and wraps the columns whose values may wrap. A line with nothing under
    key and text only under columns in wraps continues the row above it: its text joins those cells
    after a line break ("\\n"), so each cell keeps the text exactly as printed and the adapter decides
    how the pieces join. Any other line is a row of its own, for the adapter to read or refuse."""
    if key is not None and key not in titles:
        raise ValueError(f"the key column {key!r} is not one of the titles")
    rows: list[TableRow] = []
    columns: Columns | None = None
    headers: list[tuple[int, int]] = []
    skipped: list[Line] = []
    for page in text.pages:
        lines = page.lines
        here = columns if carry and columns is not None and not _prints(lines, titles) else None
        header_below = False  # the second line of a two-line header, already read
        for index, line in enumerate(lines):
            if header_below:
                header_below = False
                continue
            found = Columns.find(line, titles)
            if found is None and index + 1 < len(lines):
                found = Columns.find(line, titles, lines[index + 1])
                header_below = found is not None
            if found is not None:
                here = columns = found
                headers.append((page.number, line.number))
                continue
            if here is None:
                continue
            if skip is not None and skip.search(line.text):
                skipped.append(line)
                continue
            if end is not None and end.search(line.text):
                later = tuple(other for other_page in text.pages[page.number :] for other in other_page.lines)
                return Table(tuple(rows), columns, lines[index:] + later, tuple(headers), tuple(skipped))
            cells = tuple(zip(titles, here.split(line)))
            if rows and key is not None and _continues(cells, key, wraps):
                rows[-1] = _wrapped(rows[-1], cells)
                continue
            rows.append(TableRow(page.number, line.number, cells))
    return Table(tuple(rows), columns, (), tuple(headers), tuple(skipped))


def _prints(lines: tuple[Line, ...], titles: Sequence[str]) -> bool:
    """True for a page that prints the header, on one line or two."""
    return any(
        Columns.find(line, titles) is not None
        or (index + 1 < len(lines) and Columns.find(line, titles, lines[index + 1]) is not None)
        for index, line in enumerate(lines)
    )


def _continues(cells: tuple[tuple[str, str], ...], key: str, wraps: Collection[str]) -> bool:
    """True for a line that only carries the wrapped part of values in the row above it."""
    filled = {title for title, value in cells if value}
    return bool(filled) and key not in filled and filled <= set(wraps)


def _wrapped(row: TableRow, more: tuple[tuple[str, str], ...]) -> TableRow:
    joined = tuple(
        (title, f"{value}\n{extra}" if value and extra else value or extra)
        for (title, value), (_, extra) in zip(row.cells, more)
    )
    return TableRow(row.page, row.line, joined)


def is_pdf(blob: bytes) -> bool:
    return b"%PDF-" in blob[:1024]


def is_locked(blob: bytes) -> bool:
    """True for a PDF that opens only with a password. A PDF that limits printing or copying but opens
    without one is not locked: it is read as it is."""
    if not is_pdf(blob):
        return False
    from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
    from pdfminer.pdfparser import PDFParser

    try:
        PDFDocument(PDFParser(io.BytesIO(blob)))
    except PDFPasswordIncorrect:
        return True
    except Exception:  # unreadable for another reason, which read() reports
        return False
    return False


def unlock(blob: bytes, password: str) -> bytes:
    """An unlocked copy of a password-protected PDF: the same pages and text, no password. The
    password opens the file here, in memory, and is kept nowhere. Either of the file's passwords
    works; a wrong one, or a file that needs none, is refused."""
    if not is_locked(blob):
        raise PdfRefused("the PDF needs no password" if is_pdf(blob) else "not a PDF file")
    from pypdf import PasswordType, PdfReader, PdfWriter
    from pypdf.errors import WrongPasswordError

    try:
        reader = PdfReader(io.BytesIO(blob))
        if reader.decrypt(password) == PasswordType.NOT_DECRYPTED:
            raise PdfRefused("the password does not open this PDF")
        out = io.BytesIO()
        PdfWriter(clone_from=reader).write(out)
    except PdfRefused:
        raise
    except WrongPasswordError as exc:
        raise PdfRefused("the password does not open this PDF") from exc
    except Exception as exc:  # pypdf raises many kinds of error; each means no copy was made
        raise PdfRefused(f"the PDF cannot be unlocked ({type(exc).__name__})") from exc
    unlocked = out.getvalue()
    if is_locked(unlocked):  # never hand back a copy that still needs the password
        raise PdfRefused("the PDF cannot be unlocked")
    return unlocked


# Detection and parsing read the same file more than once, so the last few texts are kept, by the
# file's SHA-256 (never the file itself).
_KEPT: OrderedDict[str, PdfText] = OrderedDict()
_KEEP = 8
_LOCK = threading.Lock()


def read(blob: bytes) -> PdfText:
    """The text of a PDF, by page and line. Raises PdfRefused, with the reason, for a PDF it cannot read;
    a scan's text comes from its reading inside a scans() block."""
    key = hashlib.sha256(blob).hexdigest()
    with _LOCK:
        if key in _KEPT:
            _KEPT.move_to_end(key)
            return _KEPT[key]
    try:
        text = _read(blob)
    except Scanned:
        given = _SCANS.get()
        if given is None or key not in given[0]:
            raise
        given[1].add(key)
        return given[0][key]
    with _LOCK:
        _KEPT[key] = text
        while len(_KEPT) > _KEEP:
            _KEPT.popitem(last=False)
    return text


def forget() -> None:
    """Drops the kept texts, so the next read parses again."""
    with _LOCK:
        _KEPT.clear()


_SCANS: ContextVar[tuple[Mapping[str, PdfText], set[str]] | None] = ContextVar("scans", default=None)


@contextmanager
def scans(texts: Mapping[str, PdfText]) -> Iterator[set[str]]:
    """Within the block, read() gives each scan's text from its reading, by the scan's SHA-256
    (kernel/scans.text). The set it yields fills with the SHA-256 of each scan read."""
    used: set[str] = set()
    token = _SCANS.set((dict(texts), used))
    try:
        yield used
    finally:
        _SCANS.reset(token)


def _read(blob: bytes) -> PdfText:
    if not is_pdf(blob):
        raise PdfRefused("not a PDF file")
    from pdfminer.converter import PDFPageAggregator
    from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser

    try:
        document = PDFDocument(PDFParser(io.BytesIO(blob)))
    except PDFPasswordIncorrect as exc:
        raise PdfRefused(LOCKED) from exc
    except Exception as exc:  # the parser raises many kinds of error; each means the file is unreadable
        raise PdfRefused(f"the PDF cannot be read ({type(exc).__name__})") from exc
    resources = PDFResourceManager(caching=True)
    device = PDFPageAggregator(resources, laparams=None)  # characters only, no layout guessing
    interpreter = PDFPageInterpreter(resources, device)
    pages: list[Page] = []
    try:
        for number, page in enumerate(PDFPage.create_pages(document), start=1):
            if number > MAX_PAGES:
                raise PdfRefused(f"the PDF has more than {MAX_PAGES} pages")
            interpreter.process_page(page)
            pages.append(_page(number, device.get_result()))
    except PdfRefused:
        raise
    except Exception as exc:
        raise PdfRefused(f"page {len(pages) + 1} of the PDF cannot be read ({type(exc).__name__})") from exc
    if not pages:
        raise PdfRefused("the PDF has no pages")
    if not any(page.lines for page in pages):
        raise Scanned(SCANNED)
    return PdfText(tuple(pages))


def _chars(item: Any) -> Iterator[Any]:
    from pdfminer.layout import LTChar, LTContainer

    for child in item:
        if isinstance(child, LTChar):
            yield child
        elif isinstance(child, LTContainer):
            yield from _chars(child)


def _page(number: int, layout: Any) -> Page:
    left, bottom, right, top = layout.bbox
    placed: list[tuple[float, float, Char]] = []  # (middle height, char height, char)
    angled = 0
    for item in _chars(layout):
        a, b, c, d = item.matrix[:4]
        if abs(b) > 1e-6 or abs(c) > 1e-6 or a <= 0 or d <= 0:
            angled += 1
            continue
        text = item.get_text()
        if text:
            char = Char(text, round(item.x0 - left, 2), round(item.x1 - left, 2), round(item.size, 2))
            placed.append((round((item.y0 + item.y1) / 2 - bottom, 2), item.y1 - item.y0, char))
    # A line is the characters whose middles sit within half a character's height of the first one.
    placed.sort(key=lambda entry: (-entry[0], entry[2].x0))
    groups: list[tuple[float, float, list[Char]]] = []
    for middle, height, char in placed:
        if groups and groups[-1][0] - middle <= 0.5 * max(groups[-1][1], height):
            groups[-1][2].append(char)
        else:
            groups.append((middle, height, [char]))
    lines = tuple(
        Line(number, index, round(top - bottom - middle - height / 2, 2), _once(sorted(chars, key=lambda ch: ch.x0)))
        for index, (middle, height, chars) in enumerate(groups, start=1)
    )
    return Page(number, round(right - left, 2), round(top - bottom, 2), lines, angled)


def _once(chars: list[Char]) -> tuple[Char, ...]:
    """Drops a character drawn again over itself: the same text, starting before the middle of the
    copy just left of it. Two real letters in a row, like the l's in "Shell", sit side by side and
    both stay."""
    kept: list[Char] = []
    for char in chars:
        if kept and kept[-1].text == char.text and char.x0 < kept[-1].middle:
            continue
        kept.append(char)
    return tuple(kept)


def _join(chars: Sequence[Char]) -> str:
    """Characters as text: one space wherever the file has a space or a word gap, none at the ends."""
    out: list[str] = []
    previous: Char | None = None
    spaced = False
    for char in chars:
        if char.text.isspace():
            spaced = True
            continue
        if previous is not None and (spaced or char.x0 - previous.x1 > WORD_GAP * max(char.size, previous.size)):
            out.append(" ")
        out.append(char.text)
        previous, spaced = char, False
    return "".join(out)


def _plain(text: str) -> str:
    """A column title as it is compared: without spaces, in any case."""
    return "".join(text.split()).casefold()
