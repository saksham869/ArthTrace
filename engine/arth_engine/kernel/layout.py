"""The shape of a file without its values: what ArthTrace's maintainers may be shown of a layout
ArthTrace does not read yet (a kernel tool, behind arth layout).

A real download, such as a person's AIS or Form 26AS, holds a PAN, a name and every amount, and none
of that may leave the computer it is on. To read a new layout, ArthTrace needs its shape all the
same: which rows name the columns, where the values sit, and how dates and amounts are written.
describe() reads a file as ArthTrace's readers do and gives back that shape and nothing else, row by
row:

    a title row    a row with no digit in it. A cell made only of the words column titles are
                   written in (WORDS: Date, Amount, Section, Remarks, Name of Deductor, ...) shows
                   as it is; any other cell shows as [other words], so a name never shows
    any other row  each cell as its kind: [number, 2 decimals, commas], [date ##-Mon-####],
                   [PAN-shaped], [TAN-shaped], [code], [letter], [text], [text with digits], or
                   [ ] when it is empty. A cell of up to three dashes, dots or stars shows as it is

Rows that show alike, one after another, show once, with how many there are, and a part shows at
most MAX_SHOWN rows, counting the rest. Nothing else of the file shows: not its name, which shows
only as its WORDS, with a * for any other word and a # for any number (masked_name); not a sheet's
name; not a value; and not a reason a reader gave that quotes one (clean). WORDS holds no person's,
company's or bank's name, and words such as Limited, India, State, Central and National are left
out of it, so a deductor's name shows as [other words] even when the rest of it is listed.

What it reads, as ArthTrace's readers do:

    a CSV or text file  in UTF-8, UTF-16 with its byte order mark, or Windows-1252, its columns split
                        at the separator most of its lines use: ^ (the one guides to Form 26AS's text
                        download name), a tab, |, ; or a comma; one column if none
    a workbook          .xlsx or .xls, every sheet, a hidden one marked (kernel/xlsx.py, xls.py)
    a web page          saved from a browser, or under a spreadsheet's name (kernel/webpage.py)
    a PDF               each page's lines, split into columns at wide gaps (kernel/pdf.py)
    a zip               each file in it, as some downloads come zipped, locked with a password

A locked PDF or zip opens with a password the person types at a prompt (ask): it is used once, in
memory, and kept nowhere, and nothing unlocked or unpacked is written anywhere. Refused, with the
reason: a file larger than MAX_BYTES; a zip of more than MAX_MEMBERS files or MAX_UNPACKED bytes
unpacked, one locked with AES, which the check cannot open, or a zip inside a zip; a JSON file,
such as the AIS's own JSON download, which is locked for the AIS Utility; and a file of any other
kind.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..errors import ArthError
from . import pdf, webpage, xls, xlsx

MAX_BYTES = 50 * 1024 * 1024  # one file, or one file in a zip
MAX_MEMBERS = 20  # files in one zip
MAX_UNPACKED = 100 * 1024 * 1024  # a zip's files, unpacked, all together
MAX_SHOWN = 150  # rows shown of one part; the rest are counted
MAX_TITLE = 80  # characters: a longer cell is not a column's title
SEPARATORS = ("^", "\t", "|", ";", ",")  # when as many lines use two of them, the first listed wins
_SAID = {"^": "^", "\t": "tabs", "|": "|", ";": ";", ",": "commas"}
_LOCKED_BIT = 0x1  # a zip entry's flag for a locked file
_UTF16 = (b"\xff\xfe", b"\xfe\xff")  # the byte order marks a UTF-16 text file starts with
_AES = 99  # the method a zip names for a file locked with AES

# The words column titles, part headings and legends are written in. A cell shows as it is only when
# every word in it is here, so no person's, company's or bank's name may ever be added: words such as
# Limited, India, State, Central, National and Union stay out on purpose (test_layout.py checks it).
WORDS = frozenset(
    """
    a b c d e f g h i j k l m n o p q r s t u v w x y z ii iii iv vi vii viii ix
    above all also an and any are as at be been below both but by can cannot do does each either for
    from has have if in into is it its may not of off on only or other others per should such than
    that the their there these this those to under upto up was were where whether which while will
    with without yes no nil na none present absent found during excluding including till since before
    after between within
    sr sl srl sno serial nos number numbers num sequence seq id ids code codes type types kind
    category categories class head heads group part parts section sections sub schedule details detail
    summary total totals subtotal grand gross net value values amount amounts amt count quantity qty
    unit units rate rates price prices percentage percent pct
    date dates dated dt day days time period quarter quarterly month monthly year years yearly annual
    financial assessment fy ay data updated legend legends notes note
    tax taxes taxable income gain gains loss losses profit long short term capital
    status booking booked remarks remark reason description narration particulars particular reference
    ref information info source sources reported reporting entity filer specified
    name names address contact mobile email mail phone birth permanent
    pan tan aadhaar gstin cin isin ifsc micr bsr utr rrn upi neft rtgs imps cheque chq instrument mode
    branch br init bank banks account accounts acct ac holder holders joint first second third primary
    nominee deductor deductors deductee deductees collector collectee payer payee assessee taxpayer
    employer
    deposit deposits deposited withdrawal withdrawals debit debits debited credit credits credited dr cr
    opening closing balance balances available cleared
    interest dividend dividends rent rental salary pension commission brokerage charges charge fee fees
    gst cgst sgst igst cess surcharge education stt ctt stamp duty turnover sebi levies clearing supply
    exchange nse bse mcx segment series symbol scrip security securities share shares stock equity bond
    bonds debenture debentures mutual fund funds scheme folio nav trust trusts business
    sale sales sold sell purchase purchases purchased buy bought trade trades traded trading auction
    order orders contract contracts lot size expiry strike option options call put future futures
    derivative derivatives intraday delivery settlement settled obligation receivable
    pay paid payment payments payable received receipt receipts refund refunds demand challan advance
    self regular minor major collected deducted deduction deductions furnished incorrect correct
    tds tcs sft ais tis form forms statement statements ledger voucher journal entry entries line lines
    page pages report return returns filed processed accepted derived modified original revised
    feedback response confirmed confirmation matched unmatched mismatch provisional overbooked final
    active inactive closed pending rejected
    savings saving current fixed recurring demat dp depository participant beneficiary client
    customer member broker
    cost acquisition consideration transfer asset assets property immovable land building plant
    machinery foreign remittance remittances outward inward travel currency rupees rs inr country resident
    non respect download downloaded export file
    nature purpose cash card wallet bill bills insurance premium policy life lottery winnings online
    loan loans emi principal outstanding repayment maturity accrued earned exemption exempt rebate
    relief liability chargeable applicable certificate transaction transactions txn tran market fair
    high low open close average executed execution holding
    mf rd fd sb od nre nro ppf epf nps etf ipo bonus split rights record face allotment application
    redemption sip
    """.split()
)

_DIGIT = re.compile(r"\d")
_WORD = re.compile(r"[A-Za-z]+")
_TITLE = re.compile(r"[A-Za-z\s.,:;/&()'\-*#%+?_\[\]₹]+")  # letters and the marks titles use; no digit, no @
_PAN = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
_TAN = re.compile(r"[A-Z]{4}[0-9]{5}[A-Z]")
_SHAPED = re.compile(r"\b[A-Za-z]{4,5}[0-9]{4,5}[A-Za-z]\b")  # a PAN or TAN inside a reader's reason
_MONTHS = ("january|february|march|april|june|july|august|september|october|november|december"
           "|jan|feb|mar|apr|may|jun|jul|aug|sept|sep|oct|nov|dec")  # fmt: skip
_DATE = re.compile(
    rf"(?:\d{{1,2}}[-/. ](?:\d{{1,2}}|{_MONTHS})[-/. ]\d{{2,4}}"
    rf"|\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf"|(?:{_MONTHS})[ -]\d{{1,2}},?[ -]\d{{4}})"
    r"(?:[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:\s?[AaPp][Mm])?)?",
    re.IGNORECASE,
)
_MONTH_WORD = re.compile(rf"\b(?:{_MONTHS})\b", re.IGNORECASE)
_NUMBER = re.compile(
    r"(?P<open>\()?(?P<sign>[+-])?\s?(?:₹|rs\.?|inr)?\s?(?P<whole>\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(?P<decimals>\d+))?"
    r"\s?(?P<mark>cr|dr)?\.?(?P<close>\))?",
    re.IGNORECASE,
)
_QUOTED = re.compile(r'"[^"]*"|(?<![A-Za-z])\'[^\']*\'(?![A-Za-z])')  # a quoted name or value; not an apostrophe
_LONG_NUMBER = re.compile(r"[-+]?\d[\d,]*\.\d+|\d{5,}")  # in a reason, a value more likely than a count or a row
_JOINS = " -_.()[]+,&~"  # what a file's name may show between its words
_PIECE = re.compile(r"[A-Za-z]+|[0-9]+|[ \-_.()\[\]+,&~]+|[^A-Za-z0-9 \-_.()\[\]+,&~]+")
JSON = (
    "a JSON file, such as the AIS's JSON download, which is locked for the AIS Utility: download each "
    "category's Excel or CSV file from the AIS instead, and check those"
)
NEITHER = "not a CSV or text file, an Excel workbook, a web page, a PDF or a zip, so the check cannot read it"
AES = (
    "the zip is locked with AES, which the check cannot open: unzip it with a tool that can, then check the "
    "file inside"
)
WRONG = "the password does not open the zip"

Ask = Callable[[str], str]  # what is locked ("the PDF", "the zip") to the password the person types


class LayoutRefused(ArthError):
    """A file the layout check cannot read, and why; the reason never quotes the file."""


@dataclass(frozen=True)
class Part:
    """One table of a file: a CSV or text file, a sheet, a PDF, or a file in a zip."""

    said: str  # what it is, such as "a text file, columns split at ^, 40 lines with text"
    rows: tuple[str, ...]  # its rows as they show
    unlisted: int = 0  # title cells shown as [other words]


Where = tuple[int | None, int]  # a row's page (a PDF's) and its number


def describe(blob: bytes, ask: Ask) -> tuple[Part, ...]:
    """The file's shape, part by part. Raises LayoutRefused, with a reason that quotes nothing of the file."""
    return tuple(_describe(blob, ask, inside=False))


def _describe(blob: bytes, ask: Ask, inside: bool) -> list[Part]:
    if len(blob) > MAX_BYTES:
        raise LayoutRefused(f"the file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    if pdf.is_pdf(blob):
        return [_pdf(blob, ask)]
    if xlsx.is_zip(blob):
        if _holds_workbook(blob):
            return _book(_read(xlsx.read, blob), "an Excel workbook (.xlsx)")
        if inside:
            raise LayoutRefused("a zip inside the zip: unzip the outer one, then check the zip it holds")
        return _archive(blob, ask)
    if xlsx.is_ole(blob):
        return _book(_read(xls.read, blob), "an Excel 97-2003 workbook (.xls)")
    sniffed = webpage.sniff(blob)
    if sniffed == webpage.PAGE:
        return _book(_read(webpage.read, blob), "a web page")
    if sniffed == webpage.SPREADSHEET_XML:
        raise LayoutRefused("an Excel 2003 XML file: open it in Excel, save it as an .xlsx workbook and check that")
    if blob[:2] not in _UTF16 and b"\x00" in blob[:8192]:
        raise LayoutRefused(NEITHER)
    return [_text(blob)]


def kind(text: str) -> str:
    """What a value shows as: its kind, never the value."""
    value = " ".join(text.split())
    if not value:
        return "[ ]"
    if _DATE.fullmatch(value):
        shape = _MONTH_WORD.sub(lambda month: "Mon" if len(month.group()) <= 4 else "Month", value)
        return f"[date {_DIGIT.sub('#', shape)}]"
    number = _NUMBER.fullmatch(value)
    if number and bool(number["open"]) == bool(number["close"]):
        return _number(number)
    upper = value.upper()
    if _PAN.fullmatch(upper):
        return "[PAN-shaped]"
    if _TAN.fullmatch(upper):
        return "[TAN-shaped]"
    digits, letters = bool(_DIGIT.search(value)), any(char.isalpha() for char in value)
    if digits and letters:
        return "[text with digits]" if " " in value else "[code]"
    if digits:
        return "[digits and marks]"
    if len(value) == 1 and letters:
        return "[letter]"
    if not letters:
        return value if len(value) <= 3 and set(value) <= set("-–—.*_/") else "[marks]"
    return "[text]"


def _number(found: re.Match[str]) -> str:
    whole, decimals = found["whole"], found["decimals"]
    if not decimals and "," not in whole and len(whole) >= 9 and not found["sign"]:
        return "[long number]"  # an account number or a phone number more likely than an amount
    said = ["number"]
    if decimals:
        said.append(f"{len(decimals)} decimal{'s' if len(decimals) > 1 else ''}")
    if "," in whole:
        said.append("commas")
    if found["sign"] == "-":
        said.append("minus")
    if found["open"]:
        said.append("in brackets")
    if found["mark"]:
        said.append("Cr or Dr")
    return "[" + ", ".join(said) + "]"


def title(text: str) -> str | None:
    """The cell as it is, when it is a title: listed words only, no digit; else None."""
    value = " ".join(text.split())
    if not value or len(value) > MAX_TITLE or not _TITLE.fullmatch(value):
        return None
    words = _WORD.findall(value)
    return value if words and all(word.lower() in WORDS for word in words) else None


def render(rows: Sequence[tuple[Where, tuple[str, ...]]], noun: str) -> tuple[list[str], int]:
    """The rows as they show, alike ones together, and how many title cells showed as [other words]."""
    runs: list[list] = []  # [first, last, count, text]
    unlisted = 0
    for where, cells in rows:
        text, others = _row(cells)
        if runs and runs[-1][3] == text:
            runs[-1][1] = where
            runs[-1][2] += 1
            continue
        unlisted += others
        runs.append([where, where, 1, text])
    shown = [
        f"{_at(noun, first)}: {text}" if count == 1 else f"{_span(noun, first, last)}, {count} alike: {text}"
        for first, last, count, text in runs[:MAX_SHOWN]
    ]
    if len(runs) > MAX_SHOWN:
        more = sum(run[2] for run in runs[MAX_SHOWN:])
        shown.append(f"... and {more} more {noun}s, not shown")
    return shown, unlisted


def _row(cells: tuple[str, ...]) -> tuple[str, int]:
    cells = tuple(cells)
    while cells and not cells[-1].strip():
        cells = cells[:-1]  # empty cells after the last value say nothing
    if any(_DIGIT.search(cell) for cell in cells):
        return " | ".join(kind(cell) for cell in cells), 0
    shown, others = [], 0
    for cell in cells:
        if not cell.strip():
            shown.append("[ ]")
            continue
        titled = title(cell)
        if titled is None:
            others += 1
        shown.append(titled if titled is not None else "[other words]")
    return " | ".join(shown), others


def _at(noun: str, where: Where) -> str:
    page, number = where
    return f"{noun} {number}" if page is None else f"page {page} {noun} {number}"


def _span(noun: str, first: Where, last: Where) -> str:
    if first[0] == last[0]:
        start = "" if first[0] is None else f"page {first[0]} "
        return f"{start}{noun}s {first[1]} to {last[1]}"
    return f"{_at(noun, first)} to {_at(noun, last)}"


def _part(where: str, rows: list[tuple[Where, tuple[str, ...]]], noun: str) -> Part:
    shown, unlisted = render(rows, noun)
    count = len(rows)
    said = f"{where}, {count} {noun}{'s' if count != 1 else ''} with text" if count else f"{where}, with no text"
    return Part(said, tuple(shown), unlisted)


def _text(blob: bytes) -> Part:
    if blob[:2] in _UTF16:  # Excel's "Unicode text", tabs between its columns
        text = blob.decode("utf-16", errors="replace")
    else:
        try:
            text = blob.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = blob.decode("cp1252", errors="replace")  # an older download, such as from a Windows tool
    if text.lstrip()[:1] in ("{", "["):
        try:
            json.loads(text)
        except ValueError:
            pass
        else:
            raise LayoutRefused(JSON)
    lines = text.splitlines()
    separator = _separator(lines)
    if separator is None:
        rows = [((None, number), (line,)) for number, line in enumerate(lines, start=1) if line.strip()]
        return _part("a text file with one column (no separator on its lines)", rows, "line")
    quoting = csv.QUOTE_MINIMAL if separator == "," else csv.QUOTE_NONE
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator, quoting=quoting)
    rows = []
    try:
        for cells in reader:
            if any(cell.strip() for cell in cells):
                rows.append(((None, reader.line_num), tuple(cells)))
    except csv.Error as exc:
        raise LayoutRefused(f"line {reader.line_num} cannot be split into columns") from exc
    form = "a CSV file" if separator == "," else "a text file"
    return _part(f"{form}, columns split at {_SAID[separator]}", rows, "line")


def _separator(lines: list[str]) -> str | None:
    """The separator the most lines use, or None when no line uses one."""
    sample = [line for line in lines[:500] if line.strip()]
    best, most = None, 0
    for separator in SEPARATORS:
        using = sum(1 for line in sample if separator in line)
        if using > most:
            best, most = separator, using
    return best


def _holds_workbook(blob: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            return "[Content_Types].xml" in archive.namelist()
    except (zipfile.BadZipFile, OSError, EOFError):
        return True  # a damaged zip: the workbook reader says what is wrong with it


def _read(reader: Callable[[bytes], xlsx.Workbook], blob: bytes) -> xlsx.Workbook:
    try:
        return reader(blob)
    except xlsx.XlsxRefused as exc:
        raise LayoutRefused(clean(str(exc))) from None


def _book(book: xlsx.Workbook, form: str) -> list[Part]:
    if not book.sheets:
        return [Part(f"{form} with no sheets", ())]
    parts = []
    for sheet in book.sheets:
        where = form if len(book.sheets) == 1 else f"{form}, sheet {sheet.number} of {len(book.sheets)}"
        if sheet.hidden:
            where += ", hidden in Excel"
        rows = [((None, row.number), row.cells) for row in sheet.rows if any(cell.strip() for cell in row.cells)]
        parts.append(_part(where, rows, "row"))
    return parts


def _pdf(blob: bytes, ask: Ask) -> Part:
    if pdf.is_locked(blob):
        try:
            blob = pdf.unlock(blob, ask("the PDF"))
        except pdf.PdfRefused as exc:
            raise LayoutRefused(clean(str(exc))) from None
    try:
        text = pdf.read(blob)
    except pdf.Scanned:
        return Part("a PDF with no text, only pictures (a scan?): the check shows text only", ())
    except pdf.PdfRefused as exc:
        raise LayoutRefused(clean(str(exc))) from None
    rows = [((page.number, line.number), tuple(piece.text for piece in line.segments()))
            for page in text.pages for line in page.lines]  # fmt: skip
    pages = len(text.pages)
    return _part(f"a PDF of {pages} page{'s' if pages != 1 else ''}, columns split at wide gaps", rows, "line")


def _archive(blob: bytes, ask: Ask) -> list[Part]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except (zipfile.BadZipFile, OSError, EOFError):
        raise LayoutRefused("the zip is damaged") from None
    with archive:
        files = sorted((info for info in archive.infolist() if not info.is_dir()), key=lambda info: info.filename)
        if not files:
            return [Part("a zip with no files in it", ())]
        if len(files) > MAX_MEMBERS:
            raise LayoutRefused(f"the zip holds {len(files)} files, and the check opens at most {MAX_MEMBERS}")
        if sum(info.file_size for info in files) > MAX_UNPACKED or any(info.file_size > MAX_BYTES for info in files):
            raise LayoutRefused(f"the zip unpacks to more than the check reads ({MAX_UNPACKED // (1024 * 1024)} MB)")
        locked = [info for info in files if info.flag_bits & _LOCKED_BIT]
        if any(info.compress_type == _AES for info in locked):
            raise LayoutRefused(AES)
        password = ask("the zip").encode("utf-8") if locked else None
        parts: list[Part] = []
        for number, info in enumerate(files, start=1):
            shut = bool(info.flag_bits & _LOCKED_BIT)
            try:
                inner = archive.read(info, pwd=password if shut else None)
            except RuntimeError:  # zipfile's word for a wrong password; its text names the file, so it is not passed on
                raise LayoutRefused(WRONG) from None
            except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError, zlib.error):
                said = f"{WRONG}, or the zip is damaged" if shut else "a file in the zip cannot be unpacked"
                raise LayoutRefused(said) from None
            if len(inner) > MAX_BYTES:
                raise LayoutRefused(f"a file in the zip is larger than {MAX_BYTES // (1024 * 1024)} MB")
            where = f"file {number} of {len(files)} in the zip, named like {masked_name(info.filename)}"
            for part in _describe(inner, ask, inside=True):
                parts.append(Part(f"{where}: {part.said}", part.rows, part.unlisted))
        return parts


def masked_name(name: str) -> str:
    """A file's name as it may show: its listed words, # for a number and * for any other word, so a
    name made of a PAN and a year, such as ZZZPZ9999Z-2026.zip, shows as *#*-#.zip, and AIS_Interest.csv
    as it is."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    stem, dot, extension = base.rpartition(".")
    if not dot or not stem:
        stem, extension = base, ""
    shown = []
    for piece in _PIECE.findall(stem):
        if piece[0] in _JOINS:
            shown.append(piece if len(piece) <= 3 else piece[:1])
        elif piece.isdigit():
            shown.append("#")
        elif piece.isascii() and piece.isalpha() and len(piece) > 1 and piece.lower() in WORDS:
            shown.append(piece)  # a single letter never shows: it could be the last letter of a PAN
        else:
            shown.append("*")
    ending = ""
    if extension:
        ending = "." + (extension.lower() if re.fullmatch(r"[A-Za-z0-9]{1,5}", extension) else "*")
    return "".join(shown) + ending


def clean(reason: str) -> str:
    """A reader's reason with whatever it quotes from the file left out: a sheet's or a file's name, a
    cell's text, a PAN or TAN, and any number long enough to be a value rather than a row or a count."""
    return _LONG_NUMBER.sub("#", _SHAPED.sub("[an id]", _QUOTED.sub('"..."', reason)))
