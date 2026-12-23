"""Statement maps (kernel/maps.py) and the bank statement they read (banking/adapters/bank_map.py).

The download comes from testpack/bank_samples.py: Example Bank is made up, and so is its layout, with
the bank's name, the account and the period above the header, dates as 01/04/2025, amounts grouped
1,23,456.78, balances marked Cr and a summary under the lines. A CA's map reads it into the same bank
lines as ArthTrace's template; anything that does not fit is refused at its row.
"""
from __future__ import annotations

import copy
import csv
import io
from decimal import Decimal

import pytest

from arth_engine.errors import CaseFileError, RowError
from arth_engine.kernel import maps, xlsx
from arth_engine.kernel.ids import document_id
from arth_engine.packs.banking.adapters import bank_map
from arth_engine.packs.banking.adapters.bank_statement import BankStatementTemplate

import bank_samples  # testpack is on the path (conftest.py)
import xlsx_writer


@pytest.fixture(autouse=True)
def fresh_reads():
    xlsx.forget()
    yield
    xlsx.forget()


def a_map(**changes) -> dict:
    found = copy.deepcopy(bank_samples.EXAMPLE_MAP)
    found.update(changes)
    return {key: value for key, value in found.items() if value is not None}


def read_lines(blob: bytes, raw: dict | None = None, name: str = "download.csv"):
    """The bank lines a map reads from a file, as a run reads them."""
    adapter = bank_map.MappedBankStatement(maps.parse(raw or a_map(), "test"))
    assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
    rows = adapter.parse(blob, adapter.statement_map.layout, document_id(blob), name)
    return rows, adapter.map(rows, adapter.statement_map.layout, name)


def values(lines) -> list[tuple]:
    """Each line's values in statement order, without the file or row it came from."""
    return [(line.posted, line.value_date, line.narration, line.reference, line.debit, line.credit, line.balance)
            for line in sorted(lines, key=lambda line: line.sequence)]  # fmt: skip


def template_lines():
    adapter = BankStatementTemplate()
    rows = adapter.parse(bank_samples.BANK, "x", document_id(bank_samples.BANK), "bank.csv")
    return adapter.map(rows, "x", "bank.csv")


def test_a_map_is_checked_and_named_by_its_version_and_hash():
    statement_map = maps.parse(a_map(), "test")
    assert (statement_map.id, statement_map.version, statement_map.kind) == ("example-bank-savings", 1, "bank.statement")
    assert statement_map.layout == "map:example-bank-savings/v1" and len(statement_map.sha256) == 64
    assert (statement_map.confirmed_by, statement_map.confirmed_on) == ("CA-01", "2026-12-23")
    entry = statement_map.manifest_entry()
    assert entry["definition"]["header"] == bank_samples.EXAMPLE_HEADER and "confirmed_by" not in entry["definition"]


def test_the_hash_covers_how_the_map_reads_not_who_confirmed_it():
    first = maps.parse(a_map(), "test")
    again = a_map(confirmed_by="CA-02", confirmed_on="2027-01-05", note="read again")
    assert maps.parse(again, "test").sha256 == first.sha256
    assert maps.parse(a_map(end=None, sides=None), "test").sha256 == maps.parse(a_map(end=[], sides={}), "test").sha256
    assert maps.parse(a_map(dates="DD-MM-YYYY"), "test").sha256 != first.sha256
    assert maps.parse(a_map(version=2), "test").sha256 != first.sha256


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"colums": {}}, "colums is not part of a map"),
        ({"header": None}, "the map has no header"),
        ({"format": "arthtrace.statement_map/v9"}, "this engine reads maps in the format arthtrace.statement_map/v1"),
        ({"id": "Example Bank"}, "id is lower-case letters"),
        ({"version": 0}, "version is a whole number from 1"),
        ({"version": True}, "version is a whole number from 1"),
        ({"currency": "Rs"}, "three-letter code"),
        ({"header": ["Date", "date ", "Balance"]}, "two columns titled Date, date"),
        ({"columns": {"date": "Txn Date", "balance": "Closing"}}, "the column for balance is 'Closing', which is not in"),
        ({"columns": {"date": "Txn Date", "value_date": "Txn Date", "balance": "Balance"}}, "Txn Date holds two fields"),
        ({"dates": "D/M/Y"}, "a map's dates are one of DD/MM/YYYY"),
        ({"dates": ["DD/MM/YYYY"]}, "a map's dates are one of DD/MM/YYYY"),
        ({"numbers": {"style": "1,23,456.78"}}, "a map's numbers are one of"),
        ({"header": "Txn Date"}, "header lists the column titles"),
        ({"columns": ["date"]}, "columns names, for each field"),
        ({"sides": {"DR": 1}}, "sides gives each marker"),
        ({"numbers": "1.23.456,78"}, "a map's numbers are one of 1,23,456.78"),
        ({"order": "by date"}, "oldest first or newest first"),
        ({"end": "Statement Summary"}, "end lists the texts"),
        ({"balance_marks": {"Cr": "credit"}}, "balance_marks gives each letter mark"),
        ({"confirmed_by": None}, "the map has no confirmed_by"),
        ({"confirmed_by": "Asha Verma"}, "never a name"),
        ({"confirmed_on": "23/12/2026"}, "as YYYY-MM-DD"),
    ],
)
def test_a_map_that_is_not_complete_or_exact_is_refused_with_what_is_wrong(changes, said):
    with pytest.raises(CaseFileError, match=said):
        maps.parse(a_map(**changes), "firm FIRM-DEMO")


@pytest.mark.parametrize(
    ("text", "written", "read"),
    [
        ("01/04/2025", "DD/MM/YYYY", "2025-04-01"),
        ("1/4/2025", "DD/MM/YYYY", "2025-04-01"),
        ("01-04-2025", "DD-MM-YYYY", "2025-04-01"),
        ("01.04.2025", "DD.MM.YYYY", "2025-04-01"),
        ("01/04/25", "DD/MM/YY", "2025-04-01"),  # a two-digit year is read as 20YY
        ("01-Apr-2025", "DD-MMM-YYYY", "2025-04-01"),
        ("01-APR-25", "DD-MMM-YY", "2025-04-01"),
        ("01 Apr 2025", "DD MMM YYYY", "2025-04-01"),
        ("2025-04-01", "YYYY-MM-DD", "2025-04-01"),
        ("04/01/2025", "MM/DD/YYYY", "2025-04-01"),
        ("2025-04-01", "DD/MM/YYYY", "2025-04-01"),  # a workbook's date cell, under any format
        ("2025-04-01T00:00:00", "DD/MM/YYYY", "2025-04-01"),
    ],
)
def test_a_date_is_read_in_the_one_format_the_map_declares(text, written, read):
    assert maps.read_date(text, written) == read


@pytest.mark.parametrize(
    ("text", "written", "said"),
    [
        ("01-04-2025", "DD/MM/YYYY", "is not a date written DD/MM/YYYY"),
        ("31/02/2025", "DD/MM/YYYY", "is not a real date"),
        ("01-Avr-2025", "DD-MMM-YYYY", "'Avr' is not a month"),
        ("April 1, 2025", "DD MMM YYYY", "is not a date written"),
    ],
)
def test_a_date_in_another_format_is_refused(text, written, said):
    with pytest.raises(ValueError, match=said):
        maps.read_date(text, written)


@pytest.mark.parametrize(
    ("text", "style", "read"),
    [
        ("1,23,456.78", "1,23,456.78", "123456.78"),
        ("12,34,56,789.00", "1,23,456.78", "123456789.00"),
        ("1,234.50", "1,23,456.78", "1234.50"),
        ("999.99", "1,23,456.78", "999.99"),
        ("123456.78", "1,23,456.78", "123456.78"),  # no commas: a workbook's number cell, in every style
        ("-2,350.40", "1,23,456.78", "-2350.40"),
        ("123,456.78", "123,456.78", "123456.78"),
        ("1,234,567", "123,456.78", "1234567"),
        ("85000.00", "123456.78", "85000.00"),
    ],
)
def test_a_number_is_read_in_the_grouping_the_map_declares(text, style, read):
    assert maps.read_number(text, style) == Decimal(read)


@pytest.mark.parametrize(
    ("text", "style"),
    [
        ("1,234,567.00", "1,23,456.78"),  # Western grouping under an Indian map
        ("12,3456.00", "1,23,456.78"),
        ("1,23,456.78", "123,456.78"),  # Indian grouping under a Western map
        ("1,234.50", "123456.78"),  # any comma, where the map allows none
        ("₹2,350.40", "1,23,456.78"),
        ("2 350.40", "1,23,456.78"),
        ("(2,350.40)", "1,23,456.78"),
    ],
)
def test_a_number_grouped_any_other_way_is_refused_not_guessed(text, style):
    with pytest.raises(ValueError, match="is not a number written"):
        maps.read_number(text, style)


def test_a_balance_marked_cr_or_dr_takes_its_sign_from_the_mark():
    marks = {"Cr": "plus", "Dr": "minus"}
    assert maps.read_marked("2,05,000.00 Cr", "1,23,456.78", marks) == Decimal("205000.00")
    assert maps.read_marked("500.00 dr", "1,23,456.78", marks) == Decimal("-500.00")
    assert maps.read_marked("0.00", "1,23,456.78", marks) == Decimal("0.00")
    with pytest.raises(ValueError, match="both a minus sign and the mark Dr"):
        maps.read_marked("-500.00 Dr", "1,23,456.78", marks)


def test_the_example_download_reads_into_the_template_statements_lines():
    rows, lines = read_lines(bank_samples.EXAMPLE, name="example-bank.csv")
    assert values(lines) == values(template_lines())
    assert [row.source.row for row in rows] == list(range(8, 32))  # the header is row 7, under the preamble
    first = dict(rows[0].cells)
    printed = ("01/04/2025", "85,000.00", "2,05,000.00 Cr")
    assert (first["Txn Date"], first["Credit"], first["Balance"]) == printed


def test_the_same_download_as_an_excel_workbook_reads_by_the_same_map():
    rows, lines = read_lines(bank_samples.EXAMPLE_WORKBOOK, name="example-bank.xlsx")
    assert values(lines) == values(template_lines())
    assert dict(rows[0].cells)["Txn Date"] == "2025-04-01"  # a date cell


def test_the_same_download_as_a_web_page_reads_by_the_same_map():
    rows, lines = read_lines(bank_samples.EXAMPLE_WEB, name="example-bank-web.xls")
    assert values(lines) == values(template_lines())
    assert [row.source.row for row in rows] == list(range(7, 31))  # under a heading and the account's own table
    table = maps.locate(bank_samples.EXAMPLE_WEB, maps.parse(a_map(), "test"))
    assert (table.form, table.header_row, len(table.rows), table.end_row) == ("html", 6, 24, 32)
    stray = bank_samples.EXAMPLE_WEB.replace(b"2,05,000.00 Cr</td></tr>", b"2,05,000.00 Cr</td><td>x</td></tr>", 1)
    with pytest.raises(RowError, match="row 7: has a value in column H, past the header's last column"):
        read_lines(stray, name="example-bank-web.xls")


def test_the_table_is_found_under_the_preamble_and_ends_at_its_marker():
    table = maps.locate(bank_samples.EXAMPLE, maps.parse(a_map(), "test"))
    assert (table.form, table.header_row, len(table.rows), table.end_row) == ("csv", 7, 24, 33)
    assert table.titles == tuple(bank_samples.EXAMPLE_HEADER)


def test_a_header_printed_again_is_passed_over_and_spaces_and_capitals_do_not_count():
    text = bank_samples.EXAMPLE.decode().replace("Txn Date,Value Date", "TXN  DATE,Value date", 1)
    page = ",".join(bank_samples.EXAMPLE_HEADER) + "\n"
    at = text.index("10/04/2025")
    rows, lines = read_lines((text[:at] + page + text[at:]).encode())
    assert len(lines) == 24 and values(lines) == values(template_lines())


def test_a_file_whose_header_is_not_the_maps_does_not_fit():
    adapter = bank_map.MappedBankStatement(maps.parse(a_map(), "test"))
    assert adapter.detect(bank_samples.BANK) is None
    assert adapter.explain(bank_samples.BANK).startswith("map example-bank-savings v1: its header row (Txn Date,")
    deep = ("x\n" * 30).encode() + bank_samples.EXAMPLE  # the header past the first 30 rows
    assert adapter.detect(deep) is None and "not in the file's first 30 rows" in adapter.explain(deep)


@pytest.mark.parametrize(
    ("change", "column", "said"),
    [
        (('"2,350.40"', '"2,3,50.40"'), "Debit", "is not a number written 1,23,456.78"),
        (("03/04/2025,03/04/2025", "31/02/2025,03/04/2025"), "Txn Date", "is not a real date"),
        (("03/04/2025,03/04/2025", ",03/04/2025"), "Txn Date", "is empty: every line of a statement has its date"),
        (('"2,02,649.60 Cr"', '"2,02,649.60 Cr."'), "Balance", "is not a number written"),
        (('"2,350.40",,', '"2,350.40","5.00",'), "Credit", "not both"),
        (('"2,350.40",,', '"-2,350.40",,'), "Debit", "below zero"),
    ],
)
def test_a_line_that_does_not_read_is_refused_at_its_row_naming_the_banks_column(change, column, said):
    text = bank_samples.EXAMPLE.decode().replace(*change, 1)
    with pytest.raises(RowError, match=said) as refused:
        read_lines(text.encode(), name="example-bank.csv")
    assert (refused.value.document, refused.value.row, refused.value.column) == ("example-bank.csv", 9, column)


def test_without_an_end_marker_the_summary_rows_are_refused_rather_than_read_as_lines():
    with pytest.raises(RowError, match="row 33, column Txn Date") as refused:
        read_lines(bank_samples.EXAMPLE, a_map(end=[]))
    assert refused.value.row == 33


def test_a_value_past_the_header_is_refused_at_its_row():
    text = bank_samples.EXAMPLE.decode().replace('"10,36,308.85 Cr"\n', '"10,36,308.85 Cr",note\n', 1)  # row 31
    with pytest.raises(RowError, match="row 31: has a value in column 8, past the header's last column"):
        read_lines(text.encode())


def test_a_statement_listed_newest_first_reads_in_its_own_order():
    lines = list(csv.reader(io.StringIO(bank_samples.EXAMPLE.decode())))
    newest = lines[:7] + list(reversed(lines[7:31])) + lines[31:]
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(newest)
    _, read = read_lines(out.getvalue().encode(), a_map(order="newest first"))
    assert values(read) == values(template_lines())
    assert min(read, key=lambda line: line.sequence).source.row == 31  # the oldest line is printed last


def test_one_amount_column_with_a_side_column_reads_as_debits_and_credits():
    rows = [["Date", "Particulars", "Amount", "Dr/Cr", "Balance"],
            ["01-04-2025", "Salary (made up)", "85,000.00", "CR", "2,05,000.00"],
            ["03-04-2025", "Groceries (made up)", "2,350.40", "dr", "2,02,649.60"]]  # fmt: skip
    raw = a_map(
        header=rows[0], dates="DD-MM-YYYY", end=[], balance_marks={}, sides={"DR": "debit", "CR": "credit"},
        columns={"date": "Date", "narration": "Particulars", "amount": "Amount", "side": "Dr/Cr", "balance": "Balance"},
    )  # fmt: skip
    _, lines = read_lines(xlsx_writer.workbook(rows), raw)
    assert [(line.credit.amount, line.debit.amount) for line in lines] == [
        (Decimal("85000.00"), Decimal("0.00")), (Decimal("0.00"), Decimal("2350.40")),
    ]  # fmt: skip
    rows[2][3] = "D"
    with pytest.raises(RowError, match=r"'D' is not one of the map's sides \(DR, CR\)") as refused:
        read_lines(xlsx_writer.workbook(rows), raw)
    assert refused.value.column == "Dr/Cr"


@pytest.mark.parametrize(
    ("columns", "sides", "said"),
    [
        ({"date": "Txn Date", "narration": "Description", "debit": "Debit", "credit": "Credit"}, {},
         "no column for balance"),
        ({"date": "Txn Date", "narration": "Description", "debit": "Debit", "balance": "Balance"}, {},
         "both a debit and a credit"),
        ({"date": "Txn Date", "narration": "Description", "debit": "Debit", "credit": "Credit", "amount": "Value Date",
          "side": "Ref No./Cheque No.", "balance": "Balance"}, {}, "names the amounts twice"),  # fmt: skip
        ({"date": "Txn Date", "narration": "Description", "amount": "Debit", "balance": "Balance"}, {},
         "needs a side column"),
        ({"date": "Txn Date", "narration": "Description", "amount": "Debit", "side": "Credit", "balance": "Balance"},
         {"D": "debit"}, "which markers mean debit and which credit"),  # fmt: skip
        ({"date": "Txn Date", "narration": "Description", "debit": "Debit", "credit": "Credit", "balance": "Balance"},
         {"D": "debit"}, "sides are for a side column"),  # fmt: skip
        ({"date": "Txn Date", "narration": "Description", "debit": "Debit", "credit": "Credit", "balance": "Balance",
          "cheque": "Ref No./Cheque No."}, {}, "a bank statement has no field cheque"),  # fmt: skip
    ],
)
def test_a_map_that_cannot_read_a_bank_statement_says_why(columns, sides, said):
    assert said in bank_map.check(maps.parse(a_map(columns=columns, sides=sides), "test"))


def test_the_example_map_reads_a_bank_statement():
    assert bank_map.check(maps.parse(a_map(), "test")) == ""
