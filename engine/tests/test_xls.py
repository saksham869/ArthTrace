"""Excel 97-2003 workbooks (.xls): xlrd takes the file apart, and every cell is read by the same rules as
an .xlsx workbook's (kernel/xls.py, kernel/xlsx.py). The workbooks are written by testpack/xls_writer.py,
or by LibreOffice where it is installed, and every value in them is made up."""
from __future__ import annotations

import re
import subprocess
from datetime import date, datetime, time

import pytest

from arth_engine.export import formula_check
from arth_engine.kernel import templates, xls, xlsx

import bank_samples  # testpack is on the path (conftest.py)
import fsi_samples
import xls_writer
import xlsx_writer


@pytest.fixture(autouse=True)
def fresh_reads():
    xls._KEPT.clear()  # each test reads its own bytes, not a workbook kept from another test
    yield
    xls._KEPT.clear()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (bank_samples.EXAMPLE_WORKBOOK, bank_samples.EXAMPLE_XLS),
        (fsi_samples.WORKBOOK, fsi_samples.WORKBOOK_XLS),
        (fsi_samples.BROKER_WORKBOOK, fsi_samples.BROKER_XLS),
    ],
)
def test_an_xls_workbook_reads_cell_for_cell_as_the_same_xlsx_one(old, new):
    (kept,), (sent,) = xlsx.read(old).sheets, xls.read(new).sheets
    assert (sent.name, sent.hidden, sent.rows) == (kept.name, kept.hidden, kept.rows)


def test_each_kind_of_cell_reads_as_excel_shows_it():
    rows = [
        ["Example Bank (made up)"],
        [],
        ["text", "number", "sum", "long", "date", "moment", "yes", None, "no"],
        ["A", 2350.4, 0.1 + 0.2, 1234567890123456, date(2025, 4, 1), datetime.combine(date(2025, 4, 3), time(10, 30)), True, None, False],
        ["", -12, 0.000125],
    ]
    (sheet,) = xls.read(xls_writer.workbook(rows, sheet="Statement")).sheets
    assert [row.number for row in sheet.rows] == [1, 3, 4, 5]  # a row with nothing in it is not listed
    assert sheet.rows[2].cells == ("A", "2350.4", "0.3", "1234567890123456", "2025-04-01", "2025-04-03T10:30:00", "TRUE", "", "FALSE")
    assert sheet.rows[3].cells == ("", "-12", "0.000125")
    builtin = xls.read(xls_writer.workbook(rows, builtin_dates=True, date1904=True)).sheets[0]
    assert builtin.rows[2].cells[4:6] == ("2025-04-01", "2025-04-03T10:30:00")  # Excel's format 14, and the 1904 system


def test_a_number_reads_through_the_same_rules_as_an_xlsx_cell():
    assert xlsx.number_cell(45748.0, xlsx.DATE, False) == "2025-04-01"
    assert xlsx.number_cell(0.5, xlsx.TIME, False) == "12:00:00"
    for value, kind, said in [
        (60.0, xlsx.DATE, "29 February 1900"),
        (1.0, xlsx.ELAPSED, "duration"),
        (float("nan"), "", "is not a number"),
        (1e-21, "", "too small"),
        (45748.5000001, xlsx.DATETIME, "fraction of a second"),
    ]:
        with pytest.raises(ValueError, match=said):
            xlsx.number_cell(value, kind, False)


def test_a_duration_is_refused_at_its_cell():
    with pytest.raises(xlsx.XlsxRefused, match=r'sheet "Sheet1", cell B2: the cell is a duration'):
        xls.read(xls_writer.workbook([["a", "b"], ["x", date(2025, 1, 1)]], date_format="[h]:mm"))


def test_a_workbook_locked_with_a_password_is_refused_with_what_to_do():
    with pytest.raises(xlsx.XlsxRefused, match="locked with a password: ArthTrace does not unlock workbooks"):
        xls.read(xls_writer.workbook([["a"]], password=True))


def test_an_office_file_that_holds_no_workbook_is_refused():
    other = xls_writer.workbook([["a"]]).replace("Workbook".encode("utf-16-le"), "Contents".encode("utf-16-le"))
    with pytest.raises(xlsx.XlsxRefused, match="holds no Excel 97-2003 workbook"):
        xls.read(other)


@pytest.mark.parametrize("cut", [lambda blob: blob[: len(blob) // 2], lambda blob: blob[:8] + bytes(512)])
def test_a_damaged_file_is_refused_and_never_read_in_part(cut):
    with pytest.raises(xlsx.XlsxRefused, match="the file is damaged, or is not an Excel 97-2003 workbook"):
        xls.read(cut(xls_writer.workbook([["a", 1]])))


def test_a_workbook_too_large_or_with_too_many_cells_is_refused(monkeypatch):
    blob = xls_writer.workbook([["a", "b", "c"], ["d", "e", "f"]])
    monkeypatch.setattr(xlsx, "MAX_CELLS", 5)
    with pytest.raises(xlsx.XlsxRefused, match="more than 5 cells"):
        xls.read(blob)
    monkeypatch.setattr(xlsx, "MAX_BYTES", 1024)
    with pytest.raises(xlsx.XlsxRefused, match="larger than 0 MB"):
        xls.read(blob)


def test_sheets_keep_their_names_their_order_and_whether_they_are_hidden():
    blob = xls_writer.workbook(sheets=[("Statement", [["a"]], False), ("Notes", [["b"]], True), ("Empty", [], False)])
    assert [(sheet.number, sheet.name, sheet.hidden, bool(sheet.rows)) for sheet in xls.read(blob).sheets] == [
        (1, "Statement", False, True), (2, "Notes", True, True), (3, "Empty", False, False),
    ]  # fmt: skip


def test_an_xls_template_is_one_visible_sheet_as_an_xlsx_one_is():
    filled = [["date", "narration"], [date(2025, 4, 1), "x"]]
    with pytest.raises(templates.Unreadable, match=r'2 sheets hold cells \("A", "B" \(hidden\)\)'):
        templates.read(xls_writer.workbook(sheets=[("A", filled, False), ("B", filled, True)]))
    with pytest.raises(templates.Unreadable, match='"A", is hidden in Excel: unhide it'):
        templates.read(xls_writer.workbook(sheets=[("A", filled, True), ("B", [], False)]))
    read = templates.read(xls_writer.workbook(filled))
    assert (read.form, read.header, read.rows) == ("xls", ("date", "narration"), ((2, ("2025-04-01", "x")),))


@pytest.mark.parametrize(
    ("blob", "kind"),
    [
        (b"<html><body><table><tr><td>Txn Date</td></tr></table></body></html>", "a web page (HTML)"),
        ("\ufeff<table border=1><tr><td>Txn Date</td></tr>".encode("utf-8"), "a web page (HTML)"),
        ("<html><table>".encode("utf-16"), "a web page (HTML)"),
        (b'<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"></Workbook>',
         "an Excel 2003 XML file"),
    ],
)
def test_a_web_page_or_xml_file_under_a_spreadsheets_name_is_refused_as_what_it_is(blob, kind):
    with pytest.raises(templates.Unreadable, match=re.escape(f"the file is {kind} saved under a spreadsheet's name")):
        templates.read(blob)


def test_a_csv_file_that_starts_with_a_bracket_is_still_a_csv_file():
    assert templates.read(b"<ref>,narration\nA1,x\n").header == ("<ref>", "narration")


def test_an_xls_workbook_libreoffice_saves_from_the_csv_reads_as_the_xlsx_one(tmp_path):
    """A second writer of real .xls files: LibreOffice opens the bank statement's CSV, types each cell as a
    person's spreadsheet would and saves it as Excel 97-2003, with shared strings and packed numbers that
    the test pack's own writer never uses."""
    soffice = formula_check.find_libreoffice()
    if soffice is None:
        pytest.skip("LibreOffice is not installed")
    source = tmp_path / "bank.csv"
    source.write_bytes(bank_samples.BANK)
    saved = {}
    for kind in ("xls", "xlsx"):
        command = [soffice, "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'profile').as_uri()}",
                   "--infilter=CSV:44,34,76,1", "--convert-to", kind, "--outdir", str(tmp_path / kind), str(source)]  # fmt: skip
        subprocess.run(command, capture_output=True, timeout=180, check=False)
        saved[kind] = (tmp_path / kind / f"bank.{kind}").read_bytes()
    assert xlsx.is_ole(saved["xls"]) and xls.read(saved["xls"]).sheets[0].rows[1].cells[0] == "2025-04-01"
    assert xls.read(saved["xls"]).sheets[0].rows == xlsx.read(saved["xlsx"]).sheets[0].rows
    assert xlsx_writer  # the .xlsx samples' writer, beside this one's
