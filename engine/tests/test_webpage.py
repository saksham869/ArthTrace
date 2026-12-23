"""A web page saved under a spreadsheet's name, as some banks send their "Excel" download
(kernel/webpage.py): its tables read into rows numbered down the page, for a statement map to read."""
from __future__ import annotations

import pytest

from arth_engine.kernel import templates, webpage, xlsx
from arth_engine.kernel.xlsx import XlsxRefused

import bank_samples  # testpack is on the path (conftest.py)

PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Not a row</title>
<style>td { color: red; }</style><script>document.write("<td>not a cell</td>");</script></head>
<body><h3>Example Bank (made up)</h3>Account&nbsp;holder:   Asha &amp; Ravi<br>Period: 2025-26
<!-- a comment, not a row -->
<table border=1><caption>Statement</caption>
<tr><td colspan=3>Wide</td><td>x</td></tr>
<tr><th>Date</th><th rowspan=2>Details</th><th>Amount</th>
<tr><td>01/04/2025<td>1,23,456.78
<tr><td>02/04/2025</td><td>Next<br>line</td><td>&nbsp;</td></tr>
<tr></tr>
<tr><td><table><tr><td>inner 1</td></tr><tr><td>inner 2</td></tr></table>after the inner table</td><td>z</td></tr>
</table><p>Footer &#8377; text</p></body></html>"""


def rows(blob: bytes) -> list[tuple[int, tuple[str, ...]]]:
    found = templates.grid(blob)
    assert (found.form, found.sheet) == ("html", "")
    return list(found.rows)


def test_a_pages_tables_and_text_read_as_rows_numbered_down_the_page():
    assert rows(PAGE.encode()) == [
        (1, ("Example Bank (made up)",)),
        (2, ("Account holder: Asha & Ravi",)),
        (3, ("Period: 2025-26",)),
        (4, ("Statement",)),
        (5, ("Wide", "", "", "x")),  # a cell over three columns keeps its text in the first
        (6, ("Date", "Details", "Amount")),
        (7, ("01/04/2025", "", "1,23,456.78")),  # Details covers this row's column B; the cells close themselves
        (8, ("02/04/2025", "Next line")),  # &nbsp; alone is an empty cell
        (10, ("after the inner table", "z")),  # row 9 is empty: counted, not listed
        (11, ("inner 1",)),
        (12, ("inner 2",)),
        (13, ("Footer \u20b9 text",)),
    ]


def test_cells_spanning_rows_and_columns_leave_the_places_they_cover_empty():
    page = (b"<table><tr><td rowspan=3>A</td><td colspan=2 rowspan=2>B</td><td>C</td></tr><tr><td>D</td></tr>"
            b"<tr><td>E</td><td>F</td><td>G</td></tr><tr><td>H</td><td rowspan=0>I</td></tr></table>")
    assert rows(page) == [(1, ("A", "B", "", "C")), (2, ("", "", "", "D")), (3, ("", "E", "F", "G")), (4, ("H", "I"))]


def test_a_cell_or_row_left_open_closes_as_a_browser_closes_it():
    page = b"<table><td>no row tag<td>second<tr><td>third</table>after<table><tr><td>last"
    assert rows(page) == [(1, ("no row tag", "second")), (2, ("third",)), (3, ("after",)), (4, ("last",))]


@pytest.mark.parametrize(
    ("blob", "text"),
    [
        ("\ufeff<table><tr><td>\u20b9 5</td></tr></table>".encode(), "\u20b9 5"),  # a UTF-8 byte order mark
        ("<html><table><tr><td>\u20b9 5</td></tr></table>".encode("utf-16"), "\u20b9 5"),  # UTF-16, marked
        (b'<html><meta charset="windows-1252"><table><tr><td>Asha\x92s</td></tr></table>', "Asha\u2019s"),
        (b'<html><meta http-equiv="Content-Type" content="text/html; charset=ISO-8859-1"><table><tr><td>\x80 5',
         "\u20ac 5"),  # ISO-8859-1 reads as Windows-1252, as browsers read it
        (b'<?xml version="1.0" encoding="windows-1252"?><html><table><tr><td>caf\xe9', "caf\u00e9"),
        (b"<html><table><tr><td>caf\xe9</td></tr></table>", "caf\u00e9"),  # named nowhere, not UTF-8: Windows-1252
        (b'<html><meta charset="utf-16"><table><tr><td>plain', "plain"),  # a declaration read as ASCII is not UTF-16
    ],
)
def test_the_text_is_read_in_the_encoding_the_page_gives(blob, text):
    assert rows(blob) == [(1, (text,))]


@pytest.mark.parametrize(
    ("blob", "said"),
    [
        (b'<html><meta charset="utf-8"><table><tr><td>caf\xe9', "the page says its text is UTF-8, but byte 47 is not"),
        (b'<html><meta charset="shift_jis"><table>', 'the page says its text is written in "shift_jis", which'),
        (b"<html><table><tr><td>\x81\xff", "the page does not say how its text is written, and it is neither UTF-8"),
        (b"\xff\xfe<\x00h\x00t\x00m\x00l\x00>", "its byte order mark says its text is UTF-16, but byte 11 is not"),
    ],
)
def test_a_page_whose_text_cannot_be_read_as_it_says_is_refused(blob, said):
    with pytest.raises(templates.Unreadable, match=said.replace("(", r"\(")):
        templates.grid(blob)


def test_a_page_past_excels_limits_is_refused_with_the_reason(monkeypatch):
    wide = b"<table><tr>" + b"<td colspan=1000>x</td>" * 17
    with pytest.raises(XlsxRefused, match="row 1 reaches past column XFD, Excel's last"):
        webpage.read(wide)
    with pytest.raises(XlsxRefused, match="nests tables more than 32 deep"):
        webpage.read(b"<table><tr><td>" * 33)
    with pytest.raises(XlsxRefused, match="a cell in row 1 holds more than 32,767 characters"):
        webpage.read(b"<table><tr><td>" + b"x" * 32_768)
    monkeypatch.setattr(xlsx, "MAX_CELLS", 3)
    with pytest.raises(XlsxRefused, match="more than 3 cells"):
        webpage.read(b"<table><tr><td>1<td>2<tr><td>3<td>4")
    monkeypatch.setattr(xlsx, "MAX_BYTES", 1024 * 1024)
    with pytest.raises(XlsxRefused, match="the page is larger than 1 MB"):
        webpage.read(b"<html>" + b" " * (1024 * 1024))


def test_what_a_file_under_a_spreadsheets_name_is_is_told_from_its_first_bytes():
    assert webpage.sniff(b"  <!DOCTYPE html><p>x") == webpage.PAGE
    assert webpage.sniff("\ufeff<TABLE border=1>".encode()) == webpage.PAGE
    assert webpage.sniff("<html>".encode("utf-16")) == webpage.PAGE
    xml = b'<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"></Workbook>'
    assert webpage.sniff(xml) == webpage.SPREADSHEET_XML
    assert webpage.sniff(b"<ref>,narration\nA1,x\n") == ""  # a CSV file that starts with a bracket
    assert templates.grid(b"<ref>,narration\nA1,x\n").form == "csv"
    with pytest.raises(templates.Unreadable, match="is an Excel 2003 XML file saved under a spreadsheet's name"):
        templates.grid(xml)


def test_a_template_is_never_a_web_page():
    with pytest.raises(templates.Unreadable, match="a map of its layout reads it, and ArthTrace's own templates"):
        templates.read(b"<table><tr><td>date</td><td>narration</td></tr></table>")


def test_the_same_bytes_give_the_same_rows():
    blob = bank_samples.EXAMPLE_WEB
    assert webpage.read(blob) is webpage.read(blob)  # kept by its SHA-256
    assert templates.grid(blob) == templates.grid(bytes(blob))
