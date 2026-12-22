"""The workbook reader (kernel/xlsx.py): cells as Excel shows them, refused rather than guessed.

Most workbooks here are built from raw XML, so each case is exactly what a writer could put in a
file: Excel, LibreOffice, openpyxl, a bank's export, or someone trying to break the reader. The test
pack's sample workbook is written the way Excel saves one (testpack/xlsx_writer.py).
"""
from __future__ import annotations

import io
import random
import zipfile
from datetime import date, datetime, time
from decimal import Decimal

import pytest
from openpyxl import Workbook

from arth_engine.kernel import xlsx
from arth_engine.kernel.xlsx import XlsxRefused

import bank_samples  # testpack is on the path (conftest.py)

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STRICT = "http://purl.oclc.org/ooxml/spreadsheetml/main"
STRICT_RELS = "http://purl.oclc.org/ooxml/officeDocument/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
DATE, DATETIME, TIME, DURATION, AMOUNT = 1, 2, 3, 4, 5  # the cell styles workbook() defines


@pytest.fixture(autouse=True)
def fresh_reads():
    xlsx.forget()
    yield
    xlsx.forget()


def zipped(parts: dict[str, str | bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            archive.writestr(name, text.encode() if isinstance(text, str) else text)
    return out.getvalue()


def parts(
    *sheets: str,
    strings: tuple[str, ...] = (),
    date1904: bool = False,
    namespace: str = MAIN,
    rels: str = RELS,
    states: tuple[str, ...] = (),
    roots: tuple[str, ...] = (),
) -> dict[str, str]:
    """A workbook's parts: one sheet per sheetData given (raw XML), shared strings, and six cell styles:
    General, a date, a date and time, a time, a duration and an amount."""
    listed = "".join(
        f'<sheet name="Sheet {index}" sheetId="{index}" r:id="rId{index}"'
        + (f' state="{states[index - 1]}"' if index <= len(states) else "")
        + "/>"
        for index in range(1, len(sheets) + 1)
    )
    found = {
        "_rels/.rels": (
            f'<Relationships xmlns="{PACKAGE}">'
            f'<Relationship Id="rId1" Type="{rels}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{namespace}" xmlns:r="{rels}">'
            + ('<workbookPr date1904="1"/>' if date1904 else "")
            + f"<sheets>{listed}</sheets></workbook>"
        ),
        "xl/_rels/workbook.xml.rels": (
            f'<Relationships xmlns="{PACKAGE}">'
            + "".join(f'<Relationship Id="rId{index}" Type="{rels}/worksheet" Target="worksheets/sheet{index}.xml"/>'
                      for index in range(1, len(sheets) + 1))  # fmt: skip
            + f'<Relationship Id="rS" Type="{rels}/sharedStrings" Target="sharedStrings.xml"/>'
            + f'<Relationship Id="rT" Type="{rels}/styles" Target="/xl/styles.xml"/></Relationships>'
        ),
        "xl/sharedStrings.xml": f'<sst xmlns="{namespace}">' + "".join(strings) + "</sst>",
        "xl/styles.xml": (
            f'<styleSheet xmlns="{namespace}"><numFmts>'
            '<numFmt numFmtId="164" formatCode="dd\\-mm\\-yyyy"/><numFmt numFmtId="165" formatCode="[h]:mm"/>'
            '</numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="22"/><xf numFmtId="21"/>'
            '<xf numFmtId="165"/><xf numFmtId="4"/></cellXfs></styleSheet>'
        ),
    }
    for index, data in enumerate(sheets, start=1):
        root = roots[index - 1] if index <= len(roots) else "worksheet"
        found[f"xl/worksheets/sheet{index}.xml"] = f'<{root} xmlns="{namespace}"><sheetData>{data}</sheetData></{root}>'
    return found


def workbook(*sheets: str, **kwargs) -> bytes:
    return zipped(parts(*sheets, **kwargs))


def one(cell: str, **kwargs) -> str:
    """The text the reader gives one cell, on row 1."""
    (sheet,) = xlsx.read(workbook(f'<row r="1">{cell}</row>', **kwargs)).sheets
    return sheet.rows[0].cells[-1] if sheet.rows else ""


def test_the_sample_workbook_reads_as_excel_shows_it():
    (sheet,) = xlsx.read(bank_samples.WORKBOOK).sheets
    assert (sheet.number, sheet.name, sheet.hidden) == (1, "Statement", False)
    assert sheet.rows[0].cells == tuple(bank_samples.HEADER.split(","))
    assert sheet.rows[1].cells == ("2025-04-01", "2025-04-01", bank_samples.SALARY, "", "INR", "", "85000", "205000")
    assert sheet.rows[2].cells[5] == "2350.4"  # shown as 2,350.40: a number format is not applied
    assert sheet.rows[-1].number == len(bank_samples.LINES) + 1
    stored = zipfile.ZipFile(io.BytesIO(bank_samples.WORKBOOK)).read("xl/worksheets/sheet1.xml")
    assert b"<v>1036308.8500000001</v>" in stored  # the balance formula's result, as binary left it
    assert sheet.rows[-1].cells[7] == "1036308.85"  # as Excel shows it


@pytest.mark.parametrize(
    ("stored", "read"),
    [
        ("2350.4", "2350.4"),
        ("2350.40", "2350.4"),
        ("85000", "85000"),
        ("-12", "-12"),
        ("+7", "7"),
        (".5", "0.5"),
        ("1E3", "1000"),
        ("1.25E-4", "0.000125"),
        ("0", "0"),
        ("-0.0", "0"),
        ("0.30000000000000004", "0.3"),  # 0.1 + 0.2 in binary
        ("100.00000000000001", "100"),
        ("-1036308.8500000001", "-1036308.85"),
        ("4.4408920985006262E-16", "0.000000000000000444089209850063"),  # a difference that should be 0, as Excel shows it
        ("123456789012345", "123456789012345"),
        ("1234567890123456", "1234567890123456"),  # exact in binary, though Excel shows 1234567890123450
        ("9007199254740991", "9007199254740991"),
    ],
)
def test_a_number_is_read_as_written_or_to_excels_15_digits(stored, read):
    assert one(f'<c r="A1"><v>{stored}</v></c>') == read


@pytest.mark.parametrize(
    ("stored", "said"),
    [
        ("1234567890123.125", "halfway at Excel's 15th digit"),  # 1234567890123.12 or .13: no way to know
        ("12345678901234567", "more digits than Excel keeps"),  # past 2**53, not exact in binary
        ("1234567890123456.5", "more digits than Excel keeps"),
        ("1e400", "more digits than Excel keeps"),
        ("1e-25", "too small to write out in full"),
        ("NaN", "is not a number"),
        ("1_000", "is not a number"),
        ("12,5", "is not a number"),
    ],
)
def test_a_number_that_cannot_be_read_exactly_is_refused_at_its_cell(stored, said):
    with pytest.raises(XlsxRefused, match=said) as refused:
        one(f'<c r="C1"><v>{stored}</v></c>')
    assert str(refused.value).startswith('sheet "Sheet 1", cell C1: ')


def test_a_number_typed_with_up_to_15_digits_reads_back_as_typed_from_excels_17_digit_form():
    """Excel writes the binary number with every digit binary needs (up to 17). Whatever was typed with
    15 significant digits or fewer, such as any amount in paise below a lakh crore, reads back as typed."""
    picker = random.Random(28)
    for _ in range(2_000):
        digits = picker.randint(1, 15)
        places = picker.randint(0, min(digits, 6))
        typed = Decimal(picker.randrange(10 ** (digits - 1), 10**digits)).scaleb(-places) * picker.choice((1, -1))
        assert one(f'<c r="A1"><v>{float(typed):.17g}</v></c>') == format(typed.normalize(), "f"), typed


@pytest.mark.parametrize(
    ("stored", "style", "read"),
    [
        ("45748", DATE, "2025-04-01"),
        ("45748.5", DATE, "2025-04-01T12:00:00"),  # a date format can hide a time; the time is still read
        ("45748", DATETIME, "2025-04-01T00:00:00"),
        ("45748.437673611109", DATETIME, "2025-04-01T10:30:15"),
        ("0.4375", TIME, "10:30:00"),
        ("1.5", TIME, "1900-01-01T12:00:00"),  # a time format can hide a date; the date is still read
        ("0.99999999999", TIME, "00:00:00"),  # a hair before midnight, stored in binary
        ("1", DATE, "1900-01-01"),
        ("59", DATE, "1900-02-28"),
        ("61", DATE, "1900-03-01"),
        ("2958465", DATE, "9999-12-31"),
        ("45748", AMOUNT, "45748"),  # the same number under an amount format
    ],
)
def test_a_number_under_a_date_or_time_format_reads_as_iso_8601(stored, style, read):
    assert one(f'<c r="A1" s="{style}"><v>{stored}</v></c>') == read


def test_the_1904_date_system_counts_from_1_january_1904():
    assert one(f'<c r="A1" s="{DATE}"><v>0</v></c>', date1904=True) == "1904-01-01"
    assert one(f'<c r="A1" s="{DATE}"><v>44286</v></c>', date1904=True) == "2025-04-01"


@pytest.mark.parametrize(
    ("stored", "style", "said"),
    [
        ("60", DATE, "29 February 1900, a day Excel counts but the calendar never had"),
        ("0", DATE, "the day before Excel's calendar starts"),
        ("-1", DATE, "before the first day of Excel's calendar"),
        ("2958466", DATE, "after 31 December 9999"),
        ("45748.000005", DATE, "a fraction of a second"),
        ("1.5", DURATION, "a duration"),
    ],
)
def test_a_date_excels_calendar_does_not_have_is_refused(stored, style, said):
    with pytest.raises(XlsxRefused, match=said):
        one(f'<c r="A1" s="{style}"><v>{stored}</v></c>')


@pytest.mark.parametrize(
    ("code", "shape"),
    [
        ("dd/mm/yyyy", xlsx.DATE),
        ("yyyy\\-mm\\-dd", xlsx.DATE),  # as LibreOffice writes an ISO date
        ("[$-409]mmmm d, yyyy;@", xlsx.DATE),
        ("mmm", xlsx.DATE),
        ('"Day "d', xlsx.DATE),
        ("dd/mm/yyyy hh:mm", xlsx.DATETIME),
        ("h:mm", xlsx.TIME),  # m after h is minutes
        ("mm:ss", xlsx.TIME),
        ("h:mm AM/PM", xlsx.TIME),
        ("[h]:mm:ss", xlsx.ELAPSED),
        ("General", ""),
        ("0.00E+00", ""),
        ("0%", ""),
        ("@", ""),
        ("[Red]#,##0", ""),
        ('#,##0.00 "Dr"', ""),  # quoted letters are text, not a day
        ("[$₹-4009]#,##0.00", ""),
        ('_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)', ""),
    ],
)
def test_a_number_format_says_whether_a_number_is_a_date(code, shape):
    assert xlsx.form(code) == shape


def test_text_reads_as_stored_with_excels_escapes_and_without_a_phonetic_guide():
    strings = (
        "<si><t>Salary</t></si>",
        '<si><r><t>UPI to </t></r><r><rPr><b/></rPr><t xml:space="preserve">Sample Broker</t></r>'
        '<rPh sb="0" eb="1"><t>X</t></rPh></si>',
        "<si><t>line one_x000D_\nline two</t></si>",
        "<si><t>_x005F_x000D_ stays as typed</t></si>",
    )
    row = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c>'
           '<c r="D1" t="s"><v>3</v></c><c r="E1" t="inlineStr"><is><t>inline</t></is></c>'
           '<c r="F1" t="str"><f>"x"&amp;"y"</f><v>xy</v></c><c r="G1" t="b"><v>1</v></c><c r="H1" t="b"><v>0</v></c>'
           '<c r="I1" t="e"><v>#N/A</v></c><c r="J1" t="d"><v>2025-04-01T00:00:00</v></c></row>')  # fmt: skip
    (sheet,) = xlsx.read(workbook(row, strings=strings)).sheets
    assert sheet.rows[0].cells == (
        "Salary", "UPI to Sample Broker", "line one\r\nline two", "_x000D_ stays as typed", "inline", "xy",
        "TRUE", "FALSE", "#N/A", "2025-04-01",
    )  # fmt: skip


def test_a_formula_reads_as_its_saved_result_and_one_without_a_result_is_refused():
    assert one('<c r="A1" s="5"><f>B1+C1</f><v>202649.59999999998</v></c>') == "202649.6"
    assert one('<c r="A1" t="str"><f>IF(1&gt;2,"x","")</f><v></v></c>') == ""  # an empty text result is a result
    for unsaved in ('<c r="B1"><f>1+1</f></c>', '<c r="B1"><f>1+1</f><v/></c>', '<c r="B1"><f t="shared" si="0"/></c>'):
        with pytest.raises(XlsxRefused, match=r'sheet "Sheet 1", cell B1: the formula has no saved result: open'):
            one(unsaved)


def test_rows_keep_excels_numbers_and_cells_their_columns():
    data = (
        '<row r="2"><c r="B2" t="inlineStr"><is><t>b</t></is></c><c r="D2"><v>4</v></c></row>'
        '<row r="3" hidden="1"><c r="A3" s="1"/></row>'  # styled but empty: it holds nothing
        '<row><c><v>1</v></c><c><v>2</v></c></row>'  # no r attributes: row 4, columns A and B
        '<row r="9"><c r="A9" t="inlineStr"><is><t>  </t></is></c></row>'
    )
    (sheet,) = xlsx.read(workbook(data)).sheets
    assert [(row.number, row.cells) for row in sheet.rows] == [(2, ("", "b", "", "4")), (4, ("1", "2")), (9, ("  ",))]
    assert sheet.rows[0].cell(1) == "b" and sheet.rows[0].cell(20) == ""


@pytest.mark.parametrize(
    ("data", "said"),
    [
        ('<row r="3"><c r="A3"><v>1</v></c></row><row r="2"><c r="A2"><v>1</v></c></row>', "rows are out of order"),
        ('<row r="2"><c r="A3"><v>1</v></c></row>', "'A3' is not a cell of this row"),
        ('<row r="2"><c r="C2"><v>1</v></c><c r="B2"><v>1</v></c></row>', "the cells are out of order at B2"),
        ('<row r="2"><c r="XFE2"><v>1</v></c></row>', "'XFE2' is not a cell of this row"),
        ('<row r="2"><c r="A2" t="s"><v>7</v></c></row>', "a shared string the workbook does not hold"),
        ('<row r="2"><c r="A2" t="b"><v>yes</v></c></row>', "not TRUE or FALSE"),
        ('<row r="2"><c r="A2" s="9"><v>1</v></c></row>', "style is not in the workbook"),
        ('<row r="2"><c r="A2" t="x"><v>1</v></c></row>', "type 'x'"),
    ],
)
def test_a_sheet_whose_cells_contradict_themselves_is_refused(data, said):
    with pytest.raises(XlsxRefused, match=said):
        xlsx.read(workbook(data))


def test_sheets_come_in_tab_order_with_hidden_ones_marked_and_chart_sheets_empty():
    filled = '<row r="1"><c r="A1"><v>1</v></c></row>'
    states, roots = ("visible", "hidden", "veryHidden"), ("worksheet", "chartsheet")
    book = xlsx.read(workbook(filled, "", filled, states=states, roots=roots))
    assert [(sheet.number, sheet.name, sheet.hidden, len(sheet.rows)) for sheet in book.sheets] == [
        (1, "Sheet 1", False, 1), (2, "Sheet 2", True, 0), (3, "Sheet 3", True, 1),
    ]  # fmt: skip
    assert [sheet.number for sheet in book.with_cells()] == [1, 3]


def test_strict_open_xml_reads_like_any_workbook():
    data = '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" s="1"><v>45748</v></c></row>'
    (sheet,) = xlsx.read(workbook(data, strings=("<si><t>strict</t></si>",), namespace=STRICT, rels=STRICT_RELS)).sheets
    assert sheet.rows[0].cells == ("strict", "2025-04-01")


def test_a_workbook_openpyxl_writes_reads_as_its_values():
    book = Workbook()
    sheet = book.active
    sheet.title = "Typed"
    sheet.append(["Asha Verma (made up)", 2350.4, 0.1 + 0.2, 85000, True, date(2025, 4, 1), datetime(2025, 4, 1, 10, 30, 15),
                  time(10, 30), None, -0.5])  # fmt: skip
    buffer = io.BytesIO()
    book.save(buffer)
    (read,) = xlsx.read(buffer.getvalue()).sheets
    assert read.name == "Typed"
    assert read.rows[0].cells == (
        "Asha Verma (made up)", "2350.4", "0.3", "85000", "TRUE", "2025-04-01", "2025-04-01T10:30:15", "10:30:00", "",
        "-0.5",
    )  # fmt: skip


@pytest.mark.parametrize(
    ("blob", "said"),
    [
        (b"date,narration\n2025-04-01,x\n", r"not an Excel workbook \(\.xlsx\)"),
        (bytes.fromhex("d0cf11e0a1b11ae1") + bytes(512), r"\(\.xls\) or a workbook locked with a password"),
        (b"PK\x03\x04 not really a zip", "the workbook's zip cannot be read"),
        (zipped({"mimetype": "application/vnd.oasis.opendocument.spreadsheet", "content.xml": "<x/>"}),
         r"OpenDocument spreadsheet \(\.ods\)"),
        (zipped({"_rels/.rels": f'<Relationships xmlns="{PACKAGE}"><Relationship Id="r" Type="{RELS}/officeDocument" '
                 'Target="xl/workbook.bin"/></Relationships>', "xl/workbook.bin": b"\x83\x01"}),
         r"binary workbook \(\.xlsb\)"),  # fmt: skip
        (zipped({"_rels/.rels": f'<Relationships xmlns="{PACKAGE}"><Relationship Id="r" Type="{RELS}/officeDocument" '
                 'Target="word/document.xml"/></Relationships>',
                 "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>'}),
         "the zip holds another kind of document"),  # fmt: skip
        (zipped({"readme.txt": "hello"}), "the zip holds no workbook"),
    ],
)
def test_a_file_that_is_not_an_xlsx_workbook_is_refused_with_what_it_is(blob, said):
    with pytest.raises(XlsxRefused, match=said):
        xlsx.read(blob)


def test_a_part_that_declares_a_document_type_is_refused_before_it_is_parsed():
    laughs = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">]>'
        f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&lol2;</t></is></c></row>'
        "</sheetData></worksheet>"
    )
    blob = zipped(dict(parts("<row/>"), **{"xl/worksheets/sheet1.xml": laughs}))
    with pytest.raises(XlsxRefused, match="declares a document type"):
        xlsx.read(blob)


def test_a_part_not_in_utf8_is_refused():
    sheet = f'<?xml version="1.0" encoding="ISO-8859-1"?><worksheet xmlns="{MAIN}"><sheetData/></worksheet>'
    with pytest.raises(XlsxRefused, match="is not UTF-8"):
        xlsx.read(zipped(dict(parts("<row/>"), **{"xl/worksheets/sheet1.xml": sheet})))
    utf16 = f'<worksheet xmlns="{MAIN}"><sheetData/></worksheet>'.encode("utf-16")
    with pytest.raises(XlsxRefused, match="is not UTF-8"):
        xlsx.read(zipped(dict(parts("<row/>"), **{"xl/worksheets/sheet1.xml": utf16})))


def test_a_sheet_the_workbook_lists_but_does_not_hold_is_refused():
    found = parts('<row r="1"><c r="A1"><v>1</v></c></row>')
    outside = found["xl/_rels/workbook.xml.rels"].replace('Target="worksheets/sheet1.xml"', 'Target="../../../etc/passwd"')
    with pytest.raises(XlsxRefused, match='lists sheet "Sheet 1" but does not hold it'):
        xlsx.read(zipped(dict(found, **{"xl/_rels/workbook.xml.rels": outside})))
    away = 'Target="http://x/s.xml" TargetMode="External"'
    external = found["xl/_rels/workbook.xml.rels"].replace('Target="worksheets/sheet1.xml"', away)
    with pytest.raises(XlsxRefused, match='lists sheet "Sheet 1" but does not hold it'):
        xlsx.read(zipped(dict(found, **{"xl/_rels/workbook.xml.rels": external})))


def test_the_limits_refuse_a_workbook_before_it_can_cost_too_much(monkeypatch):
    row = '<row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c><c r="C1"><v>3</v></c></row>'
    blob = workbook(row)
    for limit, value, said in [
        ("MAX_BYTES", 100, "larger than"),
        ("MAX_PARTS", 3, "more than 3 parts"),
        ("MAX_UNPACKED", 300, "unpacks to more than"),
        ("MAX_CELLS", 2, "more than 2 cells"),
        ("MAX_CHARACTERS", 2, "more than 2 characters"),
        ("MAX_TEXT", 0, "more than 0 characters, more than Excel holds"),
    ]:
        xlsx.forget()
        monkeypatch.setattr(xlsx, limit, value)
        with pytest.raises(XlsxRefused, match=said):
            xlsx.read(blob if limit != "MAX_TEXT" else workbook('<row r="1"><c t="inlineStr"><is><t>x</t></is></c></row>'))
        monkeypatch.undo()


def test_a_zip_holding_one_part_twice_is_refused():
    out = io.BytesIO()
    with pytest.warns(UserWarning), zipfile.ZipFile(out, "w") as archive:
        for name, text in parts('<row r="1"><c r="A1"><v>1</v></c></row>').items():
            archive.writestr(name, text)
        archive.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{MAIN}"><sheetData/></worksheet>')
    with pytest.raises(XlsxRefused, match="holds xl/worksheets/sheet1.xml twice"):
        xlsx.read(out.getvalue())


def test_the_same_bytes_are_read_once_and_give_the_same_cells():
    first = xlsx.read(bank_samples.WORKBOOK)
    assert xlsx.read(bank_samples.WORKBOOK) is first
    xlsx.forget()
    again = xlsx.read(bank_samples.WORKBOOK)
    assert again is not first and again == first


def test_column_names_run_from_a_to_xfd():
    assert [xlsx.column_name(index) for index in (1, 26, 27, 52, 703, 16_384)] == ["A", "Z", "AA", "AZ", "AAA", "XFD"]
