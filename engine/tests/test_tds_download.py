"""Form 26AS as TRACES gives it: the Text download, or the HTML view saved from the browser, Part I read as downloaded.

The statements are testpack/tds_samples.py's, made up and laid out from public descriptions of the statement: no real
file was seen to make them. Each must read into exactly the lines the template gives, and run into the same figures.
"""
from __future__ import annotations

import pytest

from arth_engine.errors import RowError
from arth_engine.kernel.ids import document_id
from arth_engine.packs import TDS_BANK
from arth_engine.packs.tds.adapters import download
from arth_engine.packs.tds.adapters.download import PAGE_LAYOUT, TEXT_LAYOUT, Form26asDownload
from arth_engine.packs.tds.adapters.lines import TdsLinesTemplate

import tds_samples as samples  # testpack is on the path (conftest.py)
from test_tds_bank import codes, make_case, run_case, statuses

READER = Form26asDownload()


def read(blob: bytes, name: str = samples.TEXT_FILE):
    layout = READER.detect(blob)
    assert layout is not None, READER.explain(blob)
    return READER.map(READER.parse(blob, layout, document_id(blob), name), layout, name)


def text(rows: list[list[str]]) -> bytes:
    return "".join("^".join(cells) + "\n" for cells in rows).encode("utf-8")


def fields(lines) -> list[tuple]:
    return [(line.deductor, line.tan, line.section, line.paid_on, line.status, line.booked_on, line.amount_paid.amount,
             line.tax_deducted.amount, line.tds_deposited.amount if line.tds_deposited else None, line.remarks)
            for line in lines]  # fmt: skip


def template_fields() -> list[tuple]:
    blob = samples.lines_file()
    reader = TdsLinesTemplate()
    layout = reader.detect(blob)
    return fields(reader.map(reader.parse(blob, layout, document_id(blob), samples.LINES_FILE), layout, "t"))


def test_the_text_download_and_the_saved_page_are_each_their_own_layout():
    assert READER.detect(samples.text_download()) == TEXT_LAYOUT
    assert READER.detect(samples.page()) == PAGE_LAYOUT
    for other in (samples.lines_file(), samples.download(), samples.bank_file(), samples.WORKBOOK):
        assert READER.detect(other) is None
    assert READER.explain(samples.bank_file()).endswith("not a text file with ^ between its columns, or a saved web page")


def test_part_i_reads_into_exactly_the_lines_the_template_gives():
    assert fields(read(samples.text_download())) == template_fields()
    assert fields(read(samples.page(), samples.PAGE_FILE)) == template_fields()


def test_each_line_cites_its_own_row_and_keeps_it_under_its_headers_titles():
    blob = samples.text_download()
    rows = READER.parse(blob, TEXT_LAYOUT, document_id(blob), samples.TEXT_FILE)
    deductor, first = rows[0], rows[1]
    assert deductor.source.row == 8 and first.source.row == 10
    assert dict(deductor.cells)["TAN of Deductor"] == "ZZZE00001A"
    assert dict(deductor.cells)["Total Tax Deducted #"] == "36000.00"
    assert dict(deductor.cells)["column 4"] == ""  # a column with no title, named by its place
    assert dict(first.cells) == {"column 1": "", "Sr. No.": "1", "Section": "192", "Transaction Date": "30-Jun-2025",
                                 "Status of Booking*": "F", "Date of Booking": "31-Jul-2025", "Remarks**": "-",
                                 "Amount Paid / Credited": "240000.00", "Tax Deducted ##": "9000.00",
                                 "TDS Deposited": "9000.00"}  # fmt: skip
    lines = READER.map(rows, TEXT_LAYOUT, samples.TEXT_FILE)
    assert [line.source.row for line in lines[:5]] == [10, 11, 12, 13, 16]
    assert [line.sequence for line in lines] == list(range(1, 16))


def test_a_run_on_the_text_download_finds_what_the_template_run_finds(tmp_path):
    result = run_case(make_case(tmp_path / "case", samples.text_download(), name=samples.TEXT_FILE))
    assert statuses(result) == {state: sorted(samples.EXPECTED[state])
                                for state in ("found", "no bank credit", "ambiguous", "not compared")}  # fmt: skip
    assert codes(result) == sorted(samples.EXPECTED["findings"])
    tds = result.computed.totals["tds"]
    assert tds["lines"]["amount_paid"] == samples.EXPECTED["amount_paid"]
    assert tds["lines"]["tax_deducted"] == samples.EXPECTED["tax_deducted"]
    assert {document.name: document.layout for document in result.documents}[samples.TEXT_FILE] == TEXT_LAYOUT


def test_the_case_the_test_pack_writes_runs(tmp_path):
    folder = samples.write_download(tmp_path / "tds-download")
    result = run_case(folder)
    assert codes(result) == sorted(samples.EXPECTED["findings"])


def test_titles_are_matched_by_their_letters_and_tables_may_sit_in_any_columns():
    rows = [["PART I - Details of Tax Deducted at Source"],
            ["SR NO", "NAME OF DEDUCTOR", "TAN OF DEDUCTOR", "TOTAL AMOUNT PAID/CREDITED", "TOTAL TAX DEDUCTED",
             "TOTAL TDS DEPOSITED"],
            ["1", "Example Bank Ltd (made up)", "ZZZE00002B", "1,12,500.00", "11,250.00", "11,250.00"],
            ["SR NO", "SECTION", "TRANSACTION DATE", "STATUS OF BOOKING", "DATE OF BOOKING", "REMARKS",
             "AMOUNT PAID/CREDITED", "TAX DEDUCTED", "TDS DEPOSITED"],
            ["1", "194A", "30-06-2025", "F", "25/07/2025", "", "1,00,000.00", "10000.00", "10000.00"],
            ["2", "194A", "30-Sep-2025", "F", "-", "-", "12500.00", "1250.00", "1250.00"]]  # fmt: skip
    lines = read(text(rows))
    assert fields(lines) == [
        ("Example Bank Ltd (made up)", "ZZZE00002B", "194A", "2025-06-30", "F", "2025-07-25", 100000, 10000, 10000, ""),
        ("Example Bank Ltd (made up)", "ZZZE00002B", "194A", "2025-09-30", "F", "", 12500, 1250, 1250, ""),
    ]


def test_only_part_i_or_its_older_name_part_a_is_read():
    statement = samples.statement()
    older = [["PART A - Details of Tax Deducted at Source"] if row == ["PART-I - Details of Tax Deducted at Source"]
             else ["PART A1 - Details of Tax Deducted at Source for 15G / 15H"] if row[0].startswith("PART-II")
             else row for row in statement]  # fmt: skip
    assert fields(read(text(older))) == template_fields()
    # a deductor and its line under PART-II are passed over, so the lines are Part I's alone
    cut = next(index for index, row in enumerate(statement) if row[0].startswith("PART-II"))
    extra = statement[:cut] + [["PART-II - Details of Tax Deducted at Source for 15G / 15H"],
                               samples.DEDUCTOR_TITLES, ["1", "Example Other Bank (made up)", "ZZZE00009J", "", "",
                               "", "", "5000.00", "0.00", "0.00"], samples.LINE_TITLES,
                               ["", "1", "194A", "31-Mar-2026", "F", "25-Apr-2026", "-", "5000.00", "0.00", "0.00"]]  # fmt: skip
    assert len(read(text(extra))) == 15


def test_a_deductor_whose_lines_do_not_add_up_to_its_totals_is_refused_at_its_row():
    rows = samples.statement()
    rows[12][7] = "250000.00"  # the employer's last salary line, so its lines no longer add up to 960000.00
    with pytest.raises(RowError) as refused:
        read(text(rows))
    assert refused.value.row == 8
    assert "its 4 lines add up to 970000.00 of amount paid or credited, and Form 26AS prints a total of 960000.00" in str(
        refused.value)
    assert "refused rather than read in part" in str(refused.value)


def test_a_deductor_with_no_lines_and_a_line_above_any_deductor_are_refused():
    rows = samples.statement()
    del rows[8:13]  # the employer's line header and its four lines
    with pytest.raises(RowError, match=r"Example Employer Pvt Ltd \(made up\) \(ZZZE00001A\) has no lines under it"):
        read(text(rows))
    lone = [["PART-I - Details of Tax Deducted at Source"], samples.DEDUCTOR_TITLES, samples.LINE_TITLES,
            ["", "1", "194A", "30-Jun-2025", "F", "25-Jul-2025", "-", "12500.00", "1250.00", "1250.00"]]  # fmt: skip
    with pytest.raises(RowError, match="above any deductor's row"):
        read(text(lone))


def test_a_dated_row_of_part_i_that_is_neither_a_deductor_nor_a_line_is_refused_not_passed_over():
    rows = samples.statement()
    rows.insert(14, ["", "Total for the deductor", "", "", "", "", "", "960000.00", "36000.00", "36000.00"])
    blob = text(rows)
    assert READER.detect(blob) == TEXT_LAYOUT  # claimed, so the run refuses it at its row
    with pytest.raises(RowError, match="neither a deductor's") as refused:
        read(blob)
    assert refused.value.row == 15


def test_a_line_that_fails_the_templates_checks_is_refused_at_its_cell():
    rows = samples.statement()
    rows[10][4] = "X"
    with pytest.raises(RowError) as refused:
        read(text(rows))
    assert refused.value.row == 11 and refused.value.column == "Status of Booking*"
    rows = samples.statement()
    rows[7][2] = "ZZZE0000"  # no TAN, so the row is no deductor's, and it is no line's either
    with pytest.raises(RowError, match="neither a deductor's") as refused:
        read(text(rows))
    assert refused.value.row == 8


def test_a_statement_with_no_transactions_in_part_i_is_refused_with_why():
    rows = [["PART-I - Details of Tax Deducted at Source"], samples.DEDUCTOR_TITLES, ["No Transactions Present"]]
    blob = text(rows)
    assert READER.detect(blob) is None
    assert "no Part I table" in READER.explain(blob)
    with pytest.raises(RowError, match="lists no lines of tax deducted"):
        READER.parse(text(samples.statement()[:7]), TEXT_LAYOUT, "0" * 64, samples.TEXT_FILE)


def test_the_workflow_lists_the_download_among_what_it_reads():
    assert any(isinstance(adapter, Form26asDownload) for adapter in TDS_BANK.adapters)
    assert "Text download" in TDS_BANK.reads
    assert download.key("Total Tax Deducted #") == download.key("TOTAL TAX DEDUCTED") == "totaltaxdeducted"
