"""Scans: a PDF of pictures with no text, read once by OCR, its reading kept with the case (a kernel tool).

A scanned statement has no text for kernel/pdf.py to read. read() renders each page at DPI dots per
inch (pdfium, through pypdfium2) and has Tesseract read it word by word: each word's text, its box on
the page in pixels, and how sure Tesseract is of it, from 0 to 100. The page pictures go to a private
temporary folder for Tesseract and are deleted after. The reading is kept with the case as a file of
its own, in FORMAT, and a run reads the scan through it, never through the picture. OCR can read one
picture differently on two computers, so the reading, not the OCR, is the run's input, and the same
case gives the same run everywhere. A case lists its readings in case.json, as it lists its maps:

    {"format": "arthtrace.scan_reading/v1", "document": "<the scan's SHA-256>", "dpi": 300,
     "engine": {"ocr": "tesseract 5.3.4", "language": "eng", "page_mode": 6, "renderer": "pdfium ..."},
     "pages": [{"page": 1, "width": 2480, "height": 3509,
                "words": [["Txn", 167, 484, 224, 517, 92], ...]}],
     "corrections": [{"page": 1, "words": [57, 58], "text": "2,31,649.60", "by": "CA-01"}]}

Each word is [text, left, top, right, bottom, confidence], its box in pixels from the page's top left
corner. text() builds a page's lines from its words as kernel/pdf.py builds them from characters:
words whose middles sit within half a word's height of the first word's middle share a line, left to
right, and each word's letters are spread evenly across its box. A statement map or a table reads a
scan as it reads a PDF with text, each line cited by its page and its line on the page.

OCR misreads. A CA corrects a word, or words read apart that belong together ("2,31" and ",649.60"),
with a correction naming the page, the words by their places on it (from 0), the text and the CA's
reference; "" drops the words. The words as read stay in the reading beside the corrections, so both
show, and a corrected reading has a new hash, so it gives a new run.

A run that reads a scan raises E19 (check SCAN-READ): the scan's figures came from OCR, so a CA checks
them against the scan. Accepted, they count; rejected, every record read from the scan is set aside.
The finding names the reading and its engine, how many words were read, the lines holding a word read
with confidence under LOW, and each correction's line and CA: never a word's text.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from statistics import median
from typing import Any

from ..errors import ArthError, CaseFileError
from ..model import Finding, ScanCorrection, ScanPage, ScanReading
from . import pdf
from .canonical import digest
from .ids import document_id, finding_id

FORMAT = "arthtrace.scan_reading/v1"
ID, VERSION, CODE = "SCAN-READ", "0.1.0", "E19"
DPI = 300
LANGUAGE = "eng"
PAGE_MODE = 6  # Tesseract's page segmentation: the page as one block of lines, as a statement's table is
LOW = 80  # a word Tesseract is less sure of than this, out of 100, puts its line on the finding's list
MAX_WORDS = 20_000  # on one page
MAX_TEXT = 200  # characters in a word, or in a correction
MAX_SIDE = 40_000  # pixels: a page's width or height
MAX_LISTED = 20  # lines a finding lists under low confidence
_KEYS = ("format", "document", "dpi", "engine", "pages")
_SHA = re.compile(r"[0-9a-f]{64}")
_REFERENCE = re.compile(r"[A-Za-z0-9._-]{1,32}")  # a CA's reference, as maps and sign-offs take it: never a name
_TIMEOUT = 300  # seconds Tesseract may take over one page


class ScanRefused(ArthError):
    """A scan that cannot be read, and why."""


def parse(raw: Any, where: str) -> ScanReading:
    """A reading as a case gives it, checked: raises CaseFileError naming what is wrong."""

    def refuse(message: str) -> CaseFileError:
        return CaseFileError(f"{where}: {message}")

    if not isinstance(raw, dict):
        raise refuse("a reading is a JSON object")
    unknown = sorted(set(raw) - set(_KEYS) - {"corrections"})
    missing = [key for key in _KEYS if key not in raw]
    if unknown or missing:
        raise refuse(f"a reading gives {', '.join(_KEYS)} and may give corrections; "
                     f"missing: {', '.join(missing) or 'none'}; unknown: {', '.join(unknown) or 'none'}")  # fmt: skip
    if raw["format"] != FORMAT:
        raise refuse(f'format must be "{FORMAT}"')
    if not isinstance(raw["document"], str) or not _SHA.fullmatch(raw["document"]):
        raise refuse("document must be the scanned PDF's SHA-256, in 64 lower-case hex digits")
    dpi = raw["dpi"]
    if not _whole(dpi) or not 72 <= dpi <= 1200:
        raise refuse("dpi must be the dots per inch the pages were read at, a whole number from 72 to 1200")
    engine = raw["engine"]
    if (not isinstance(engine, dict) or not 0 < len(engine) <= 20
            or not all(isinstance(key, str) and (isinstance(value, str) and len(value) <= 200 or _whole(value))
                       for key, value in engine.items())):  # fmt: skip
        raise refuse('engine names what read the scan, in text and whole numbers, such as {"ocr": "tesseract 5.3.4"}')
    if not isinstance(raw["pages"], list) or not 0 < len(raw["pages"]) <= pdf.MAX_PAGES:
        raise refuse(f"pages lists each page of the scan, at most {pdf.MAX_PAGES}")
    pages = tuple(_page(number, page, refuse) for number, page in enumerate(raw["pages"], start=1))
    corrections = _corrections(raw.get("corrections", []), pages, refuse)
    return ScanReading(raw["document"], digest(raw), dpi, dict(engine), pages, corrections)


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _page(number: int, raw: Any, refuse) -> ScanPage:
    if not isinstance(raw, dict) or set(raw) != {"page", "width", "height", "words"}:
        raise refuse(f"page {number} gives page, width, height and words")
    if raw["page"] != number:
        raise refuse(f"pages run 1, 2, 3 in order, and page {number} says {raw['page']!r}")
    width, height = raw["width"], raw["height"]
    if not (_whole(width) and _whole(height) and 0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
        raise refuse(f"page {number}'s width and height are its size in pixels, whole numbers up to {MAX_SIDE}")
    if not isinstance(raw["words"], list) or len(raw["words"]) > MAX_WORDS:
        raise refuse(f"page {number}'s words are a list of at most {MAX_WORDS}")
    words = []
    for place, word in enumerate(raw["words"]):
        said = f"page {number}, word {place}"
        if not (isinstance(word, list) and len(word) == 6 and isinstance(word[0], str) and all(map(_whole, word[1:]))):
            raise refuse(f"{said}: a word is [text, left, top, right, bottom, confidence], its box in whole pixels")
        text, left, top, right, bottom, sure = word
        if not text or text != text.strip() or len(text) > MAX_TEXT:
            raise refuse(f"{said}: the text is at most {MAX_TEXT} characters, with no space at either end")
        if not (0 <= left <= right <= width and 0 <= top <= bottom <= height and 0 <= sure <= 100):
            raise refuse(f"{said}: the box lies on the page, and the confidence is from 0 to 100")
        words.append((text, left, top, right, bottom, sure))
    return ScanPage(number, width, height, tuple(words))


def _corrections(raw: Any, pages: tuple[ScanPage, ...], refuse) -> tuple[ScanCorrection, ...]:
    if not isinstance(raw, list):
        raise refuse("corrections is a list")
    found: list[ScanCorrection] = []
    taken: set[tuple[int, int]] = set()
    for index, item in enumerate(raw, start=1):
        said = f"correction {index}"
        if not isinstance(item, dict) or set(item) != {"page", "words", "text", "by"}:
            raise refuse(f"{said} gives page, words, text and by")
        page, places, text, by = item["page"], item["words"], item["text"], item["by"]
        if not _whole(page) or not 1 <= page <= len(pages):
            raise refuse(f"{said}: page is one of the reading's pages, 1 to {len(pages)}")
        count = len(pages[page - 1].words)
        listed = isinstance(places, list) and bool(places) and all(map(_whole, places))
        in_a_row = listed and places == list(range(places[0], places[0] + len(places)))
        if not in_a_row or not 0 <= places[0] <= places[-1] < count:
            raise refuse(f"{said}: words are the places of words in a row on page {page}, from 0, such as [57, 58]")
        if any((page, place) in taken for place in places):
            raise refuse(f"{said}: a word on page {page} is corrected twice")
        if not isinstance(text, str) or text != text.strip() or len(text) > MAX_TEXT or "  " in text:
            raise refuse(f'{said}: text is what the words say, at most {MAX_TEXT} characters, or "" to drop them')
        if not isinstance(by, str) or not _REFERENCE.fullmatch(by):
            raise refuse(f"{said}: by is the CA's reference, such as CA-01, never a name")
        taken.update((page, place) for place in places)
        found.append(ScanCorrection(page, tuple(places), text, by))
    return tuple(found)


Placed = tuple[int, str, int, int, int, int, int, bool]  # place, text, left, top, right, bottom, confidence, corrected


def lines(reading: ScanReading) -> dict[int, list[list[Placed]]]:
    """Each page's lines, top to bottom, each a list of its words left to right, corrections made: the
    first word's place, the text, the box in pixels, the confidence and whether a CA corrected it."""
    fixed: dict[int, list[Placed]] = {}
    for page in reading.pages:
        words = [(place, *word, False) for place, word in enumerate(page.words)]
        for correction in sorted((item for item in reading.corrections if item.page == page.number),
                                 key=lambda item: item.words[0], reverse=True):  # fmt: skip
            first, last = correction.words[0], correction.words[-1]
            covered = words[first : last + 1]
            box = (min(word[2] for word in covered), min(word[3] for word in covered),
                   max(word[4] for word in covered), max(word[5] for word in covered))  # fmt: skip
            words[first : last + 1] = [(first, correction.text, *box, 100, True)] if correction.text else []
        fixed[page.number] = [word for word in words if word[1]]
    found: dict[int, list[list[Placed]]] = {}
    for number, words in fixed.items():
        groups: list[tuple[float, int, list[Placed]]] = []
        for word in sorted(words, key=lambda item: ((item[3] + item[5]) / 2, item[2])):
            middle, height = (word[3] + word[5]) / 2, word[5] - word[3]
            if groups and middle - groups[-1][0] <= 0.5 * max(groups[-1][1], height):
                groups[-1][2].append(word)
            else:
                groups.append((middle, height, [word]))
        found[number] = [sorted(group, key=lambda item: (item[2], item[0])) for _, _, group in groups]
    return found


def text(reading: ScanReading) -> pdf.PdfText:
    """The scan's text as kernel/pdf.py gives a PDF's: pages of lines of characters, positions in points."""
    scale = 72 / reading.dpi
    found = lines(reading)
    pages = []
    for page in reading.pages:
        built = []
        for number, words in enumerate(found[page.number], start=1):
            size = round(median(word[5] - word[3] for word in words) * scale, 2)
            chars = []
            for _, said, left, _, right, _, _, _ in words:
                step = (right - left) / len(said)
                chars.extend(pdf.Char(letter, round((left + step * index) * scale, 2),
                                      round((left + step * (index + 1)) * scale, 2), size)
                             for index, letter in enumerate(said))  # fmt: skip
            top = round(min(word[3] for word in words) * scale, 2)
            built.append(pdf.Line(page.number, number, top, tuple(chars)))
        width, height = round(page.width * scale, 2), round(page.height * scale, 2)
        pages.append(pdf.Page(page.number, width, height, tuple(built), 0))
    return pdf.PdfText(tuple(pages))


def summary(reading: ScanReading) -> dict[str, Any]:
    """The reading as a screen shows it to a CA checking it against the scan: each page's lines of words,
    corrections made, each word with its place, text, box in pixels, confidence and whether a CA corrected it,
    and what OCR read where a CA corrected it. Every correction is listed too, with the words it replaced."""
    found = lines(reading)
    read: dict[tuple[int, int], str] = {}
    corrections = []
    for correction in reading.corrections:
        words = reading.pages[correction.page - 1].words
        read[(correction.page, correction.words[0])] = " ".join(words[place][0] for place in correction.words)
        corrections.append({"page": correction.page, "words": list(correction.words), "text": correction.text,
                            "by": correction.by, "read": read[(correction.page, correction.words[0])]})  # fmt: skip
    pages = []
    for page in reading.pages:
        shown = []
        for number, words in enumerate(found[page.number], start=1):
            listed = []
            for place, text, left, top, right, bottom, sure, corrected in words:
                word = {"place": place, "text": text, "box": [left, top, right, bottom], "confidence": sure}
                if corrected:
                    word.update(corrected=True, read=read[(page.number, place)])
                listed.append(word)
            shown.append({"line": number, "words": listed})
        pages.append({"page": page.number, "width": page.width, "height": page.height, "lines": shown})
    return {
        "format": FORMAT,
        "document": reading.document,
        "sha256": reading.sha256,
        "dpi": reading.dpi,
        "engine": reading.engine,
        "words": sum(len(page.words) for page in reading.pages),
        "low": LOW,
        "corrections": corrections,
        "pages": pages,
    }


def picture(blob: bytes, page: int, dpi: int = 100) -> bytes:
    """A scan's page as a grey PNG picture, for a screen to show beside its reading. Needs pypdfium2."""
    try:
        import pypdfium2
    except ImportError:
        raise ScanRefused("pypdfium2, which draws a scan's pages, is not installed: uv sync --extra ocr") from None
    try:
        document = pypdfium2.PdfDocument(blob)
    except pypdfium2.PdfiumError as exc:
        raise ScanRefused(f"the PDF's pages cannot be drawn ({exc})") from None
    try:
        if not 1 <= page <= len(document):
            raise ScanRefused(f"the scan has no page {page}")
        drawn = document[page - 1]
        if max(drawn.get_size()) * dpi / 72 > MAX_SIDE:
            raise ScanRefused(f"page {page} is too large to draw at {dpi} dots per inch")
        bitmap = drawn.render(scale=dpi / 72, grayscale=True)
        return _png(bytes(bitmap.buffer), bitmap.width, bitmap.height, bitmap.stride)
    finally:
        document.close()


def _png(buffer: bytes, width: int, height: int, stride: int) -> bytes:
    """A grey picture as a PNG file: each row with no filter, the rows compressed once."""
    rows = b"".join(b"\x00" + buffer[row * stride : row * stride + width] for row in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # 8 bits a pixel, grey, no interlacing
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b"")


def check(used: Sequence[ScanReading], records: Iterable[Any]) -> list[Finding]:
    """E19 for each scan a run read through its reading, on every record read from the scan."""
    by_document: dict[str, list[str]] = {}
    for record in records:
        source = getattr(record, "source", None)
        if source is not None:
            by_document.setdefault(source.document_sha256, []).append(record.id)
    findings = []
    for reading in used:
        record_ids = tuple(sorted(by_document.get(reading.document, ())))
        low: list[dict[str, int]] = []
        corrected: list[dict[str, Any]] = []
        for page, page_lines in sorted(lines(reading).items()):
            for number, words in enumerate(page_lines, start=1):
                if any(word[6] < LOW and not word[7] for word in words):
                    low.append({"page": page, "line": number})
                corrected.extend({"page": page, "line": number, "by": correction.by}
                                 for word in words if word[7]
                                 for correction in reading.corrections
                                 if correction.page == page and correction.words[0] == word[0])  # fmt: skip
        dropped = sum(1 for correction in reading.corrections if not correction.text)
        detail = {
            "what": "figures read from a scan by OCR, for a CA to check against the scan",
            "document": reading.document,
            "reading": reading.sha256,
            "engine": reading.engine,
            "words": sum(len(page.words) for page in reading.pages),
            "low_confidence": {"under": LOW, "lines": len(low), "listed": low[:MAX_LISTED]},
            "corrections": corrected,
            "dropped": dropped,  # corrections that drop words, which have no line
            "excluded_if_rejected": list(record_ids),  # a CA who rejects the reading sets the scan's records aside
        }
        findings.append(Finding(
            id=finding_id(ID, VERSION, CODE, (*record_ids, reading.document)),
            check_id=ID,
            check_version=VERSION,
            code=CODE,
            severity="medium",
            record_ids=record_ids,
            detail=detail,
        ))  # fmt: skip
    return findings


TESSERACT = "ARTH_TESSERACT"  # names Tesseract's program when it is neither on the PATH nor where its installer puts it
WINDOWS_INSTALLER = "https://github.com/UB-Mannheim/tesseract/wiki"  # the build Tesseract's own pages list for Windows
# Where Tesseract's Windows installer puts it, for every user or for one, so a firm need not change the PATH
_WINDOWS_PLACES = (("ProgramFiles", ("Tesseract-OCR",)), ("ProgramFiles(x86)", ("Tesseract-OCR",)),
                   ("LOCALAPPDATA", ("Programs", "Tesseract-OCR")))  # fmt: skip


def find_tesseract(environ=None, windows: bool | None = None, which=None) -> str | None:
    """Tesseract's program: the one ARTH_TESSERACT names, else the one on the PATH, else, on Windows, the one where
    its installer puts it. None when there is none."""
    environ = os.environ if environ is None else environ
    which = shutil.which if which is None else which
    named = environ.get(TESSERACT, "").strip()
    if named:
        return named if Path(named).is_file() else None
    found = which("tesseract")
    if found:
        return found
    if os.name == "nt" if windows is None else windows:
        for variable, folders in _WINDOWS_PLACES:
            base = environ.get(variable, "").strip()
            if base and Path(base, *folders, "tesseract.exe").is_file():
                return str(Path(base, *folders, "tesseract.exe"))
    return None


def _missing() -> str:
    """Why no Tesseract was found: the place ARTH_TESSERACT names holds none, or it is not installed."""
    named = os.environ.get(TESSERACT, "").strip()
    if named:
        return f"{TESSERACT} names {named}, and there is no program there"
    return "Tesseract is not installed, and ArthTrace reads scans with it"


def how_to_install(windows: bool | None = None) -> str:
    """How to install Tesseract with English on this computer's system, in a few words."""
    if os.name == "nt" if windows is None else windows:
        return (f"install it with the Windows installer from {WINDOWS_INSTALLER}, keeping English; ArthTrace finds "
                "it there")  # fmt: skip
    if sys.platform == "darwin":
        return "brew install tesseract"
    return "apt install tesseract-ocr tesseract-ocr-eng, or your system's packages of them"


def ocr_status(language: str = LANGUAGE) -> dict[str, Any]:
    """Whether scans can be read on this computer: by which Tesseract, found where, with which languages, and when
    they cannot, why and how to make it so. Runs Tesseract twice, briefly."""
    tesseract = find_tesseract()
    status: dict[str, Any] = {"available": False, "tesseract": tesseract, "engine": None, "language": language,
                              "languages": [], "problem": None, "install": how_to_install()}  # fmt: skip
    if tesseract is None:
        status["problem"] = _missing()
        return status
    try:
        status["engine"] = _run([tesseract, "--version"]).splitlines()[0].strip()
        listed = _run([tesseract, "--list-langs"]).splitlines()[1:]  # under its first line, which names the folder
        status["languages"] = sorted(line.strip() for line in listed if line.strip())
    except ScanRefused as exc:
        status["problem"] = f"Tesseract was found at {tesseract} but did not answer: {exc}"
        return status
    if language not in status["languages"]:
        status["problem"] = f"Tesseract has no data for the language {language}"
    elif importlib.util.find_spec("pypdfium2") is None:
        status["problem"] = ("pypdfium2, which draws a scan's pages for Tesseract, is not installed: "
                             "uv sync --extra ocr")  # fmt: skip
    else:
        status["available"] = True
    return status


def read(blob: bytes, *, dpi: int = DPI, language: str = LANGUAGE) -> dict[str, Any]:
    """A scanned PDF's reading, by OCR, ready to keep as JSON: each page rendered at dpi and read by
    Tesseract. Needs pypdfium2 (uv sync --extra ocr) and Tesseract with the language's data. Raises
    ScanRefused, with the reason, for a file it cannot read."""
    if not pdf.is_pdf(blob):
        raise ScanRefused("not a PDF file")
    if pdf.is_locked(blob):
        raise ScanRefused(pdf.LOCKED)
    try:
        pdf.read(blob)
    except pdf.Scanned:
        pass
    except pdf.PdfRefused as exc:
        raise ScanRefused(str(exc)) from exc
    else:
        raise ScanRefused("the PDF has text of its own, which ArthTrace reads as it is: it needs no reading")
    tesseract = find_tesseract()
    if tesseract is None:
        raise ScanRefused(f"{_missing()}: {how_to_install()}")
    try:
        import pypdfium2
        import pypdfium2.version
    except ImportError:
        said = "pypdfium2, which draws a scan's pages for Tesseract, is not installed: uv sync --extra ocr"
        raise ScanRefused(said) from None
    version = _run([tesseract, "--version"]).splitlines()[0].strip()
    if language not in _run([tesseract, "--list-langs"]).split():
        raise ScanRefused(f"Tesseract has no data for the language {language}: {how_to_install()}")
    try:
        document = pypdfium2.PdfDocument(blob)
    except pypdfium2.PdfiumError as exc:
        raise ScanRefused(f"the PDF's pages cannot be drawn ({exc})") from None
    try:
        if len(document) > pdf.MAX_PAGES:
            raise ScanRefused(f"the PDF has more than {pdf.MAX_PAGES} pages")
        pages = []
        with tempfile.TemporaryDirectory(prefix="arth-scan-") as folder:
            for index in range(len(document)):
                page = document[index]
                if max(page.get_size()) * dpi / 72 > MAX_SIDE:
                    raise ScanRefused(f"page {index + 1} is too large to read at {dpi} dots per inch")
                try:
                    bitmap = page.render(scale=dpi / 72, grayscale=True)
                except pypdfium2.PdfiumError as exc:
                    raise ScanRefused(f"page {index + 1} cannot be drawn ({exc})") from None
                picture = Path(folder) / f"page-{index + 1}.pgm"
                picture.write_bytes(_pgm(bytes(bitmap.buffer), bitmap.width, bitmap.height, bitmap.stride))
                said = _run([tesseract, str(picture), "stdout", "-l", language, "--psm", str(PAGE_MODE),
                             "--dpi", str(dpi), "tsv"])  # fmt: skip
                picture.unlink()
                pages.append({"page": index + 1, "width": bitmap.width, "height": bitmap.height,
                              "words": _words(said, bitmap.width, bitmap.height)})  # fmt: skip
    finally:
        document.close()
    renderer = f"pdfium {pypdfium2.version.PDFIUM_INFO}"
    engine = {"ocr": version, "language": language, "page_mode": PAGE_MODE, "renderer": renderer}
    return {"format": FORMAT, "document": document_id(blob), "dpi": dpi, "engine": engine, "pages": pages,
            "corrections": []}  # fmt: skip


def dumps(raw: dict[str, Any]) -> str:
    """A reading as a file: JSON with one word to a line, so a CA can find a word and correct it. The same
    reading always gives the same text."""

    def one(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))

    head = ",\n".join(f" {one(key)}: {one(raw[key])}" for key in ("format", "document", "dpi", "engine"))
    pages = []
    for page in raw["pages"]:
        words = ",\n".join(f"   {one(word)}" for word in page["words"])
        size = f'{one("page")}: {page["page"]}, {one("width")}: {page["width"]}, {one("height")}: {page["height"]}'
        pages.append(f"  {{{size}, {one('words')}: [\n{words}\n  ]}}" if words else f"  {{{size}, {one('words')}: []}}")
    corrections = ",\n".join(f"  {one(item)}" for item in raw.get("corrections", []))
    tail = f' {one("corrections")}: [\n{corrections}\n ]' if corrections else f' {one("corrections")}: []'
    return "{\n" + head + ',\n "pages": [\n' + ",\n".join(pages) + "\n ],\n" + tail + "\n}\n"


def _run(command: list[str]) -> str:
    environment = dict(os.environ, OMP_THREAD_LIMIT="1")  # one thread: Tesseract is as fast, and steadier
    try:
        done = subprocess.run(command, capture_output=True, timeout=_TIMEOUT, env=environment, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanRefused(f"Tesseract could not read the page ({type(exc).__name__})") from None
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise ScanRefused(f"Tesseract could not read the page ({said[-1][:200] if said else done.returncode})")
    try:
        return done.stdout.decode("utf-8") or done.stderr.decode("utf-8")
    except UnicodeDecodeError:
        raise ScanRefused("Tesseract wrote something that is not UTF-8 text, so its reading cannot be used") from None


def _pgm(buffer: bytes, width: int, height: int, stride: int) -> bytes:
    """A grey picture as a PGM file, which Tesseract reads: a short header, then each row's bytes."""
    rows = b"".join(buffer[row * stride : row * stride + width] for row in range(height))
    return f"P5\n{width} {height}\n255\n".encode("ascii") + rows


def _words(said: str, width: int, height: int) -> list[list[Any]]:
    """The words of Tesseract's TSV output, in the order it read them: text, box and confidence."""
    found = []
    rows = said.splitlines()
    titles = rows[0].split("\t") if rows else []
    if titles[:1] != ["level"] or "text" not in titles:
        raise ScanRefused("Tesseract's output is not the table ArthTrace asks it for")
    at = {title: index for index, title in enumerate(titles)}
    for row in rows[1:]:
        cells = row.split("\t")
        if len(cells) != len(titles) or cells[at["level"]] != "5":
            continue
        text = " ".join(cells[at["text"]].split())
        if not text:
            continue
        left, top = int(cells[at["left"]]), int(cells[at["top"]])
        right, bottom = min(left + int(cells[at["width"]]), width), min(top + int(cells[at["height"]]), height)
        sure = min(max(round(float(cells[at["conf"]])), 0), 100)
        if len(text) > MAX_TEXT:
            raise ScanRefused(f"Tesseract read a word of more than {MAX_TEXT} characters, which is not a word")
        found.append([text, left, top, right, bottom, sure])
    return found
