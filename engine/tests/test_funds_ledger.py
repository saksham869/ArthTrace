"""The funds ledger workflow: a broker's record of a client's money, read entry by entry with its page
and line, its running balance checked line by line (E3 where one breaks), and its totals.

The ledgers come from testpack/ledger_samples.py: made-up statements in the layout of Groww's
"Statement of accounts of funds", for a made-up client.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import CaseFileError, RowError, UnknownLayout
from arth_engine.export import formula_check
from arth_engine.kernel import pdf
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS, FUNDS_LEDGER
from arth_engine.packs.funds.adapters.groww_ledger import GrowwFundsLedger
from arth_engine.runner import run

import ledger_samples  # testpack is on the path (conftest.py)
import pdf_samples
import pdf_writer


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    yield
    pdf.forget()


def make_case(folder: Path, *ledgers: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for index, blob in enumerate(ledgers or (ledger_samples.LEDGER,)):
        names.append(f"ledger-{index + 1}.pdf")
        (folder / names[-1]).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(dict(ledger_samples.CASE, documents=names)), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), FUNDS_LEDGER, local_ports(folder))


def figures(result) -> dict:
    return result.computed.totals["ledger"]


def money(text: str) -> Decimal:
    return Decimal(text)


def test_every_entry_is_read_with_its_page_and_line_oldest_first(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    entries = sorted(result.records, key=lambda entry: entry.sequence)
    assert [entry.sequence for entry in entries] == list(range(1, 14))
    assert [(entry.source.page, entry.source.row) for entry in entries] == [(1, line) for line in range(30, 5, -2)]
    assert [entry.traded for entry in entries] == [entry.traded.isoformat() for entry in ledger_samples.ENTRIES]
    kinds = [entry.kind for entry in entries]
    assert [kinds.count(kind) for kind in ("deposit", "withdrawal", "settlement", "other")] == [2, 3, 8, 0]
    assert {entry.period for entry in entries} == {("2025-04-01", "2026-03-31")}
    for entry, made in zip(entries, ledger_samples.ENTRIES):
        assert (entry.code, entry.reference, entry.voucher) == (made.code, made.bill, made.voucher)
        assert (entry.credit.amount, entry.debit.amount) == (made.credit, made.debit)
    assert entries[1].exchange == entries[1].settlement_number == entries[1].narration == ""  # N/A on the statement


def test_a_wrapped_value_keeps_its_line_break_in_the_raw_row_and_joins_in_the_record(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    withdrawal = next(entry for entry in result.records if entry.traded == "2025-12-11")
    raw = {row.id: row for row in result.raw_rows}[withdrawal.raw_row_id]
    first, rest = raw.cell("Bill Cheque No.").split("\n")
    assert first.endswith("-") and first + rest == withdrawal.reference and withdrawal.reference.startswith("PAYMENT|")
    assert raw.cell("Voucher No.").replace("\n", "") == withdrawal.voucher and "\n" in raw.cell("Voucher No.")
    assert raw.cell("Debit(Rs.)") == "12000" and withdrawal.debit.amount == Decimal("12000.00")


def test_the_client_details_above_the_table_are_never_read(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    kept = json.dumps([row.to_canonical() for row in result.raw_rows] + [entry.to_canonical() for entry in result.records],
                      default=str)  # fmt: skip
    for detail in ("ABCDE1234F", "Sample Client", "1234567890", "SAMPLE0000000001"):
        assert detail not in kept
    title = next(row for row in result.raw_rows if row.cells[0][0] == "Statement")
    assert (title.source.page, title.source.row) == (1, 1)


def test_the_totals_follow_from_the_entries(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    totals = figures(result)
    by_kind = totals["by_kind"]
    assert totals["opening_balance"] == money("2500.00") and totals["closing_balance"] == money("6749.50")
    assert (by_kind["deposit"]["count"], by_kind["deposit"]["net"]) == (2, money("40000.00"))
    assert (by_kind["withdrawal"]["count"], by_kind["withdrawal"]["net"]) == (3, money("-37000.00"))
    settled = {"count": 8, "credits": money("47873.10"), "debits": money("46623.60"), "net": money("1249.50")}
    assert by_kind["settlement"] == settled
    assert by_kind["other"]["count"] == 0 and totals["other_codes"] == []
    assert totals["difference"] == 0 and totals["entries"] == 13
    assert totals["dates"] == {"first": "2025-04-03", "last": "2026-03-16"}
    assert result.findings == ()
    assert dict(result.stages)["compute"] == (
        "13 entries (2 deposit, 3 withdrawal, 8 settlement, 0 other); the balances add up"
    )
    assert [rule["id"] for rule in result.manifest["rules"]] == ["LEDGER-TOTALS"]
    assert not result.manifest["rules"][0]["ca_confirmed"]


def test_a_balance_that_does_not_follow_from_the_one_before_raises_e3_where_it_breaks(tmp_path):
    result = run_case(make_case(tmp_path / "case", ledger_samples.BROKEN))
    (finding,) = result.findings
    assert (finding.code, finding.severity, finding.check_id) == ("E3", "high", "LEDGER-BALANCE")
    assert [finding.detail[key] for key in ("expected", "printed", "difference")] == ["7948.60", "7903.60", "-45.00"]
    assert [(line["page"], line["row"], line["role"]) for line in finding.detail["lines"]] == [
        (1, 22, "the balance before"),
        (1, 20, "the entry"),
    ]
    totals = figures(result)
    assert totals["difference"] == money("-45.00")
    assert totals["by_kind"]["settlement"]["net"] == money("1294.50")  # the changed debit counts as printed
    assert result.excluded_record_ids == frozenset()  # nothing is set aside


def test_a_ledger_over_two_pages_gives_the_same_entries_and_totals(tmp_path):
    one = run_case(make_case(tmp_path / "one"))
    two = run_case(make_case(tmp_path / "two", ledger_samples.TWO_PAGES))
    facts = lambda result: sorted(  # noqa: E731
        (e.sequence, e.traded, e.code, e.reference, e.voucher, e.credit, e.debit, e.balance) for e in result.records
    )
    assert facts(one) == facts(two)
    assert figures(one) == figures(two)
    assert sorted({entry.source.page for entry in two.records}) == [1, 2]


def test_a_type_of_entry_not_seen_yet_is_kept_as_other_with_its_code(tmp_path):
    charge = ledger_samples.Entry(
        date(2025, 10, 1), date(2025, 10, 1), "N/A", "SAMPLE_CHARGE", "N/A", "", "JV", "JVS0000000000000000000001",
        Decimal("0"), Decimal("23.60"),
    )  # fmt: skip
    entries = ledger_samples.ENTRIES[:10] + (charge,) + ledger_samples.ENTRIES[10:]
    result = run_case(make_case(tmp_path / "case", ledger_samples.build(ledger_samples.printed(entries))))
    totals = figures(result)
    assert totals["other_codes"] == ["SAMPLE_CHARGE"]
    other = {"count": 1, "credits": money("0.00"), "debits": money("23.60"), "net": money("-23.60")}
    assert totals["by_kind"]["other"] == other
    assert totals["closing_balance"] == money("6725.90") and totals["difference"] == 0
    assert result.findings == ()


@pytest.mark.parametrize(
    ("change", "where", "said"),
    [
        ((b"(12000) Tj", b"(12,000) Tj"), (1, 8, "Debit(Rs.)"), "not an amount"),
        ((b"(11/12/2025) Tj", b"(31/11/2025) Tj"), (1, 8, "Transaction Date"), "not a real date"),
        ((b"(GROWW_WITHDRAW) Tj", b"(Groww withdraw) Tj"), (1, 8, "Segment Type"), "not a segment type"),
    ],
)
def test_a_value_that_does_not_read_as_its_column_is_refused_at_its_line(tmp_path, change, where, said):
    content = ledger_samples.pages(ledger_samples.printed())
    assert content[0].count(change[0]) >= 1
    content[0] = content[0].replace(change[0], change[1], 1)
    blob = pdf_writer.build(content, size=ledger_samples.SIZE)
    with pytest.raises(RowError, match=said) as refused:
        run_case(make_case(tmp_path / "case", blob))
    assert (refused.value.page, refused.value.row, refused.value.column) == where


def test_a_line_in_the_table_that_is_not_an_entry_is_refused_rather_than_joined_to_one(tmp_path):
    content = ledger_samples.pages(ledger_samples.printed())
    content[0] += pdf_writer.text("F1", 8, 1280, 150, "99.00")  # under Credit(Rs.), with no date
    blob = pdf_writer.build(content, size=ledger_samples.SIZE)
    with pytest.raises(RowError, match="neither an entry nor the wrapped end of one") as refused:
        run_case(make_case(tmp_path / "case", blob))
    assert (refused.value.page, refused.value.row, refused.value.column) == (1, 32, "Transaction Date")


def test_an_entry_on_a_page_without_the_header_is_refused_not_lost(tmp_path):
    blob = pdf_writer.build(
        ledger_samples.pages(ledger_samples.printed(), first_page=7, repeat_header=False), size=ledger_samples.SIZE
    )
    with pytest.raises(RowError, match="where the table's header is not") as refused:
        run_case(make_case(tmp_path / "case", blob))
    assert (refused.value.page, refused.value.row) == (2, 2)


def test_a_statement_with_no_entries_is_refused(tmp_path):
    with pytest.raises(RowError, match="lists no entries"):
        run_case(make_case(tmp_path / "case", ledger_samples.build([])))


def test_one_statement_per_case(tmp_path):
    with pytest.raises(CaseFileError, match="one statement per case, and this case has 2"):
        run_case(make_case(tmp_path / "case", ledger_samples.LEDGER, ledger_samples.TWO_PAGES))


def test_each_adapter_claims_only_its_own_layout():
    ledger = GrowwFundsLedger()
    assert ledger.detect(ledger_samples.LEDGER) == "groww.funds_ledger_pdf/v1"
    assert ledger.detect(pdf_samples.STATEMENT) is None and ledger.detect(b"date,amount\n") is None
    assert "Statement of accounts of funds" in ledger.explain(pdf_samples.STATEMENT)
    assert all(adapter.detect(ledger_samples.LEDGER) is None for adapter in FSI_DIVIDENDS.adapters)


def test_a_dividend_statement_is_refused_by_the_ledger_workflow(tmp_path):
    with pytest.raises(UnknownLayout, match="funds_ledger_pdf"):
        run_case(make_case(tmp_path / "case", pdf_samples.STATEMENT))


def test_the_same_ledger_gives_the_same_run(tmp_path):
    first = run_case(make_case(tmp_path / "a"))
    pdf.forget()
    again = run_case(make_case(tmp_path / "b"))
    assert first.manifest_sha256 == again.manifest_sha256
    broken = run_case(make_case(tmp_path / "c", ledger_samples.BROKEN))
    assert broken.manifest_sha256 != first.manifest_sha256


def test_the_files_and_the_working_paper(tmp_path):
    folder = make_case(tmp_path / "case", ledger_samples.BROKEN)
    case = load_case(folder)
    result = run(case, FUNDS_LEDGER, local_ports(folder))
    out = tmp_path / "out"
    checked = write_all(result, case, out)
    stored = json.loads((out / "ledger.json").read_text(encoding="utf-8"))
    assert stored["totals"]["ledger"]["difference"] == "-45.00"
    broken = next(line for line in stored["entries"] if line["sequence"] == 6)
    assert (broken["balance"], broken["expected_balance"]) == ("7903.60", "7948.60")
    assert len((out / "ledger_entries.jsonl").read_text(encoding="utf-8").splitlines()) == 13
    book = load_workbook(out / "working_paper.xlsx")
    assert book.sheetnames == ["Cover", "Summary", "Entries", "Exceptions", "Sources"]
    entries = book["Entries"]
    assert entries["P7"].value == "=O6+M7-N7" and entries["Q7"].value == "=O7-P7"
    assert entries["S7"].value == 1 and entries["T7"].value == 20  # page and line of the broken entry
    summary = book["Summary"]
    assert summary["E2"].value == "=Entries!O2-Entries!M2+Entries!N2"
    assert summary["C5"].value == '=SUMIFS(Entries!$M$2:$M$14,Entries!$E$2:$E$14,"settlement")'
    assert summary["E8"].value == "=E7-E2-SUM(E3:E6)"
    exceptions = book["Exceptions"]
    assert exceptions["A2"].value == "E3" and "page 1, line 20 (the entry)" in exceptions["D2"].value
    cover = {row[0]: row[1] for row in book["Cover"].iter_rows(values_only=True) if row and row[0]}
    assert cover["Statement period"].startswith("01 Apr 2025 to 31 Mar 2026")
    assert "Settlement bills are cash, not profit" in cover["Status"] and "1 exception(s)" in cover["Status"]
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])
    assert checked.checked == 13 + 1 + 12 + 1 + 1  # each entry's difference, opening, 4 kinds x 3, closing, difference


def test_the_command_line_prints_the_ledger_and_walks_an_entry_to_its_line(tmp_path, capsys):
    folder = make_case(tmp_path / "case", ledger_samples.BROKEN)
    out = tmp_path / "out"
    assert cli.main(["run", str(folder), "--pack", "funds_ledger", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Ledger entries: 13, each tied to its source row" in printed
    assert "E3 high" in printed and "page 1, line 20 (the entry)" in printed
    assert "Settlement bills     8 entries, ₹1,294.50 net (cash, not profit)" in printed
    assert "The balances do NOT add up: they differ by -₹45.00" in printed
    entry = json.loads((out / "findings.json").read_text(encoding="utf-8"))[0]["record_ids"][1]
    assert cli.main(["show", str(out), entry[:12]]) == 0
    shown = capsys.readouterr().out
    assert shown.startswith("Ledger entry ") and "Source: ledger-1.pdf, page 1, line 20" in shown
    assert cli.main(["verify", str(folder), str(out)]) == 0


def test_the_sample_ledger_and_its_wraps_match_the_layout():
    first, rest = ledger_samples.wrap(ledger_samples.ENTRIES[4].bill)
    assert first.endswith("-") and rest and "|" in first
    assert ledger_samples.wrap("1000000001_2025001M") == ("1000000001_2025001M", "")
    assert replace(ledger_samples.ENTRIES[0], credit=Decimal("1")).credit == 1
