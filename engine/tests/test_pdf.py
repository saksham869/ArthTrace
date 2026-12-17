"""The kernel's PDF reader: text by page and line, columns by position, and the PDFs it refuses.

The PDFs come from testpack/pdf_samples.py, which writes them byte by byte; Example Global Brokerage
is made up.
"""
from __future__ import annotations

import re

import pytest

from arth_engine.kernel import pdf

import pdf_samples  # testpack is on the path (conftest.py)

COLUMNS = ("Pay date", "Security", "ISIN", "Country", "Currency", "Gross", "Tax withheld")
END = re.compile(r"^Total\b")
FOOTER = re.compile(r"^Made-up statement\b|\bPage \d+ of \d+$")


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    yield
    pdf.forget()


def test_lines_are_numbered_from_the_top_of_each_page():
    text = pdf.read(pdf_samples.STATEMENT)
    assert [page.number for page in text.pages] == [1, 2]
    first, second = text.pages
    assert [line.text for line in first.lines[:2]] == ["Example Global Brokerage", "Dividend and withholding statement"]
    assert first.lines[6].number == 7
    assert first.lines[6].text == "15 Sep 2025 Example Software Inc US0000000001 US USD 40.00 10.00"
    assert second.lines[3].text == "10 Mar 2026 Sample Pharma plc GB0000000002 GB GBP 80.00 0.00"
    assert [line.top for line in first.lines] == sorted(line.top for line in first.lines)
    assert first.lines[-1].text == "Made-up statement for ArthTrace tests. Not issued by any real company. Page 1 of 2"


def test_a_watermark_drawn_at_an_angle_is_left_out():
    text = pdf.read(pdf_samples.STATEMENT)
    assert [page.angled for page in text.pages] == [7, 7]  # M, A, D, E, -, U, P on each page
    assert not any("MADE" in line.text or line.text in "MADE-UP" for line in text.lines())


def test_columns_are_split_at_wide_gaps_and_words_stay_together():
    header = pdf.read(pdf_samples.STATEMENT).pages[0].lines[5]
    assert tuple(segment.text for segment in header.segments()) == COLUMNS
    row = pdf.read(pdf_samples.STATEMENT).pages[0].lines[7]
    assert row.cut([110, 230, 430]) == ("20 Nov 2025", "Example Software Inc", "US0000000001 US USD", "123.45 30.86")


def test_a_table_is_read_under_its_header_on_every_page():
    found = pdf.table(pdf.read(pdf_samples.STATEMENT), COLUMNS, end=END, skip=FOOTER)
    assert [(row.page, row.line) for row in found.rows] == [(1, 7), (1, 8), (2, 4)]
    assert dict(found.rows[1].cells) == {
        "Pay date": "20 Nov 2025",
        "Security": "Example Software Inc",
        "ISIN": "US0000000001",
        "Country": "US",
        "Currency": "USD",
        "Gross": "123.45",  # right-aligned, wider than its title, and still under it
        "Tax withheld": "30.86",
    }
    assert found.columns is not None
    assert [found.columns.split(line) for line in found.after[:2]] == [
        ("Total", "", "", "", "USD", "163.45", "40.86"),
        ("Total", "", "", "", "GBP", "80.00", "0.00"),
    ]


def test_without_its_header_a_table_has_no_rows_and_no_columns():
    found = pdf.table(pdf.read(pdf_samples.OTHER), COLUMNS, end=END, skip=FOOTER)
    assert (found.rows, found.columns, found.after) == ((), None, ())


def test_the_same_bytes_give_the_same_text():
    first = pdf.read(pdf_samples.STATEMENT)
    pdf.forget()
    assert pdf.read(pdf_samples.STATEMENT) == first
    assert all(round(char.x0, 2) == char.x0 for line in first.lines() for char in line.chars)


def test_a_character_drawn_twice_on_itself_is_kept_once():
    fake_bold = b"BT /F1 12 Tf 1 0 0 1 50 700 Tm (Bold) Tj ET\nBT /F1 12 Tf 1 0 0 1 50.4 700 Tm (Bold) Tj ET\n"
    assert [line.text for line in pdf.read(pdf_samples.build([fake_bold])).lines()] == ["Bold"]


def test_double_letters_stay_even_in_a_small_font():
    small = b"BT /F1 6 Tf 1 0 0 1 50 700 Tm (Shell plc, Rolls and Phillips) Tj ET\n"
    assert [line.text for line in pdf.read(pdf_samples.build([small])).lines()] == ["Shell plc, Rolls and Phillips"]


def test_a_text_is_kept_by_the_file_hash_and_read_once():
    first = pdf.read(pdf_samples.STATEMENT)
    assert pdf.read(bytes(pdf_samples.STATEMENT)) is first
    pdf.forget()
    assert pdf.read(pdf_samples.STATEMENT) is not first


def test_text_drawn_in_pieces_gets_its_spaces_from_the_gaps():
    pieces = b"BT /F1 10 Tf 1 0 0 1 50 700 Tm (Gross) Tj ET\nBT /F1 10 Tf 1 0 0 1 82 700 Tm (amount) Tj ET\n"
    assert [line.text for line in pdf.read(pdf_samples.build([pieces])).lines()] == ["Gross amount"]


@pytest.mark.parametrize(
    ("blob", "reason"),
    [
        (b"pay_date,payer\n", "not a PDF file"),
        (b"%PDF-1.4\nnot really a PDF", "cannot be read"),
        (pdf_samples.LOCKED, "password-protected"),
        (pdf_samples.SCANNED, "no text, only pictures"),
    ],
)
def test_pdfs_it_cannot_read_are_refused_with_the_reason(blob, reason):
    with pytest.raises(pdf.PdfRefused, match=reason):
        pdf.read(blob)


def test_a_pdf_longer_than_the_limit_is_refused(monkeypatch):
    monkeypatch.setattr(pdf, "MAX_PAGES", 1)
    with pytest.raises(pdf.PdfRefused, match="more than 1 pages"):
        pdf.read(pdf_samples.STATEMENT)


def test_the_sample_pdfs_are_the_same_on_every_write():
    assert pdf_samples.build(pdf_samples.statement_pages(pdf_samples.ROWS, pdf_samples.totals(pdf_samples.ROWS))) == (
        pdf_samples.STATEMENT
    )
    assert pdf_samples.STATEMENT.startswith(b"%PDF-1.4") and pdf_samples.LOCKED != pdf_samples.STATEMENT
