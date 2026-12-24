"""Scanned PDFs read through their readings (kernel/scans.py).

The scan comes from testpack/bank_samples.py: Example Bank's made-up statement as black-and-white
pictures with no text (fixtures/example-bank-scan.pdf), and its reading as Tesseract read it, with three
balances read as two words each and "No./" read as "No/" in both headers. A CA's five corrections make
the reading say what the scan shows, and the statement's PDF map then reads the scan as it reads the PDF
with text: the same lines, at the same pages and lines.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from collections import Counter
from pathlib import Path

import pytest

from arth_engine import cli
from arth_engine.errors import CaseFileError, RowError
from arth_engine.kernel import maps, pdf, scans
from arth_engine.kernel.ids import document_id
from arth_engine.local import load_case, local_ports
from arth_engine.packs import LEDGER_BANK
from arth_engine.packs.banking.adapters import bank_map
from arth_engine.packs.banking.model import BankLine
from arth_engine.runner import run

import bank_samples  # testpack is on the path (conftest.py)
import ledger_samples

OCR = scans.find_tesseract() is not None and importlib.util.find_spec("pypdfium2") is not None
REQUIRED = bool(os.environ.get("ARTH_REQUIRE_OCR"))  # CI's formula-check job: the OCR tests run, never skip


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    yield
    pdf.forget()


def reading(raw: dict | None = None) -> scans.ScanReading:
    return scans.parse(copy.deepcopy(raw if raw is not None else bank_samples.EXAMPLE_SCAN_READING), "test")


def statement_lines(blob: bytes, texts: dict | None = None):
    adapter = bank_map.MappedBankStatement(maps.parse(dict(bank_samples.EXAMPLE_PDF_MAP), "test"))
    with pdf.scans(texts or {}):
        assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
        rows = adapter.parse(blob, adapter.statement_map.layout, document_id(blob), "statement.pdf")
    lines = sorted(adapter.map(rows, adapter.statement_map.layout, "statement.pdf"), key=lambda line: line.sequence)
    return [(line.source.page, line.source.row, line.posted, line.narration, line.debit, line.credit, line.balance)
            for line in lines]  # fmt: skip


def test_a_scan_reads_through_its_corrected_reading_into_the_pdfs_lines_at_the_same_places():
    read = reading()
    assert read.document == document_id(bank_samples.EXAMPLE_SCAN)
    scanned = statement_lines(bank_samples.EXAMPLE_SCAN, {read.document: scans.text(read)})
    assert scanned == statement_lines(bank_samples.EXAMPLE_PDF) and len(scanned) == 24


def test_a_misread_reading_is_refused_where_it_misreads():
    raw = reading(bank_samples.EXAMPLE_SCAN_OCR)
    adapter = bank_map.MappedBankStatement(maps.parse(dict(bank_samples.EXAMPLE_PDF_MAP), "test"))
    with pdf.scans({raw.document: scans.text(raw)}):
        assert adapter.detect(bank_samples.EXAMPLE_SCAN) is None
        assert "Ref No./Cheque No." in adapter.explain(bank_samples.EXAMPLE_SCAN)  # the header reads "No/"
    headers = [item for item in bank_samples.SCAN_CORRECTIONS if item["text"] == "No./"]
    half = reading(dict(bank_samples.EXAMPLE_SCAN_OCR, corrections=headers))
    with pytest.raises(RowError, match="page 1, line 18, column Balance: '2,31 ,649.60' is not a number"):
        statement_lines(bank_samples.EXAMPLE_SCAN, {half.document: scans.text(half)})


def test_without_its_reading_a_scan_is_refused_as_a_scan():
    with pytest.raises(pdf.Scanned, match="no text, only pictures .*arth ocr"):
        pdf.read(bank_samples.EXAMPLE_SCAN)
    other = reading()
    with pdf.scans({"0" * 64: scans.text(other)}), pytest.raises(pdf.Scanned):
        pdf.read(bank_samples.EXAMPLE_SCAN)
    with pdf.scans({other.document: scans.text(other)}) as scanned:
        assert len(pdf.read(bank_samples.EXAMPLE_SCAN).pages) == 2
    assert scanned == {other.document}


def test_words_make_lines_and_corrections_replace_or_drop_words():
    raw = {
        "format": scans.FORMAT, "document": "a" * 64, "dpi": 72, "engine": {"ocr": "made up"},
        "pages": [{"page": 1, "width": 600, "height": 800, "words": [
            ["Date", 40, 100, 70, 110, 95], ["Balance", 300, 101, 360, 111, 95],
            ["01/04/2025", 40, 120, 90, 130, 70], ["2,31", 300, 121, 320, 131, 60], [",649.60", 324, 120, 360, 130, 61],
            ["smudge", 500, 400, 530, 410, 12],
        ]}],
        "corrections": [{"page": 1, "words": [3, 4], "text": "2,31,649.60", "by": "CA-01"},
                        {"page": 1, "words": [5], "text": "", "by": "CA-01"}],
    }  # fmt: skip
    read = reading(raw)
    page = scans.text(read).pages[0]
    assert [(line.number, line.text, line.top) for line in page.lines] == [(1, "Date Balance", 100.0),
                                                                            (2, "01/04/2025 2,31,649.60", 120.0)]
    assert [(segment.text, segment.x0, segment.x1) for segment in page.lines[1].segments()] == [
        ("01/04/2025", 40.0, 90.0), ("2,31,649.60", 300.0, 360.0)]  # the corrected word spans both boxes
    (finding,) = scans.check([read], [])
    assert finding.code == "E19" and finding.detail["low_confidence"] == {"under": 80, "lines": 1, "listed": [
        {"page": 1, "line": 2}]}  # the date's 70: the corrected words count as checked, the dropped one is gone
    assert (finding.detail["corrections"], finding.detail["dropped"]) == ([{"page": 1, "line": 2, "by": "CA-01"}], 1)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"format": "arthtrace.scan_reading/v0"}, 'format must be "arthtrace.scan_reading/v1"'),
        ({"document": "not a hash"}, "document must be the scanned PDF's SHA-256"),
        ({"dpi": 30}, "dpi must be the dots per inch"),
        ({"engine": {"ocr": 1.5}}, "engine names what read the scan"),
        ({"pages": []}, "pages lists each page of the scan"),
        ({"extra": 1}, "unknown: extra"),
        ({"corrections": [{"page": 3, "words": [1], "text": "x", "by": "CA-01"}]}, "correction 1: page is one of"),
        ({"corrections": [{"page": 1, "words": [5, 7], "text": "x", "by": "CA-01"}]}, "words in a row on page 1"),
        ({"corrections": [{"page": 1, "words": [5], "text": "x", "by": "Asha Verma"}]}, "the CA's reference"),
        ({"corrections": [{"page": 1, "words": [5], "text": " x", "by": "CA-01"}]}, 'or "" to drop them'),
        ({"corrections": [{"page": 1, "words": [5], "text": "x", "by": "CA-01"},
                          {"page": 1, "words": [4, 5], "text": "y", "by": "CA-01"}]}, "on page 1 is corrected twice"),
    ],
)
def test_a_reading_that_does_not_hold_together_is_refused(change, said):
    raw = dict(copy.deepcopy(bank_samples.EXAMPLE_SCAN_OCR), **change)
    with pytest.raises(CaseFileError, match=said.replace("(", r"\(")):
        scans.parse(raw, "test")


@pytest.mark.parametrize(
    ("word", "said"),
    [
        (["x", 10, 10, 5, 20, 90], "the box lies on the page"),
        (["x", 10, 10, 20, 20, 101], "the confidence is from 0 to 100"),
        (["x", 10.5, 10, 20, 20, 90], "its box in whole pixels"),
        (["x ", 10, 10, 20, 20, 90], "no space at either end"),
    ],
)
def test_a_word_that_does_not_hold_together_is_refused(word, said):
    raw = copy.deepcopy(bank_samples.EXAMPLE_SCAN_OCR)
    raw["pages"][0]["words"][3] = word
    with pytest.raises(CaseFileError, match=f"page 1, word 3: .*{said}"):
        scans.parse(raw, "test")


def test_the_reading_file_keeps_one_word_to_a_line_and_its_hash_covers_the_corrections():
    text = bank_samples.SCAN_READING_TEXT
    assert scans.dumps(bank_samples.EXAMPLE_SCAN_OCR) == text and json.loads(text) == bank_samples.EXAMPLE_SCAN_OCR
    assert '\n   ["2,31", 2116, 1068, 2172, 1097, 64],\n' in text
    corrected = scans.dumps(bank_samples.EXAMPLE_SCAN_READING)
    assert corrected.encode() == bank_samples.reading_file()
    assert reading().sha256 != reading(bank_samples.EXAMPLE_SCAN_OCR).sha256
    assert reading().sha256 == scans.parse(json.loads(corrected), "again").sha256


def scan_case(folder: Path, **changes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in bank_samples.SCAN_FILES.items():
        (folder / name).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(dict(bank_samples.SCAN_CASE, **changes)), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), LEDGER_BANK, local_ports(folder))


def text_pdf_case(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ledger.pdf").write_bytes(ledger_samples.LEDGER)
    (folder / "example-bank.pdf").write_bytes(bank_samples.EXAMPLE_PDF)
    (folder / "map.json").write_text(json.dumps(bank_samples.EXAMPLE_PDF_MAP), encoding="utf-8")
    case = dict(bank_samples.CASE, documents=["ledger.pdf", "example-bank.pdf"], maps=["map.json"])
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return folder


def lines_of(result) -> list[tuple]:
    return sorted((line.source.page, line.source.row, line.posted, line.debit, line.credit, line.balance)
                  for line in result.records if isinstance(line, BankLine))  # fmt: skip


def test_a_case_reads_its_scan_through_the_reading_it_keeps_and_raises_e19_for_a_ca(tmp_path):
    scanned = run_case(scan_case(tmp_path / "scan"))
    printed = run_case(text_pdf_case(tmp_path / "printed"))
    assert lines_of(scanned) == lines_of(printed) and scanned.computed.totals == printed.computed.totals
    (finding,) = scanned.findings
    found = (finding.code, finding.check_id, finding.severity, len(finding.record_ids))
    assert found == ("E19", "SCAN-READ", "medium", 24)
    detail = finding.detail
    assert (detail["document"], detail["words"], detail["dropped"]) == (document_id(bank_samples.EXAMPLE_SCAN), 349, 0)
    assert detail["engine"]["ocr"] == "tesseract 5.3.4" and len(detail["corrections"]) == 5
    assert all(set(item) == {"page", "line", "by"} for item in detail["corrections"])  # never the text
    (entry,) = scanned.manifest["readings"]
    assert entry == {"document": detail["document"], "sha256": scanned.readings[0].sha256, "engine": detail["engine"],
                     "corrections": [{"page": 1, "by": "CA-01"}] * 4 + [{"page": 2, "by": "CA-01"}]}  # fmt: skip
    assert {"id": "SCAN-READ", "version": "0.1.0"} in scanned.manifest["checks"]
    assert "1 scan(s) read through their readings" in dict(scanned.stages)["parse"]
    assert "readings" not in printed.manifest and "SCAN-READ" not in json.dumps(printed.manifest["checks"])


def test_a_ca_who_rejects_the_reading_sets_the_scans_lines_aside(tmp_path):
    first = run_case(scan_case(tmp_path / "open"))
    (finding,) = first.findings
    rejected = scan_case(tmp_path / "rejected", decisions=[
        {"exception_id": finding.id, "decision": "rejected", "reviewer_ref": "CA-01"}])  # fmt: skip
    with pytest.raises(CaseFileError, match="needs a bank statement, and this case has none"):
        run_case(rejected)  # the scan was the case's one bank statement: nothing is left to reconcile
    accepted = run_case(scan_case(tmp_path / "accepted", decisions=[
        {"exception_id": finding.id, "decision": "accepted", "reviewer_ref": "CA-01"}]))  # fmt: skip
    assert accepted.excluded_record_ids == frozenset() and accepted.computed.totals == first.computed.totals


def test_a_reading_must_be_of_a_scan_in_the_case(tmp_path):
    case = scan_case(tmp_path / "none", documents=["ledger.pdf"])
    with pytest.raises(CaseFileError, match="a reading is of a file that is not in the case"):
        run_case(case)
    printed = text_pdf_case(tmp_path / "printed")
    raw = dict(copy.deepcopy(bank_samples.EXAMPLE_SCAN_READING), document=document_id(bank_samples.EXAMPLE_PDF))
    (printed / "reading.json").write_text(json.dumps(raw), encoding="utf-8")
    case = json.loads((printed / "case.json").read_text())
    (printed / "case.json").write_text(json.dumps(dict(case, readings=["reading.json"])), encoding="utf-8")
    with pytest.raises(CaseFileError, match="example-bank.pdf has text of its own, which ArthTrace reads as it is"):
        run_case(printed)
    twice = scan_case(tmp_path / "twice", readings=["example-bank-scan.reading.json", "copy.json"])
    (twice / "copy.json").write_bytes(bank_samples.reading_file())
    with pytest.raises(CaseFileError, match="example-bank-scan.pdf has two readings"):
        run_case(twice)


def test_arth_map_check_tries_a_map_on_a_scan_through_its_reading(tmp_path, capsys):
    folder = scan_case(tmp_path / "scan")
    args = ["map", "check", str(folder / "example-bank-scan.pdf"), str(folder / "example-bank-pdf.map.json")]
    assert cli.main(args) == 1 and "no text, only pictures" in capsys.readouterr().out
    assert cli.main([*args, "--reading", str(folder / "example-bank-scan.reading.json")]) == 0
    assert "24 lines, from page 1, line 9 to page 2" in capsys.readouterr().out


def test_arth_ocr_refuses_a_pdf_with_text_and_a_reading_that_exists(tmp_path, capsys):
    printed = tmp_path / "example-bank.pdf"
    printed.write_bytes(bank_samples.EXAMPLE_PDF)
    assert cli.main(["ocr", str(printed)]) == 2
    assert "has text of its own, which ArthTrace reads as it is" in capsys.readouterr().err
    scan = tmp_path / "scan.pdf"
    scan.write_bytes(bank_samples.EXAMPLE_SCAN)
    (tmp_path / "scan.reading.json").write_text("{}", encoding="utf-8")
    assert cli.main(["ocr", str(scan)]) == 2 and "already exists" in capsys.readouterr().err


@pytest.mark.skipif(not OCR and not REQUIRED, reason="Tesseract or pypdfium2 is not installed")
def test_tesseract_reads_the_scan_as_the_kept_reading_says(tmp_path, capsys):
    """OCR can read a page a little differently on another computer, so this checks the words, not the bytes:
    the kept reading, not a new one, is what runs read."""
    scan = tmp_path / "example-bank-scan.pdf"
    scan.write_bytes(bank_samples.EXAMPLE_SCAN)
    assert cli.main(["ocr", str(scan)]) == 0
    assert "2 page(s), " in capsys.readouterr().out
    fresh = json.loads((tmp_path / "example-bank-scan.reading.json").read_text(encoding="utf-8"))
    assert (fresh["dpi"], fresh["corrections"]) == (300, [])
    assert fresh["document"] == bank_samples.EXAMPLE_SCAN_OCR["document"]
    kept = [word[0] for page in bank_samples.EXAMPLE_SCAN_OCR["pages"] for word in page["words"]]
    read = [word[0] for page in fresh["pages"] for word in page["words"]]
    same = sum((Counter(read) & Counter(kept)).values())  # the words both readings hold, as many times as both do
    assert same >= 0.98 * len(kept), (same, len(read), len(kept))


def test_a_screen_shows_the_reading_line_by_line_and_what_ocr_read_where_a_ca_corrected_it():
    shown = scans.summary(scans.parse(bank_samples.EXAMPLE_SCAN_READING, "test"))
    assert (shown["words"], shown["low"], [len(page["lines"]) for page in shown["pages"]]) == (349, 80, [28, 22])
    balance = next(word for line in shown["pages"][0]["lines"] for word in line["words"] if word["place"] == 105)
    assert balance == {"place": 105, "text": "2,31,649.60", "box": balance["box"], "confidence": 100, "corrected": True,
                       "read": "2,31 ,649.60"}  # fmt: skip
    assert [(item["page"], item["words"], item["read"]) for item in shown["corrections"][:2]] == [
        (1, [26], "No/"),
        (1, [105, 106], "2,31 ,649.60"),
    ]
    assert json.loads(json.dumps(shown)) == shown  # whole numbers and text only, as a screen takes it


@pytest.mark.skipif(importlib.util.find_spec("pypdfium2") is None and not REQUIRED, reason="pypdfium2 is not installed")
def test_a_scans_page_is_drawn_as_a_grey_picture_to_check_the_reading_against():
    import struct
    import zlib

    drawn = scans.picture(bank_samples.EXAMPLE_SCAN, 2)
    width, height, depth, kind = struct.unpack(">IIBB", drawn[16:26])
    assert drawn[:8] == b"\x89PNG\r\n\x1a\n" and (width, height, depth, kind) == (827, 1170, 8, 0)
    data = drawn[drawn.index(b"IDAT") + 4 : drawn.index(b"IEND") - 8]
    rows = zlib.decompress(data)
    assert len(rows) == (width + 1) * height and rows[0] == 0  # each row unfiltered
    assert min(rows[1 : width + 1]) > 200  # the top of the page is paper
    with pytest.raises(scans.ScanRefused, match="the scan has no page 3"):
        scans.picture(bank_samples.EXAMPLE_SCAN, 3)
    with pytest.raises(scans.ScanRefused, match="too large to draw"):
        scans.picture(bank_samples.EXAMPLE_SCAN, 1, dpi=5000)


def test_tesseract_is_found_where_it_is_named_on_the_path_or_where_its_windows_installer_puts_it(tmp_path):
    named = tmp_path / "tools" / "tesseract"
    named.parent.mkdir()
    named.write_text("")
    on_path = lambda name: "/usr/bin/tesseract"  # noqa: E731
    nowhere = lambda name: None  # noqa: E731
    assert scans.find_tesseract({"ARTH_TESSERACT": str(named)}, windows=False, which=on_path) == str(named)
    assert scans.find_tesseract({"ARTH_TESSERACT": str(tmp_path / "gone")}, windows=False, which=on_path) is None
    assert scans.find_tesseract({}, windows=False, which=on_path) == "/usr/bin/tesseract"
    every = tmp_path / "Program Files" / "Tesseract-OCR" / "tesseract.exe"  # installed for every user
    one = tmp_path / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe"  # or for one
    places = {"ProgramFiles": str(tmp_path / "Program Files"), "LOCALAPPDATA": str(tmp_path / "Local")}
    assert scans.find_tesseract(places, windows=True, which=nowhere) is None
    one.parent.mkdir(parents=True)
    one.write_text("")
    assert scans.find_tesseract(places, windows=True, which=nowhere) == str(one)
    every.parent.mkdir(parents=True)
    every.write_text("")
    assert scans.find_tesseract(places, windows=True, which=nowhere) == str(every)
    assert scans.find_tesseract(places, windows=False, which=nowhere) is None  # elsewhere, the PATH alone
    assert scans.find_tesseract(places, windows=True, which=on_path) == "/usr/bin/tesseract"  # the PATH first


def test_how_to_install_tesseract_names_the_windows_installer_on_windows():
    assert scans.WINDOWS_INSTALLER in scans.how_to_install(windows=True)
    assert "tesseract" in scans.how_to_install(windows=False)


def test_with_no_tesseract_the_ocr_status_says_why_and_how_to_install_it(monkeypatch):
    monkeypatch.setattr(scans, "find_tesseract", lambda: None)
    status = scans.ocr_status()
    assert status["available"] is False and status["tesseract"] is None and status["engine"] is None
    assert "not installed" in status["problem"] and status["install"] == scans.how_to_install()
    monkeypatch.setenv("ARTH_TESSERACT", "/nowhere/tesseract")
    assert scans.ocr_status()["problem"] == "ARTH_TESSERACT names /nowhere/tesseract, and there is no program there"


@pytest.mark.skipif(not OCR and not REQUIRED, reason="Tesseract or pypdfium2 is not installed")
def test_the_ocr_status_names_the_tesseract_that_reads_scans_and_its_languages():
    status = scans.ocr_status()
    assert status["available"] is True and status["problem"] is None
    assert status["engine"].startswith("tesseract ") and "eng" in status["languages"] and status["tesseract"]
