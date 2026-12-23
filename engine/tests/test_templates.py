"""ArthTrace's templates (kernel/templates.py): the same header and rows from a CSV file or a workbook,
with each row's number as a person finds it in the file."""
from __future__ import annotations

import pytest

from arth_engine.errors import RowError
from arth_engine.kernel import templates, xlsx

import bank_samples  # testpack is on the path (conftest.py)
import xlsx_writer
from test_xlsx import parts, workbook, zipped


@pytest.fixture(autouse=True)
def fresh_reads():
    xlsx.forget()
    yield
    xlsx.forget()


def test_a_csv_and_a_workbook_of_the_same_statement_give_the_same_header_and_row_numbers():
    csv, book = templates.read(bank_samples.BANK), templates.read(bank_samples.WORKBOOK)
    assert (csv.form, book.form) == (templates.CSV, templates.XLSX)
    assert csv.header == book.header == tuple(bank_samples.HEADER.split(","))
    assert [number for number, _ in csv.records("bank.csv")] == [number for number, _ in book.records("bank.xlsx")]
    assert list(book.records("bank.xlsx"))[1] == (
        3, ("2025-04-03", "2025-04-03", "Card purchase, Sample Grocers (made up)", "", "INR", "2350.4", "", "202649.6"),
    )  # fmt: skip


def test_titles_match_in_any_case_with_spaces_and_the_header_must_be_row_1():
    book = templates.read(xlsx_writer.workbook([[" Date ", "NARRATION"], ["2025-04-01", "x"]]))
    assert book.header == ("date", "narration")
    late = xlsx_writer.workbook([[None], ["date", "narration"]])
    said = 'row 1 of sheet "Statement" is empty: the template\'s first row names its columns'
    with pytest.raises(templates.Unreadable, match=said):
        templates.read(late)


def test_differs_says_what_is_missing_and_what_is_not_the_templates():
    template = templates.read(b"date,amount,,narration\n")
    assert template.differs(("date", "narration", "debit")) == (
        "missing columns: debit; unexpected columns: (a column with no title), amount"
    )
    assert template.differs(("date", "amount", "narration"), optional=("",)) == ""
    assert templates.read(b"date,date\n").differs(("date",)) == "a column name appears twice"
    assert templates.read(b"").differs(("date",)) == "the file is empty"
    assert templates.read(workbook("")).differs(("date",)) == "the workbook is empty"


def test_a_row_that_does_not_fit_the_header_is_refused_at_its_row():
    with pytest.raises(RowError, match="bank.csv, row 3: has 3 cells but the header has 2"):
        list(templates.read(b"date,narration\n2025-04-01,x\n2025-04-02,y,z\n").records("bank.csv"))
    data = ('<row r="1"><c r="A1" t="inlineStr"><is><t>date</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>narration</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>2025-04-01</t></is></c></row>'
            '<row r="5"><c r="D5"><v>12</v></c></row>')  # fmt: skip
    rows = templates.read(workbook(data)).records("bank.xlsx")
    assert next(rows) == (2, ("2025-04-01", ""))  # a row's empty cells at the end are its own
    with pytest.raises(RowError, match="bank.xlsx, row 5: has a value in column D, past the header's 2 columns"):
        next(rows)


def test_rows_with_nothing_in_them_are_skipped_in_both_forms():
    csv = templates.read(b"date,narration\n\n , \n2025-04-01,x\n")
    assert csv.rows == ((4, ("2025-04-01", "x")),)
    book = templates.read(xlsx_writer.workbook([["date", "narration"], [" ", None], ["2025-04-01", "x"]]))
    assert book.rows == ((3, ("2025-04-01", "x")),)


def test_a_workbook_with_cells_on_two_sheets_is_refused_not_read_in_part():
    filled = '<row r="1"><c r="A1"><v>1</v></c></row>'
    said = r'2 sheets hold cells \("Sheet 1", "Sheet 3" \(hidden\)\); a template is one sheet'
    with pytest.raises(templates.Unreadable, match=said):
        templates.read(workbook(filled, "", filled, states=("visible", "visible", "hidden")))
    # A sheet with nothing on it, or a chart sheet, is fine.
    assert templates.read(workbook(filled, "", roots=("worksheet", "chartsheet"))).header == ("1",)


def test_a_template_on_a_hidden_sheet_is_refused():
    with pytest.raises(templates.Unreadable, match='"Sheet 2", is hidden in Excel: unhide it'):
        templates.read(workbook("", '<row r="1"><c r="A1"><v>1</v></c></row>', states=("visible", "hidden")))


def test_a_file_in_neither_form_says_why():
    with pytest.raises(templates.Unreadable, match=r"not a UTF-8 CSV file or an Excel workbook \(\.xlsx or \.xls\)"):
        templates.read(b"\xff\xfe\x00d")
    with pytest.raises(templates.Unreadable, match=r"the file is damaged, or is not an Excel 97-2003 workbook"):
        templates.read(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(512))
    with pytest.raises(templates.Unreadable, match=r"line 2 is not valid CSV \(field larger than field limit"):
        templates.read(b"date,narration\n2025-04-01," + b"x" * 200_000 + b"\n")
    with pytest.raises(templates.Unreadable, match="formula has no saved result"):
        templates.read(zipped(parts('<row r="1"><c r="A1"><f>1+1</f></c></row>')))
