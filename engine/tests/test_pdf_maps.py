"""Statement maps that read PDFs ("form": "pdf", kernel/maps.py) through the PDF reader's tables
(kernel/pdf.py).

Example Bank's statement and Example Broker's report come from testpack/bank_samples.py and
fsi_samples.py as PDFs written byte by byte (pdf_writer.py); both are made up, and so are their
layouts. A PDF map reads them into the same bank lines and dividends as their CSV files. Every line is
cited by its page and its line on the page, and nothing on a page is passed over unless the map says so.
"""
from __future__ import annotations

import copy
import json

import pytest

from arth_engine import cli, registry
from arth_engine.errors import CaseFileError, RowError
from arth_engine.kernel import maps, pdf
from arth_engine.kernel.ids import document_id
from arth_engine.packs.banking.adapters import bank_map
from arth_engine.packs.banking.adapters.bank_statement import BankStatementTemplate
from arth_engine.packs.foreign_income.adapters import dividend_map
from arth_engine.packs.funds.adapters.groww_ledger import GrowwFundsLedger

import bank_samples  # testpack is on the path (conftest.py)
import fsi_samples
import pdf_samples


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    yield
    pdf.forget()


def a_map(base: dict = bank_samples.EXAMPLE_PDF_MAP, **changes) -> dict:
    found = copy.deepcopy(base)
    found.update(changes)
    return {key: value for key, value in found.items() if value is not None}


def read_lines(blob: bytes, raw: dict | None = None, name: str = "statement.pdf"):
    """The raw rows and bank lines a map reads from a file, as a run reads them."""
    adapter = bank_map.MappedBankStatement(maps.parse(raw or a_map(), "test"))
    assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
    rows = adapter.parse(blob, adapter.statement_map.layout, document_id(blob), name)
    return rows, adapter.map(rows, adapter.statement_map.layout, name)


def values(lines) -> list[tuple]:
    """Each line's values in statement order, without the file or the place it came from."""
    return [(line.posted, line.value_date, line.narration, line.reference, line.debit, line.credit, line.balance)
            for line in sorted(lines, key=lambda line: line.sequence)]  # fmt: skip


def csv_lines():
    return read_lines(bank_samples.EXAMPLE, bank_samples.EXAMPLE_MAP, "download.csv")[1]


def test_a_banks_pdf_statement_reads_through_its_map_into_the_lines_of_its_csv():
    rows, lines = read_lines(bank_samples.EXAMPLE_PDF)
    assert values(lines) == values(csv_lines()) and len(lines) == 24
    places = [(row.source.page, row.source.row) for row in rows]
    assert places[0] == (1, 9) and places == sorted(places)
    assert [page for page, _ in places].count(1) == 14 and [page for page, _ in places].count(2) == 10
    # page 2 reuses page 1's line numbers, so every record's ID carries its page
    assert len({row.id for row in rows}) == len({line.id for line in lines}) == 24
    assert bank_map.summary(lines).said == (
        "Opening balance 120000.00 INR, closing balance 1036308.85 INR; every balance follows from the one before"
    )


def test_the_header_on_two_lines_printed_again_on_page_two_and_the_lines_passed_over():
    table = maps.locate(bank_samples.EXAMPLE_PDF, maps.parse(a_map(), "test"))
    assert (table.form, table.header_page, table.header_row, table.end_page, table.end_row) == ("pdf", 1, 6, 2, 19)
    assert table.titles == tuple(bank_samples.EXAMPLE_HEADER)  # Ref No./ over Cheque No. reads as one title
    assert [(page, row, text.split(" ")[0]) for page, row, text in table.skipped] == [
        (1, 8, "Opening"), (1, 27, "Balance"), (1, 28, "Made-up"), (2, 6, "Balance"),
    ]  # fmt: skip
    # page 2 prints the header again, so the bank's name, the title and the account above it are not read
    assert min(row for page, row, _ in table.rows if page == 2) == 7


def test_a_wrapped_description_reads_as_one_line_and_its_raw_row_keeps_the_line_break():
    rows, lines = read_lines(bank_samples.EXAMPLE_PDF)
    (raw,) = [row for row in rows if dict(row.cells)["Ref No./Cheque No."] == "NEFT0000000002"]
    assert dict(raw.cells)["Description"] == "Payout from Sample Broker (made\nup)"
    (line,) = [line for line in lines if line.raw_row_id == raw.id]
    assert (line.narration, line.reference) == (bank_samples.BROKER_OUT, "NEFT0000000002")


def test_without_its_skip_texts_the_map_refuses_the_opening_balance_at_its_page_and_line():
    with pytest.raises(RowError, match=r"statement\.pdf, page 1, line 8, column Txn Date: is empty"):
        read_lines(bank_samples.EXAMPLE_PDF, a_map(skip=None))


def test_a_page_that_does_not_print_the_header_goes_on_and_leaves_none_of_its_lines_unread():
    once = bank_samples.example_pdf(repeat_header=False)
    with pytest.raises(RowError, match=r"statement\.pdf, page 2, line 1, column Txn Date: is empty"):
        read_lines(once)
    more = a_map(skip=[*bank_samples.EXAMPLE_PDF_MAP["skip"], "Example Bank", "Statement of account", "Account number"])
    rows, lines = read_lines(once, more)
    assert values(lines) == values(csv_lines()) and {row.source.page for row in rows} == {1, 2}


def test_the_pdf_reader_carries_a_table_onto_a_page_without_its_header_only_when_asked():
    text = pdf.read(bank_samples.example_pdf(repeat_header=False))
    titles, wraps = bank_samples.EXAMPLE_HEADER, ["Description"]
    alone = pdf.table(text, titles, key="Txn Date", wraps=wraps)
    carried = pdf.table(text, titles, key="Txn Date", wraps=wraps, carry=True)
    assert alone.headers == carried.headers == ((1, 6),)
    assert {row.page for row in alone.rows} == {1} and {row.page for row in carried.rows} == {1, 2}


def test_a_csv_map_never_claims_a_pdf_and_a_pdf_map_never_claims_a_csv():
    by_csv = bank_map.MappedBankStatement(maps.parse(bank_samples.EXAMPLE_MAP, "test"))
    by_pdf = bank_map.MappedBankStatement(maps.parse(a_map(), "test"))
    assert by_csv.detect(bank_samples.EXAMPLE_PDF) is None and by_pdf.detect(bank_samples.EXAMPLE) is None
    assert 'a PDF map says "form": "pdf"' in by_csv.explain(bank_samples.EXAMPLE_PDF)
    assert "the map reads a PDF, and the file is not one" in by_pdf.explain(bank_samples.EXAMPLE)
    readers = [GrowwFundsLedger(), BankStatementTemplate(), by_csv, by_pdf]  # the same titles, and one reader each
    assert registry.detect(bank_samples.EXAMPLE_PDF, "statement.pdf", readers)[0] is by_pdf
    assert registry.detect(bank_samples.EXAMPLE, "download.csv", readers)[0] is by_csv


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"form": "xlsx"}, "form is 'xlsx': a PDF map says"),
        ({"form": None}, "wraps is for a PDF map"),
        ({"wraps": ["Narration"]}, "wraps names Narration, which is not in the header"),
        ({"wraps": ["Description", "Description"]}, "wraps names a column twice"),
        ({"wraps": bank_samples.EXAMPLE_HEADER}, "wraps names every column"),
        ({"wraps": "Description"}, "wraps lists the header titles"),
        ({"skip": "Page"}, "skip lists the texts that start the lines to pass over"),
        ({"skip": [" "]}, "skip lists the texts"),
        ({"skip": [f"Footer {n}" for n in range(21)]}, "skip lists the texts"),
    ],
)
def test_form_skip_and_wraps_are_checked(changes, said):
    with pytest.raises(CaseFileError, match=said):
        maps.parse(a_map(**changes), "test")


def test_each_kind_says_which_of_its_fields_may_wrap():
    assert bank_map.check(maps.parse(a_map(wraps=["Description", "Ref No./Cheque No."]), "test")) == ""
    assert bank_map.check(maps.parse(a_map(wraps=["Debit"]), "test")) == (
        "only the narration and the reference may wrap onto the lines below; debit may not"
    )
    broker = a_map(fsi_samples.BROKER_PDF_MAP, wraps=["Security", "ISIN"])
    said = "only the payer may wrap onto the lines below; isin may not"
    assert dividend_map.check(maps.parse(broker, "test")) == said


def test_maps_written_before_form_skip_and_wraps_keep_their_hashes():
    before = maps.parse(bank_samples.EXAMPLE_MAP, "test")
    assert before.sha256.startswith("942308d91d50") and "form" not in before.definition
    empty = a_map(bank_samples.EXAMPLE_MAP, form="", skip=[], wraps=[])
    assert maps.parse(empty, "test").sha256 == before.sha256
    after = maps.parse(a_map(), "test")
    assert after.sha256 != before.sha256 and after.definition["form"] == "pdf"
    fewer = a_map(skip=bank_samples.EXAMPLE_PDF_MAP["skip"][:3])  # a skip text is part of what the CA confirmed
    assert maps.parse(fewer, "test").sha256 != after.sha256


@pytest.mark.parametrize(
    ("blob", "said"),
    [
        (pdf_samples.LOCKED, "the PDF is password-protected"),
        (pdf_samples.SCANNED, "the PDF has no text, only pictures"),
        (pdf_samples.STATEMENT, "its header (Txn Date, Value Date, Description"),
    ],
)
def test_a_pdf_the_map_cannot_read_does_not_fit_and_says_why(blob, said):
    adapter = bank_map.MappedBankStatement(maps.parse(a_map(), "test"))
    assert adapter.detect(blob) is None and said in adapter.explain(blob)


def test_skip_texts_pass_over_rows_of_a_csv_too():
    lines = bank_samples.EXAMPLE.decode("utf-8").splitlines(keepends=True)
    at = lines.index(",".join(bank_samples.EXAMPLE_HEADER) + "\n") + 1
    blob = "".join([*lines[:at], ',,Opening Balance,,,,"1,20,000.00 Cr"\n', *lines[at:]]).encode("utf-8")
    with pytest.raises(RowError, match=r"row 8, column Txn Date: is empty"):
        read_lines(blob, bank_samples.EXAMPLE_MAP, "download.csv")
    raw = a_map(bank_samples.EXAMPLE_MAP, skip=["Opening Balance"])
    _, read = read_lines(blob, raw, "download.csv")
    assert values(read) == values(csv_lines())
    assert maps.locate(blob, maps.parse(raw, "test")).skipped == ((None, 8, "Opening Balance"),)


def read_dividends(blob: bytes, raw: dict, name: str):
    adapter = dividend_map.MappedDividends(maps.parse(raw, "test"))
    assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
    return adapter.map(adapter.parse(blob, adapter.statement_map.layout, document_id(blob), name), "x", name)


def test_a_brokers_dividend_report_in_pdf_reads_through_its_map_into_the_dividends_of_its_csv():
    from_pdf = read_dividends(fsi_samples.BROKER_PDF, fsi_samples.BROKER_PDF_MAP, "report.pdf")
    from_csv = read_dividends(fsi_samples.BROKER, fsi_samples.BROKER_MAP, "report.csv")

    def shown(dividends) -> list[tuple]:
        return [(d.pay_date, d.payer, d.isin, d.country, d.gross, d.tax_withheld) for d in dividends]

    assert shown(from_pdf) == shown(from_csv)
    assert [(d.source.page, d.source.row) for d in from_pdf] == [(1, 6), (1, 8), (1, 10)]
    assert [d.payer for d in from_pdf] == ["Example Software Inc", "Example Software Inc", "Sample Pharma plc"]
    assert dividend_map.summary(from_pdf).text[0].startswith("page 1 line 6   2025-09-15  40.00 USD, tax 10.00")


def test_arth_map_check_names_pages_lines_and_what_the_map_passed_over(tmp_path, capsys):
    statement, written = tmp_path / "statement.pdf", tmp_path / "map.json"
    statement.write_bytes(bank_samples.EXAMPLE_PDF)
    written.write_text(json.dumps(bank_samples.EXAMPLE_PDF_MAP), encoding="utf-8")
    assert cli.main(["map", "check", str(statement), str(written)]) == 0
    out = capsys.readouterr().out
    last_page, last, _ = maps.locate(bank_samples.EXAMPLE_PDF, maps.parse(a_map(), "test")).rows[-1]
    assert (
        f"statement.pdf: header at page 1, line 6; 24 lines, from page 1, line 9 to page {last_page}, line {last}; "
        "the table ends at page 2, line 19"
    ) in out
    assert "Passed over by the map's skip texts: page 1, line 8 (Opening Balance 1,20,000.00 Cr); page 1, line 27" in (
        out
    )
    assert "  page 1 line 9   2025-04-01  credit 85000.00" in out
    assert "every balance follows from the one before" in out


def test_the_titles_a_header_line_gives_alone_or_with_the_line_below():
    page = pdf.read(bank_samples.EXAMPLE_PDF).pages[0]
    line, below = (next(each for each in page.lines if each.number == number) for number in (6, 7))
    assert pdf.header_titles(line)[3] == "Ref No./"
    joined = ("Txn Date", "Value Date", "Description", "Ref No./ Cheque No.", "Debit", "Credit", "Balance")
    assert pdf.header_titles(line, below) == joined
    assert pdf.Columns.find(line, bank_samples.EXAMPLE_HEADER, below) is not None  # matched with spaces aside
