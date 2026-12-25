"""arth layout: a file's titles and the kind of each value, never a value, a name or the file's name.

Every file here is made up: Asha Example, Example Bank and their PAN and TAN, which start ZZZ as the
test pack's made-up ones do, are no one's. Each test that reads a file also looks for every one of its
values in what the check shows, and finds none.
"""
from __future__ import annotations

import io
import sys
import zlib
from datetime import date

import openpyxl
import pytest

from arth_engine import cli
from arth_engine.kernel import layout, pdf, xls, xlsx

import pdf_writer  # testpack is on the path (conftest.py)
import xls_writer
import xlsx_writer
import zip_writer

NAME = "ASHA EXAMPLE"
PAN = "ZZZPZ9999Z"
TAN = "ZZZZ99999Z"
BANK = "EXAMPLE BANK LIMITED"
PASSWORD = "01011990"  # a made-up date of birth, the kind of password such downloads are locked with
FORM_26AS = "\n".join([
    "Annual Tax Statement",
    "Data updated till^14-Nov-2026",
    f"Permanent Account Number (PAN)^{PAN}^Current Status of PAN^Active^Financial Year^2025-26",
    f"Name of Assessee^{NAME}",
    "Address of Assessee^12 EXAMPLE NAGAR, EXAMPLE CITY",
    "PART-I - Details of Tax Deducted at Source",
    "Sr. No.^Name of Deductor^TAN of Deductor^^^^^Total Amount Paid / Credited^Total Tax Deducted #^Total TDS Deposited",
    f"1^{BANK}^{TAN}^^^^^1,20,000.00^12,000.00^12,000.00",
    "^Sr. No.^Section^Transaction Date^Status of Booking^Date of Booking^Remarks**^Amount Paid / Credited"
    "^Tax Deducted##^TDS Deposited",
    "^1^194A^31-Mar-2026^F^15-May-2026^-^30000.00^3000.00^3000.00",
    "^2^194A^31-Dec-2025^F^15-Feb-2026^-^30000.00^3000.00^3000.00",
    "^3^194A^30-Sep-2025^F^15-Nov-2025^-^30000.00^3000.00^3000.00",
    "^4^194A^30-Jun-2025^U^15-Aug-2025^-^30000.00^3000.00^0.00",
    "No Transactions Present",
]) + "\n"  # fmt: skip
VALUES = ("ASHA", "EXAMPLE", PAN, TAN, "9999", "99999", "1,20,000", "12,000", "30000", "3000.00", "14-Nov-2026",
          "31-Mar-2026", "15-May-2026", "2025-26", "194A", "NAGAR", PASSWORD)  # fmt: skip


def _shown(parts) -> str:
    return "\n".join([part.said for part in parts] + [row for part in parts for row in part.rows])


def _no_values(text: str, values=VALUES) -> None:
    assert [value for value in values if value.lower() in text.lower()] == []


def _never(what: str) -> str:
    raise AssertionError(f"no password should be asked for {what}")


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    xlsx.forget()
    yield
    pdf.forget()
    xlsx.forget()


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("1,23,456.78", "[number, 2 decimals, commas]"),
        ("30000.00", "[number, 2 decimals]"),
        ("(1,200.00)", "[number, 2 decimals, commas, in brackets]"),
        ("-50", "[number, minus]"),
        ("12000.00 Cr", "[number, 2 decimals, Cr or Dr]"),
        ("Rs. 4,210.00", "[number, 2 decimals, commas]"),
        ("17", "[number]"),
        ("123456789012", "[long number]"),
        ("31/03/2026", "[date ##/##/####]"),
        ("2026-03-31", "[date ####-##-##]"),
        ("31-Mar-2026", "[date ##-Mon-####]"),
        ("16-Apr-2025 14:02:17", "[date ##-Mon-#### ##:##:##]"),
        ("15 September 2025", "[date ## Month ####]"),
        (PAN, "[PAN-shaped]"),
        (PAN.lower(), "[PAN-shaped]"),
        (TAN, "[TAN-shaped]"),
        ("194A", "[code]"),
        ("SFT-016(SB)", "[code]"),
        ("12 EXAMPLE NAGAR", "[text with digits]"),
        ("2025-26", "[digits and marks]"),
        ("+91 99999 99999", "[digits and marks]"),
        ("F", "[letter]"),
        ("-", "-"),
        ("***", "***"),
        ("~~~~", "[marks]"),
        (NAME, "[text]"),
        ("Interest from savings bank", "[text]"),
        ("asha@example.com", "[text]"),
        ("", "[ ]"),
        ("   ", "[ ]"),
    ],
)
def test_a_value_shows_only_as_its_kind(value, shown):
    assert layout.kind(value) == shown


@pytest.mark.parametrize(
    ("cell", "shown"),
    [
        ("Name of Deductor", "Name of Deductor"),
        ("Amount Paid / Credited", "Amount Paid / Credited"),
        ("Tax  Deducted\n#", "Tax Deducted #"),
        ("PART-I - Details of Tax Deducted at Source", "PART-I - Details of Tax Deducted at Source"),
        ("E-mail Address", "E-mail Address"),
        ("SR. NO.", "SR. NO."),
        (NAME, None),
        (BANK, None),  # Example, and Limited, are not listed
        ("State Bank", None),
        ("asha@example.com", None),
        ("Section 194A", None),
        ("Amount (" + "x" * 80 + ")", None),
    ],
)
def test_a_title_shows_only_when_every_word_of_it_is_listed(cell, shown):
    assert layout.title(cell) == shown


def test_the_listed_words_hold_no_name_of_a_person_a_company_or_a_bank():
    names = ("kumar", "singh", "sharma", "gupta", "patel", "shah", "khan", "devi", "lal", "ram", "raj", "das",
             "rao", "reddy", "nair", "iyer", "jain", "verma", "yadav", "priya", "rahul", "amit", "asha", "example")  # fmt: skip
    businesses = ("limited", "ltd", "pvt", "private", "india", "indian", "state", "national", "union", "central",
                  "corporation", "industries", "enterprises", "solutions", "technologies", "services", "hdfc", "icici",
                  "axis", "kotak", "baroda", "canara", "punjab", "maharashtra", "infosys", "reliance", "tata")  # fmt: skip
    months = ("january", "february", "april", "june", "july", "august", "september", "october", "november", "december")
    assert [word for word in names + businesses + months if word in layout.WORDS] == []
    assert all(word == word.lower() and word.isalpha() and word.isascii() for word in layout.WORDS)


def test_form_26as_text_download_in_a_locked_zip_shows_its_titles_and_no_value():
    asked = []

    def ask(what: str) -> str:
        asked.append(what)
        return PASSWORD

    blob = zip_writer.build({f"{PAN}-2026.txt": FORM_26AS.encode("utf-8")}, PASSWORD)
    parts = layout.describe(blob, ask)
    assert asked == ["the zip"]
    (part,) = parts
    assert part.said == ("file 1 of 1 in the zip, named like *#*-#.txt: a text file, columns split at ^, "
                         "14 lines with text")  # fmt: skip
    assert part.rows == (
        "line 1: Annual Tax Statement",
        "line 2: [text] | [date ##-Mon-####]",
        "line 3: [text] | [PAN-shaped] | [text] | [text] | [text] | [digits and marks]",
        "line 4: Name of Assessee | [other words]",
        "line 5: [text] | [text with digits]",
        "line 6: PART-I - Details of Tax Deducted at Source",
        "line 7: Sr. No. | Name of Deductor | TAN of Deductor | [ ] | [ ] | [ ] | [ ] | Total Amount Paid / Credited"
        " | Total Tax Deducted # | Total TDS Deposited",
        "line 8: [number] | [text] | [TAN-shaped] | [ ] | [ ] | [ ] | [ ] | [number, 2 decimals, commas]"
        " | [number, 2 decimals, commas] | [number, 2 decimals, commas]",
        "line 9: [ ] | Sr. No. | Section | Transaction Date | Status of Booking | Date of Booking | Remarks**"
        " | Amount Paid / Credited | Tax Deducted## | TDS Deposited",
        "lines 10 to 13, 4 alike: [ ] | [number] | [code] | [date ##-Mon-####] | [letter] | [date ##-Mon-####] | -"
        " | [number, 2 decimals] | [number, 2 decimals] | [number, 2 decimals]",
        "line 14: No Transactions Present",
    )
    assert part.unlisted == 1  # the name, beside Name of Assessee
    _no_values(_shown(parts))


def test_a_wrong_password_is_refused_without_the_name_of_the_file_it_was_for():
    blob = zip_writer.build({f"{PAN}-2026.txt": FORM_26AS.encode("utf-8")}, PASSWORD)
    with pytest.raises(layout.LayoutRefused) as refused:
        layout.describe(blob, lambda what: "31121999")
    assert str(refused.value) == layout.WRONG
    _no_values(str(refused.value))


def test_a_zip_locked_with_aes_is_refused_before_a_password_is_asked_for():
    blob = zip_writer.build({"statement.txt": b"Date^Amount\n"}, aes=True)
    with pytest.raises(layout.LayoutRefused) as refused:
        layout.describe(blob, _never)
    assert str(refused.value) == layout.AES


def test_each_file_in_a_zip_shows_in_turn_and_a_zip_in_a_zip_is_refused():
    blob = zip_writer.build({"statement.csv": b"Date,Amount\n31/03/2026,10.00\n", "notes.txt": b"Remarks\n"})
    parts = layout.describe(blob, _never)
    assert [part.said for part in parts] == [
        "file 1 of 2 in the zip, named like notes.txt: a text file with one column (no separator on its lines), "
        "1 line with text",
        "file 2 of 2 in the zip, named like statement.csv: a CSV file, columns split at commas, 2 lines with text",
    ]
    assert parts[1].rows == ("line 1: Date | Amount", "line 2: [date ##/##/####] | [number, 2 decimals]")
    with pytest.raises(layout.LayoutRefused, match="a zip inside the zip"):
        layout.describe(zip_writer.build({"inner.zip": blob}), _never)


def test_a_zip_too_large_to_unpack_is_refused(monkeypatch):
    monkeypatch.setattr(layout, "MAX_UNPACKED", 10)
    with pytest.raises(layout.LayoutRefused, match="unpacks to more than"):
        layout.describe(zip_writer.build({"a.txt": b"Remarks and more remarks\n"}), _never)


def test_an_ais_style_csv_shows_its_header_and_the_kind_of_each_value():
    blob = (
        "SR. NO.,INFORMATION CODE,INFORMATION DESCRIPTION,INFORMATION SOURCE,COUNT,AMOUNT\r\n"
        f'1,SFT-016(SB),Interest from savings bank,"{BANK} ({TAN})",1,"4,210.00"\r\n'
    ).encode("utf-8-sig")
    (part,) = layout.describe(blob, _never)
    assert part.said == "a CSV file, columns split at commas, 2 lines with text"
    assert part.rows == (
        "line 1: SR. NO. | INFORMATION CODE | INFORMATION DESCRIPTION | INFORMATION SOURCE | COUNT | AMOUNT",
        "line 2: [number] | [code] | [text] | [text with digits] | [number] | [number, 2 decimals, commas]",
    )
    _no_values(_shown([part]), VALUES + ("4,210",))


def test_a_separator_is_the_one_most_lines_use():
    blob = b"Date|Narration|Amount\n31/03/2026|NEFT, salary|10.00\n01/04/2026|ATM|20.00\n"
    (part,) = layout.describe(blob, _never)
    assert part.said == "a text file, columns split at |, 3 lines with text"
    assert part.rows[1] == "lines 2 to 3, 2 alike: [date ##/##/####] | [text] | [number, 2 decimals]"


def test_excels_unicode_text_shows_as_its_tab_separated_columns():
    blob = "Date\tNarration\tAmount\r\n31/03/2026\tASHA EXAMPLE\t30000.00\r\n".encode("utf-16")
    (part,) = layout.describe(blob, _never)
    assert part.said == "a text file, columns split at tabs, 2 lines with text"
    assert part.rows == ("line 1: Date | Narration | Amount", "line 2: [date ##/##/####] | [text] | [number, 2 decimals]")


def test_every_sheet_of_a_workbook_shows_and_no_sheet_name_does():
    book = openpyxl.Workbook()
    first = book.active
    first.title = f"{PAN} AIS"
    first.append(["Information Description", "Reported On", "Amount"])
    first.append(["Interest from savings bank", date(2026, 3, 31), 4210.5])
    second = book.create_sheet(NAME)
    second.append(["Remarks"])
    second.sheet_state = "hidden"
    out = io.BytesIO()
    book.save(out)
    parts = layout.describe(out.getvalue(), _never)
    assert [part.said for part in parts] == [
        "an Excel workbook (.xlsx), sheet 1 of 2, 2 rows with text",
        "an Excel workbook (.xlsx), sheet 2 of 2, hidden in Excel, 1 row with text",
    ]
    assert parts[0].rows == (
        "row 1: Information Description | Reported On | Amount",
        "row 2: [text] | [date ####-##-##] | [number, 1 decimal]",
    )
    _no_values(_shown(parts))


def test_an_xls_workbook_shows_as_the_same_xlsx_one_would():
    rows = [["Date", "Narration", "Amount"], [date(2026, 3, 31), BANK, 30000.0]]
    old = layout.describe(xls_writer.workbook(sheets=[(PAN, rows, False)]), _never)
    new = layout.describe(xlsx_writer.workbook(rows, sheet=PAN), _never)
    assert [part.rows for part in old] == [part.rows for part in new]
    assert old[0].said == "an Excel 97-2003 workbook (.xls), 2 rows with text"
    _no_values(_shown(old))


def test_a_workbook_locked_with_a_password_is_refused_with_what_to_do():
    with pytest.raises(layout.LayoutRefused) as refused:
        layout.describe(xls_writer.workbook([["Date"]], password=True), _never)
    assert str(refused.value) == xls.LOCKED


def test_a_saved_web_page_shows_its_tables():
    page = (
        "<html><body><h1>Annual Tax Statement</h1><table>"
        "<tr><th>Name of Deductor</th><th>TAN of Deductor</th><th>Total Amount Paid / Credited</th></tr>"
        f"<tr><td>{BANK}</td><td>{TAN}</td><td>1,20,000.00</td></tr></table></body></html>"
    ).encode("utf-8")
    (part,) = layout.describe(page, _never)
    assert part.said == "a web page, 3 rows with text"
    assert part.rows == (
        "row 1: Annual Tax Statement",
        "row 2: Name of Deductor | TAN of Deductor | Total Amount Paid / Credited",
        "row 3: [text] | [TAN-shaped] | [number, 2 decimals, commas]",
    )


def _statement_pdf(password: str | None = None) -> bytes:
    lines = [(800, ((50, "Annual Tax Statement"),)), (780, ((50, "Name of Assessee"), (250, NAME))),
             (760, ((50, "Name of Deductor"), (250, "TAN of Deductor"), (400, "Amount Paid / Credited"))),
             (740, ((50, BANK), (250, TAN), (400, "30000.00"))), (720, ((50, BANK), (250, TAN), (400, "3000.00")))]  # fmt: skip
    page = b"".join(pdf_writer.text("F1", 9, x, y, text) for y, pieces in lines for x, text in pieces)
    return pdf_writer.build([page], password=password)


def test_a_pdf_shows_each_line_split_into_columns():
    (part,) = layout.describe(_statement_pdf(), _never)
    assert part.said == "a PDF of 1 page, columns split at wide gaps, 5 lines with text"
    assert part.rows == (
        "page 1 line 1: Annual Tax Statement",
        "page 1 line 2: Name of Assessee | [other words]",
        "page 1 line 3: Name of Deductor | TAN of Deductor | Amount Paid / Credited",
        "page 1 lines 4 to 5, 2 alike: [text] | [TAN-shaped] | [number, 2 decimals]",
    )
    _no_values(_shown([part]))


def test_a_locked_pdf_asks_for_its_password_once_and_a_wrong_one_is_refused():
    asked = []
    blob = _statement_pdf(PASSWORD)
    (part,) = layout.describe(blob, lambda what: asked.append(what) or PASSWORD)
    assert asked == ["the PDF"]
    assert part.rows[2] == "page 1 line 3: Name of Deductor | TAN of Deductor | Amount Paid / Credited"
    with pytest.raises(layout.LayoutRefused, match="the password does not open this PDF") as refused:
        layout.describe(blob, lambda what: "31121999")
    _no_values(str(refused.value))


def test_a_scanned_pdf_shows_that_it_has_no_text():
    scan = pdf_writer.pictures([(595, 842, 8, 8, zlib.compress(bytes(8)))])
    (part,) = layout.describe(scan, _never)
    assert part.said == "a PDF with no text, only pictures (a scan?): the check shows text only"
    assert part.rows == ()


def test_rows_that_show_alike_show_once_and_at_most_max_shown_runs_show(monkeypatch):
    monkeypatch.setattr(layout, "MAX_SHOWN", 2)
    blob = b"Date,Amount\n" + b"31/03/2026,10.00\n" * 3 + b"Remarks\n" + b"31/03/2026,abc\n" * 4
    (part,) = layout.describe(blob, _never)
    assert part.rows == (
        "line 1: Date | Amount",
        "lines 2 to 4, 3 alike: [date ##/##/####] | [number, 2 decimals]",
        "... and 5 more lines, not shown",
    )


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        (f"{PAN}-2026.zip", "*#*-#.zip"),
        ("AIS_Interest.csv", "AIS_Interest.csv"),
        (f"AIS_{PAN}_2025-26_SFT-016.csv", "AIS_*#*_#-#_SFT-#.csv"),
        ("ASHA_EXAMPLE_TIS.pdf", "*_*_TIS.pdf"),
        ("Z.txt", "*.txt"),  # a single letter never shows: it could end a PAN
        ("folder/26AS statement.TXT", "#AS statement.txt"),
        ("archive", "*"),
    ],
)
def test_a_files_name_shows_only_its_listed_words(name, shown):
    assert layout.masked_name(name) == shown


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        (f'cell B4 of sheet "{NAME}" holds a duration; the file {PAN}.xlsx',
         'cell B4 of sheet "..." holds a duration; the file [an id].xlsx'),
        ("sheet \"x\", cell C7: '30,000.00 Cr' is not a number", 'sheet "...", cell C7: "..." is not a number'),
        ("1234567890123456789 is larger than Excel holds", "# is larger than Excel holds"),
        ("the workbook's part xl/styles.xml is damaged", "the workbook's part xl/styles.xml is damaged"),
        ("the page has more than 2,000,000 cells", "the page has more than 2,000,000 cells"),
    ],
)
def test_a_readers_reason_leaves_out_what_it_quotes_from_the_file(said, shown):
    assert layout.clean(said) == shown


def test_a_json_file_and_a_file_of_another_kind_are_refused_with_what_to_do():
    with pytest.raises(layout.LayoutRefused) as refused:
        layout.describe(b'{"PAN": "' + PAN.encode() + b'"}', _never)
    assert str(refused.value) == layout.JSON
    with pytest.raises(layout.LayoutRefused) as refused:
        layout.describe(b"\x00\x01\x02binary", _never)
    assert str(refused.value) == layout.NEITHER


def test_arth_layout_checks_each_file_in_a_folder_and_prints_no_name_and_no_value(tmp_path, capsys):
    folder = tmp_path / f"downloads of {NAME}"
    folder.mkdir()
    (folder / f"{PAN}-2026.zip").write_bytes(zip_writer.build({f"{PAN}.txt": FORM_26AS.encode()}))
    (folder / "AIS_Interest.csv").write_text("Account Number,Interest Amount\n0012345678,4210.50\n", encoding="utf-8")
    (folder / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    assert cli.main(["layout", str(folder)]) == 0
    out = capsys.readouterr().out
    assert out.startswith(cli.LAYOUT_HEAD + "\nArthTrace engine 0.2.0\n\nFile 1 of 2, named like AIS_Interest.csv\n"
                          "  A CSV file, columns split at commas, 2 lines with text\n")
    assert "\nFile 2 of 2, named like *#*-#.zip\n  File 1 of 1 in the zip, named like *#*.txt: a text file" in out
    assert "    line 2: [long number] | [number, 2 decimals]\n" in out
    assert "    1 title cell showed as [other words]\n" in out
    assert out.endswith(cli.LAYOUT_FOOT + "\n")
    _no_values(out, VALUES + ("0012345678", "4210", "downloads", str(tmp_path)))


def test_a_locked_file_is_not_read_without_a_terminal_and_the_next_one_is(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    (tmp_path / "entries.zip").write_bytes(zip_writer.build({"entries.txt": FORM_26AS.encode()}, PASSWORD))
    (tmp_path / "statement.csv").write_text("Date,Amount\n31/03/2026,10.00\n", encoding="utf-8")
    assert cli.main(["layout", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "File 1 of 2, named like entries.zip\n  Not read: it is locked: run the check in Terminal, where you" in out
    assert "File 2 of 2, named like statement.csv\n  A CSV file" in out


def test_a_locked_file_opens_with_the_password_typed_at_the_prompt_and_it_is_never_printed(tmp_path, capsys,
                                                                                          monkeypatch):
    prompts = []
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: prompts.append(prompt) or PASSWORD)
    (tmp_path / "entries.zip").write_bytes(zip_writer.build({"entries.txt": FORM_26AS.encode()}, PASSWORD))
    assert cli.main(["layout", str(tmp_path / "entries.zip")]) == 0
    out = capsys.readouterr().out
    assert prompts == ["Password for file 1, the zip (not shown, not kept): "]
    assert "  File 1 of 1 in the zip, named like entries.txt: a text file, columns split at ^, 14 lines" in out
    _no_values(out)


def test_no_password_typed_leaves_the_file_unread(tmp_path, capsys, monkeypatch):
    def interrupted(prompt):
        raise EOFError

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.getpass, "getpass", interrupted)
    (tmp_path / "entries.zip").write_bytes(zip_writer.build({"entries.txt": FORM_26AS.encode()}, PASSWORD))
    assert cli.main(["layout", str(tmp_path)]) == 0
    assert "  Not read: no password was typed, so it was not opened\n" in capsys.readouterr().out


def test_a_file_a_reader_fails_on_is_not_read_and_only_the_kind_of_failure_shows(tmp_path, capsys, monkeypatch):
    def fails(blob, ask):
        raise ValueError(f"cell holds {NAME}")

    monkeypatch.setattr(layout, "describe", fails)
    (tmp_path / "a.csv").write_text("Date\n", encoding="utf-8")
    assert cli.main(["layout", str(tmp_path / "a.csv")]) == 0
    out = capsys.readouterr().out
    assert "  Not read: the file could not be read (ValueError)\n" in out
    _no_values(out)


def test_a_path_with_nothing_there_is_refused_without_printing_it(tmp_path, capsys):
    missing = tmp_path / f"{PAN}.zip"
    assert cli.main(["layout", str(missing)]) == 2
    captured = capsys.readouterr()
    assert captured.err == "Refused: there is no file or folder at that path\n"
    assert captured.out == ""
