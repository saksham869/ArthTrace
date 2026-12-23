"""The dividend workflow on a PDF statement: the same figures as the CSV schedule, every dividend tied
to its page and line, and statements that do not add up, or cannot be read, refused with the reason.

The statement is Example Global Brokerage's, a made-up layout written by testpack/pdf_samples.py with
the dividends of fsi_samples.py.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import RowError, UnknownLayout
from arth_engine.kernel import pdf
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS
from arth_engine.runner import run

import fsi_samples  # testpack is on the path (conftest.py)
import pdf_samples
import pdf_writer


def make_case(folder: Path, statement: bytes = pdf_samples.STATEMENT, name: str = "statement.pdf") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(statement)
    (folder / fsi_samples.RATES_FILE).write_bytes(fsi_samples.RATES)
    (folder / "case.json").write_text(json.dumps(dict(fsi_samples.CASE, documents=[name])), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))


def statement_with(*changes: tuple[int, int, str]) -> bytes:
    """The sample statement with cells changed: (row, column, text); its printed totals stay as they were."""
    rows = [list(row) for row in pdf_samples.ROWS]
    for row, column, text in changes:
        rows[row][column] = text
    pages = pdf_samples.statement_pages([tuple(row) for row in rows], pdf_samples.totals(pdf_samples.ROWS))
    return pdf_writer.build(pages)


def test_the_statement_gives_the_same_figures_as_the_schedule(tmp_path):
    from_pdf = run_case(make_case(tmp_path / "pdf"))
    schedule = tmp_path / "csv"
    schedule.mkdir()
    (schedule / fsi_samples.DIVIDENDS_FILE).write_bytes(fsi_samples.DIVIDENDS)
    (schedule / fsi_samples.RATES_FILE).write_bytes(fsi_samples.RATES)
    (schedule / "case.json").write_text(json.dumps(fsi_samples.CASE), encoding="utf-8")
    from_csv = run_case(schedule)
    assert from_pdf.manifest["computed"] == from_csv.manifest["computed"]
    assert str(from_pdf.manifest["computed"]["dividends"]["gross_inr"]) == "21681.18"
    assert [document.layout for document in from_pdf.documents] == ["example.dividend_statement_pdf/v1"]
    facts = lambda result: sorted((d.pay_date, d.payer, d.isin, d.country, d.gross, d.tax_withheld) for d in result.records)
    assert facts(from_pdf) == facts(from_csv)


def test_each_dividend_keeps_its_page_and_line_and_the_text_as_printed(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    places = sorted((dividend.source.page, dividend.source.row, dividend.pay_date) for dividend in result.records)
    assert places == [(1, 7, "2025-09-15"), (1, 8, "2025-11-20"), (2, 4, "2026-03-10")]
    raw = {row.id: row for row in result.raw_rows}
    november = next(dividend for dividend in result.records if dividend.pay_date == "2025-11-20")
    assert dict(raw[november.raw_row_id].cells)["Pay date"] == "20 Nov 2025"
    assert dict(raw[november.raw_row_id].cells)["Gross"] == "123.45"


def test_a_statement_that_does_not_add_up_is_refused(tmp_path):
    with pytest.raises(RowError) as refused:
        run_case(make_case(tmp_path / "case", pdf_samples.TAMPERED))
    assert (refused.value.page, refused.value.row, refused.value.column) == (2, 5, "Gross")
    assert "USD total is 163.45, but its dividends add up to 163.54" in str(refused.value)


@pytest.mark.parametrize(
    ("change", "column", "message"),
    [
        ((0, 0, "15 Sept 2025"), "Pay date", "is not a date like 15 Sep 2025"),
        ((0, 0, "31 Sep 2025"), "Pay date", "is not a real date"),
        ((1, 2, "NOT-AN-ISIN"), "ISIN", "is not an ISIN"),
        ((0, 5, "40"), "Gross", "is not an amount like 1,234.56"),
    ],
)
def test_a_bad_value_is_refused_at_its_page_line_and_column(tmp_path, change, column, message):
    with pytest.raises(RowError) as refused:
        run_case(make_case(tmp_path / "case", statement_with(change)))
    line = 7 + change[0]
    assert (refused.value.page, refused.value.row, refused.value.column) == (1, line, column)
    assert f"statement.pdf, page 1, line {line}, column {column}: " in str(refused.value) and message in str(refused.value)


@pytest.mark.parametrize(
    ("statement", "reason"),
    [
        (pdf_samples.LOCKED, "the PDF is password-protected"),
        (pdf_samples.SCANNED, "has no text, only pictures"),
        (pdf_samples.OTHER, "does not say 'Dividend and withholding statement'"),
    ],
)
def test_pdfs_it_cannot_use_are_refused_with_the_reason(tmp_path, statement, reason):
    pdf.forget()
    with pytest.raises(UnknownLayout) as refused:
        run_case(make_case(tmp_path / "case", statement))
    assert reason in str(refused.value)


def test_the_working_paper_and_the_command_line_point_at_page_and_line(tmp_path, capsys):
    folder = make_case(tmp_path / "case")
    result = run_case(folder)
    write_all(result, load_case(folder), tmp_path / "out")
    sheet = load_workbook(tmp_path / "out" / "working_paper.xlsx")["Dividends"]
    titles = [cell.value for cell in sheet[1]]
    page, row = titles.index("Source page"), titles.index("Source row")
    places = sorted((line[page].value, line[row].value) for line in sheet.iter_rows(min_row=2))
    assert places == [(1, 7), (1, 8), (2, 4)]
    gb = next(dividend for dividend in result.records if dividend.country == "GB")
    assert cli.main(["show", str(tmp_path / "out"), gb.id[:12]]) == 0
    assert "Source: statement.pdf, page 2, line 4" in capsys.readouterr().out
