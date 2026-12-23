"""The kernel's PDF reader: text by page and line, columns by position, and the PDFs it refuses.

The PDFs come from testpack/pdf_samples.py and testpack/ledger_samples.py, which write them byte by
byte; Example Global Brokerage and the sample ledger's client are made up.
"""
from __future__ import annotations

import re

import pytest

from arth_engine.kernel import pdf

import ledger_samples  # testpack is on the path (conftest.py)
import pdf_samples
import pdf_writer

COLUMNS = ("Pay date", "Security", "ISIN", "Country", "Currency", "Gross", "Tax withheld")
END = re.compile(r"^Total\b")
FOOTER = re.compile(r"^Made-up statement\b|\bPage \d+ of \d+$")
LEDGER = ("Transaction Date", "Settlement Date", "Exchange", "Segment Type", "Settlement Number", "Bill Cheque No.",
          "Transaction Type", "Particulars/narration", "Voucher No.", "Credit(Rs.)", "Debit(Rs.)", "Closing Balance")
WRAPS = ("Bill Cheque No.", "Voucher No.")


def _page(*lines: tuple[float, tuple[tuple[float, str], ...]]) -> bytes:
    """A one-page PDF with each (x, text) piece drawn at 9 points on its line's baseline."""
    page = b"".join(pdf_writer.text("F1", 9, x, y, text) for y, pieces in lines for x, text in pieces)
    return pdf_writer.build([page])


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
    assert [line.text for line in pdf.read(pdf_writer.build([fake_bold])).lines()] == ["Bold"]


def test_double_letters_stay_even_in_a_small_font():
    small = b"BT /F1 6 Tf 1 0 0 1 50 700 Tm (Shell plc, Rolls and Phillips) Tj ET\n"
    assert [line.text for line in pdf.read(pdf_writer.build([small])).lines()] == ["Shell plc, Rolls and Phillips"]


def test_a_text_is_kept_by_the_file_hash_and_read_once():
    first = pdf.read(pdf_samples.STATEMENT)
    assert pdf.read(bytes(pdf_samples.STATEMENT)) is first
    pdf.forget()
    assert pdf.read(pdf_samples.STATEMENT) is not first


def test_text_drawn_in_pieces_gets_its_spaces_from_the_gaps():
    pieces = b"BT /F1 10 Tf 1 0 0 1 50 700 Tm (Gross) Tj ET\nBT /F1 10 Tf 1 0 0 1 82 700 Tm (amount) Tj ET\n"
    assert [line.text for line in pdf.read(pdf_writer.build([pieces])).lines()] == ["Gross amount"]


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
    assert pdf_writer.build(pdf_samples.statement_pages(pdf_samples.ROWS, pdf_samples.totals(pdf_samples.ROWS))) == (
        pdf_samples.STATEMENT
    )
    assert pdf_samples.STATEMENT.startswith(b"%PDF-1.4") and pdf_samples.LOCKED != pdf_samples.STATEMENT


def test_a_header_printed_over_two_lines_is_found_and_its_titles_joined():
    text = pdf.read(ledger_samples.LEDGER)
    header, below = text.pages[0].lines[3:5]
    assert pdf.Columns.find(header, LEDGER) is None
    columns = pdf.Columns.find(header, LEDGER, below)
    assert columns is not None and columns.titles == LEDGER
    assert columns.spans[0] == (header.segments()[0].x0, header.segments()[0].x1)  # "Date" sits inside "Transaction"


def test_values_wrapped_onto_the_next_line_join_their_row_with_the_line_break_kept():
    found = pdf.table(pdf.read(ledger_samples.LEDGER), LEDGER, key="Transaction Date", wraps=WRAPS)
    assert [(row.page, row.line) for row in found.rows] == [(1, line) for line in range(6, 31, 2)]
    withdrawal = dict(found.rows[1].cells)
    entry, _ = ledger_samples.printed()[1]
    assert withdrawal["Bill Cheque No."].replace("\n", "") == entry.bill  # broken after a hyphen
    assert withdrawal["Bill Cheque No."].count("\n") == 1 and withdrawal["Voucher No."].count("\n") == 1
    assert withdrawal["Voucher No."].replace("\n", "") == entry.voucher
    assert (withdrawal["Debit(Rs.)"], withdrawal["Closing Balance"]) == ("12000", "9869.75")
    deposit = dict(found.rows[-2].cells)
    assert (deposit["Segment Type"], deposit["Bill Cheque No."]) == ("GROWW_UPI", "")  # a deposit has no reference


def test_without_a_key_every_line_is_a_row_of_its_own():
    found = pdf.table(pdf.read(ledger_samples.LEDGER), LEDGER)
    assert len(found.rows) == 26 and dict(found.rows[1].cells)["Transaction Date"] == ""


def test_a_value_wrapped_across_a_page_break_joins_the_row_on_the_page_before():
    found = pdf.table(pdf.read(ledger_samples.TWO_PAGES), LEDGER, key="Transaction Date", wraps=WRAPS)
    assert [(row.page, row.line) for row in found.rows][6:8] == [(1, 18), (2, 4)]
    entry, _ = ledger_samples.printed()[6]
    assert dict(found.rows[6].cells)["Voucher No."].replace("\n", "") == entry.voucher
    flat = pdf.table(pdf.read(ledger_samples.LEDGER), LEDGER, key="Transaction Date", wraps=WRAPS)
    assert [row.cells for row in found.rows] == [row.cells for row in flat.rows]


def test_a_line_with_text_outside_the_wrapping_columns_stays_a_row_for_the_adapter_to_refuse():
    blob = _page(
        (700, ((50, "Date"), (150, "Reference"), (300, "Amount"))),
        (680, ((50, "01/04/2025"), (150, "ABC-"), (300, "10.00"))),
        (672, ((150, "DEF"),)),
        (660, ((300, "99.00"),)),
    )
    found = pdf.table(pdf.read(blob), ("Date", "Reference", "Amount"), key="Date", wraps=("Reference",))
    assert [dict(row.cells) for row in found.rows] == [
        {"Date": "01/04/2025", "Reference": "ABC-\nDEF", "Amount": "10.00"},
        {"Date": "", "Reference": "", "Amount": "99.00"},
    ]


def test_titles_match_without_their_spaces_and_a_lower_piece_with_nothing_above_is_a_title():
    blob = _page(
        (700, ((50, "Value"), (250, "Credit (Rs.)"))),
        (690, ((50, "date"), (150, "Code"), (250, "or debit"))),
        (670, ((50, "01/04/2025"), (150, "X1"), (250, "5"))),
    )
    found = pdf.table(pdf.read(blob), ("Value date", "Code", "Credit(Rs.)ordebit"))
    assert [dict(row.cells) for row in found.rows] == [{"Value date": "01/04/2025", "Code": "X1", "Credit(Rs.)ordebit": "5"}]


def test_the_key_column_must_be_one_of_the_titles():
    with pytest.raises(ValueError, match="key column"):
        pdf.table(pdf.read(ledger_samples.LEDGER), LEDGER, key="Date")


def test_the_sample_ledgers_are_the_same_on_every_write():
    assert ledger_samples.build(ledger_samples.printed()) == ledger_samples.LEDGER
    assert ledger_samples.BROKEN != ledger_samples.LEDGER and len(ledger_samples.BROKEN) == len(ledger_samples.LEDGER)
