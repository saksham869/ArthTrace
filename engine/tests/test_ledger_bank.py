"""A funds ledger against the bank statement: the kernel's matching stage on two real kinds of record.

Each deposit pairs with a bank debit and each withdrawal with a bank credit, of the same amount,
within three days (MATCH-LEDGER-BANK). E15 is a deposit or withdrawal with no bank line, E16 one that
could pair more than one way. The files come from testpack/ledger_samples.py and bank_samples.py:
a made-up ledger in Groww's layout and a made-up bank statement in ArthTrace's template, as a CSV
file and as an Excel workbook.
"""
from __future__ import annotations

import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import AmbiguousLayout, CaseFileError, MissingInput, RowError, UnknownLayout
from arth_engine.export import formula_check
from arth_engine.kernel import maps, pdf, xlsx
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import FUNDS_LEDGER, LEDGER_BANK
from arth_engine.packs.banking.adapters.bank_statement import XLSX_LAYOUT, BankStatementTemplate
from arth_engine.packs.banking.model import BankLine
from arth_engine.runner import run

import bank_samples  # testpack is on the path (conftest.py)
import ledger_samples
import xlsx_writer


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    xlsx.forget()
    yield
    pdf.forget()
    xlsx.forget()


def make_case(folder: Path, *banks: bytes, ledger: bytes | None = ledger_samples.LEDGER) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    if ledger is not None:
        (folder / "ledger.pdf").write_bytes(ledger)
        names.append("ledger.pdf")
    for index, blob in enumerate(banks or (bank_samples.BANK,)):
        names.append(f"bank-{index + 1}.{'xlsx' if blob[:2] == b'PK' else 'xls' if xlsx.is_ole(blob) else 'csv'}")
        (folder / names[-1]).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(dict(bank_samples.CASE, documents=names)), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), LEDGER_BANK, local_ports(folder))


def money(text: str) -> Decimal:
    return Decimal(text)


def bank_lines(result) -> list[tuple]:
    """Every bank line's values and row, whichever file form it came from, in the file's order."""
    lines = sorted(
        (record for record in result.records if isinstance(record, BankLine)),
        key=lambda line: (line.source.page or 0, line.source.row),
    )
    return [(line.source.row, line.posted, line.value_date, line.narration, line.reference, line.debit, line.credit,
             line.balance) for line in lines]  # fmt: skip


def moved(day: str, to: str, lines=bank_samples.LINES) -> tuple:
    """The bank lines with the line dated day moved to another date, in date order."""
    changed = [(to if line[0] == day and "Sample Broker" in line[1] else line[0], *line[1:]) for line in lines]
    return tuple(sorted(changed, key=lambda line: line[0]))


def test_every_deposit_and_withdrawal_pairs_with_its_bank_line(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    recon = result.computed.totals["recon"]
    assert result.findings == ()
    assert (recon["deposits"]["matched"]["count"], recon["deposits"]["matched"]["amount"]) == (2, money("40000.00"))
    assert (recon["withdrawals"]["matched"]["count"], recon["withdrawals"]["matched"]["amount"]) == (3, money("37000.00"))
    assert recon["bank"]["lines"] == 24 and recon["bank"]["matched"]["count"] == 5
    assert recon["bank"]["not matched"]["count"] == 19 and recon["links"] == 5
    matched = result.matched
    pairs = sorted(
        (entry.traded, [line.posted for line in matched.bank if matched.link_of(line.id) == matched.link_of(entry.id)])
        for entry in matched.movements
    )
    assert pairs == [
        ("2025-04-07", ["2025-04-07"]), ("2025-05-02", ["2025-05-03"]), ("2025-08-01", ["2025-08-01"]),
        ("2025-09-23", ["2025-09-24"]), ("2025-12-11", ["2025-12-12"]),
    ]  # fmt: skip
    assert all(entry.kind in ("deposit", "withdrawal") for entry in matched.movements)  # settlement bills are not matched
    stages = dict(result.stages)
    assert stages["match"] == (
        "5 of 5 deposits and withdrawals matched to bank lines within 3 days; 0 with no bank line; 0 ambiguous"
    )
    groups = result.manifest["records"]
    assert (groups["links"]["count"], groups["ambiguities"]["count"], groups["unmatched"]["count"]) == (5, 0, 19)
    assert [rule["id"] for rule in result.manifest["rules"]] == ["LEDGER-BANK-TOTALS", "MATCH-LEDGER-BANK"]


def test_a_missing_payout_and_an_ambiguous_deposit_are_exceptions_for_the_ca(tmp_path):
    result = run_case(make_case(tmp_path / "case", bank_samples.PROBLEMS))
    by_code = {finding.code: finding for finding in result.findings}
    assert sorted(by_code) == ["E15", "E16"]
    missing, ambiguous = by_code["E15"], by_code["E16"]
    assert (missing.severity, missing.detail["amount"], missing.detail["date"]) == ("high", "20000.00", "2025-09-23")
    assert [(line["page"], line["row"], line["role"]) for line in missing.detail["lines"]] == [(1, 12, "the ledger entry")]
    assert ambiguous.severity == "medium"
    assert [(line["page"], line["row"], line["role"]) for line in ambiguous.detail["lines"]] == [
        (1, 18, "a ledger entry"), (None, 14, "a bank line"), (None, 15, "a bank line"),
    ]  # fmt: skip
    recon = result.computed.totals["recon"]
    assert recon["withdrawals"]["missing from the bank"] == {"count": 1, "amount": money("20000.00")}
    assert recon["deposits"]["ambiguous"] == {"count": 1, "amount": money("15000.00")}
    assert recon["bank"]["ambiguous"] == {"count": 2, "credits": money("0.00"), "debits": money("30000.00")}
    assert result.excluded_record_ids == frozenset()  # matching sets nothing aside


def test_a_bank_line_more_than_three_days_away_does_not_pair(tmp_path):
    late = bank_samples.statement(moved("2025-12-12", "2025-12-15"))  # 4 days after the withdrawal of 11 Dec
    result = run_case(make_case(tmp_path / "case", late))
    assert [(finding.code, finding.detail["date"]) for finding in result.findings] == [("E15", "2025-12-11")]
    ok = bank_samples.statement(moved("2025-12-12", "2025-12-14"))  # 3 days after: still pairs
    assert run_case(make_case(tmp_path / "ok", ok)).findings == ()


def test_a_payout_split_in_two_bank_credits_pairs_with_both(tmp_path):
    lines = list(bank_samples.LINES)
    at = next(i for i, line in enumerate(lines) if line[0] == "2025-05-03")
    lines[at : at + 1] = [("2025-05-03", bank_samples.BROKER_OUT, "NEFT1", "0", "3000.00"),
                          ("2025-05-03", bank_samples.BROKER_OUT, "NEFT2", "0", "2000.00")]  # fmt: skip
    result = run_case(make_case(tmp_path / "case", bank_samples.statement(tuple(lines))))
    assert result.findings == ()
    split = [link for link in result.matched.result.links if link.kind == "one_to_many"]
    assert len(split) == 1 and split[0].left_total == split[0].right_total == money("5000.00")
    assert len(split[0].right) == 2


def test_money_through_two_bank_accounts_matches_across_both_statements(tmp_path):
    first = tuple(line for line in bank_samples.LINES if line[0] < "2025-09-01")
    second = tuple(line for line in bank_samples.LINES if line[0] >= "2025-09-01")
    result = run_case(make_case(tmp_path / "case", bank_samples.statement(first), bank_samples.statement(second)))
    assert result.findings == () and result.computed.totals["recon"]["links"] == 5


def test_a_bank_balance_that_does_not_follow_raises_e3_at_its_row(tmp_path):
    text = bank_samples.BANK.decode().replace("2350.40,0,202649.60", "2350.40,0,202694.60")
    result = run_case(make_case(tmp_path / "case", text.encode()))
    codes = sorted((finding.code, finding.check_id) for finding in result.findings)
    assert codes == [("E3", "BANK-BALANCE"), ("E3", "BANK-BALANCE")]  # the wrong line, and the next one
    first = next(finding for finding in result.findings if finding.detail["difference"] == "45.00")
    assert [(line["page"], line["row"], line["role"]) for line in first.detail["lines"]] == [
        (None, 2, "the balance before"), (None, 3, "the line"),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("change", "column", "said"),
    [
        (("2025-04-03,2025-04-03", "2025-04-31,2025-04-03"), "date", "not a real date"),
        (("INR,2350.40,0,", "INR,2350.40,5,"), "credit", "not both"),
        (("INR,2350.40,0,", "INR,\"2,350.40\",0,"), "debit", "not a plain decimal"),
        (("INR,2350.40,0,", "INR,-2350.40,0,"), "debit", "below zero"),
    ],
)
def test_a_bank_line_that_does_not_read_is_refused_at_its_row(tmp_path, change, column, said):
    text = bank_samples.BANK.decode().replace(*change, 1)
    with pytest.raises(RowError, match=said) as refused:
        run_case(make_case(tmp_path / "case", text.encode()))
    assert (refused.value.page, refused.value.row, refused.value.column) == (None, 3, column)


def test_the_bank_template_is_recognised_by_its_columns_only():
    adapter = BankStatementTemplate()
    assert adapter.detect(bank_samples.BANK) == "arthtrace.bank_statement_csv/v1"
    assert adapter.detect(b"date,narration,amount\n2025-04-01,x,1\n") is None
    assert "missing columns: value_date, reference, currency, debit, credit, balance" in adapter.explain(b"date,narration\n")
    assert adapter.detect(ledger_samples.LEDGER) is None


def test_a_statement_kept_in_excel_gives_the_same_lines_matches_and_totals_as_its_csv(tmp_path):
    from_csv = run_case(make_case(tmp_path / "csv"))
    from_book = run_case(make_case(tmp_path / "xlsx", bank_samples.WORKBOOK))
    assert bank_lines(from_book) == bank_lines(from_csv)
    assert from_book.computed.totals == from_csv.computed.totals and from_book.findings == ()
    assert {document.name: document.layout for document in from_book.documents}["bank-1.xlsx"] == XLSX_LAYOUT
    raw = next(row for row in from_book.raw_rows if row.kind == "bank.statement" and row.source.row == 3)
    # The cells as they hold them: the CSV writes 2350.40, 0 and 202649.60.
    assert (raw.cell("debit"), raw.cell("credit"), raw.cell("balance")) == ("2350.4", "", "202649.6")
    problems = run_case(make_case(tmp_path / "problems", bank_samples.workbook(bank_samples.problems())))
    ambiguous = next(finding for finding in problems.findings if finding.code == "E16")
    assert sorted(finding.code for finding in problems.findings) == ["E15", "E16"]
    assert [(line["page"], line["row"]) for line in ambiguous.detail["lines"]] == [(1, 18), (None, 14), (None, 15)]


def test_a_workbook_cell_that_does_not_read_is_refused_at_its_row_and_column(tmp_path):
    header = bank_samples.HEADER.split(",")
    typed = xlsx_writer.workbook([header, ["2025-04-01", "", "Salary", None, "INR", None, 85000, 205000],
                                  ["01/04/2025", "", "Rent", None, "INR", 18000, None, 187000]])  # fmt: skip
    with pytest.raises(RowError, match="'01/04/2025' is not a YYYY-MM-DD date") as refused:
        run_case(make_case(tmp_path / "case", typed))
    assert (refused.value.document, refused.value.row, refused.value.column) == ("bank-1.xlsx", 3, "date")


def test_the_holder_columns_read_the_same_from_a_workbook(tmp_path):
    from_csv = run_case(make_case(tmp_path / "csv", bank_samples.NAMED))
    from_book = run_case(make_case(tmp_path / "xlsx", bank_samples.workbook(bank_samples.LINES, holder=bank_samples.HOLDER)))
    assert from_book.holders["verdict"] == from_csv.holders["verdict"]
    marks = [[(mark["label"], mark["row"]) for mark in item["marks"]] for item in from_book.holders["documents"]]
    assert [(label, row) for label, row in sum(marks, []) if label.startswith("account")] == [
        ("account_holder", 2), ("account_number", 2),
    ]  # fmt: skip


def test_the_template_in_a_workbook_is_recognised_by_its_columns_only():
    adapter = BankStatementTemplate()
    assert adapter.detect(bank_samples.WORKBOOK) == XLSX_LAYOUT
    other = xlsx_writer.workbook([["date", "narration", "amount"], ["2025-04-01", "x", 1]])
    assert adapter.detect(other) is None
    assert adapter.explain(other).startswith(f"layout {XLSX_LAYOUT}; missing columns: value_date, reference")
    assert "the file is damaged, or is not an Excel 97-2003 workbook" in adapter.explain(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(512))


def test_the_statement_kept_as_an_xls_workbook_pairs_like_the_csv(tmp_path):
    xls = run_case(make_case(tmp_path / "xls", bank_samples.WORKBOOK_XLS))
    assert bank_lines(xls) == bank_lines(run_case(make_case(tmp_path / "csv")))
    assert [document.layout for document in xls.documents if document.name.startswith("bank")] == [
        "arthtrace.bank_statement_xls/v1",
    ]


def test_a_banks_own_xls_download_reads_by_the_same_map(tmp_path):
    template = run_case(make_case(tmp_path / "template"))
    mapped = run_case(mapped_case(tmp_path / "mapped", bank_samples.EXAMPLE_XLS, name="example-bank.xls"))
    assert without_rows(mapped) == without_rows(template) and mapped.findings == ()


def test_a_banks_web_page_download_reads_by_the_same_map(tmp_path):
    template = run_case(make_case(tmp_path / "template"))
    mapped = run_case(mapped_case(tmp_path / "mapped", bank_samples.EXAMPLE_WEB, name="example-bank-web.xls"))
    assert without_rows(mapped) == without_rows(template) and mapped.findings == ()
    assert {document.name: document.layout for document in mapped.documents}["example-bank-web.xls"] == (
        "map:example-bank-savings/v1"
    )


def test_a_banks_pdf_statement_read_by_its_map_pairs_like_the_template(tmp_path):
    template = run_case(make_case(tmp_path / "template"))
    both = (bank_samples.EXAMPLE_MAP, bank_samples.EXAMPLE_PDF_MAP)  # the same titles: only the PDF map reads a PDF
    mapped = run_case(mapped_case(tmp_path / "mapped", bank_samples.EXAMPLE_PDF, *both, name="example-bank.pdf"))
    assert without_rows(mapped) == without_rows(template)
    assert mapped.computed.totals == template.computed.totals and mapped.findings == ()
    layouts = {document.name: document.layout for document in mapped.documents}
    assert layouts["example-bank.pdf"] == "map:example-bank-savings-pdf/v1"
    assert [entry["id"] for entry in mapped.manifest["maps"]] == ["example-bank-savings-pdf"]
    assert {line.source.page for line in mapped.records if isinstance(line, BankLine)} == {1, 2}


def test_a_workbook_libreoffice_saves_from_the_csv_reads_as_the_csv(tmp_path):
    """A second writer of real workbooks: LibreOffice opens the CSV, types each cell as a person's
    spreadsheet would (ISO dates become date cells, amounts numbers) and saves .xlsx."""
    soffice = formula_check.find_libreoffice()
    if soffice is None:
        pytest.skip("LibreOffice is not installed")
    source, out = tmp_path / "bank.csv", tmp_path / "saved"
    source.write_bytes(bank_samples.BANK)
    command = [soffice, "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'profile').as_uri()}",
               "--infilter=CSV:44,34,76,1", "--convert-to", "xlsx", "--outdir", str(out), str(source)]  # fmt: skip
    subprocess.run(command, capture_output=True, timeout=180, check=False)
    saved = (out / "bank.xlsx").read_bytes()
    assert xlsx.read(saved).sheets[0].rows[1].cells[0] == "2025-04-01"  # a date cell, not text
    assert bank_lines(run_case(make_case(tmp_path / "case", saved))) == bank_lines(run_case(make_case(tmp_path / "csv")))


def test_both_statements_are_needed_and_one_ledger_per_case(tmp_path):
    with pytest.raises(MissingInput, match="bank.statement"):
        run_case(_ledger_only(tmp_path))
    folder = make_case(tmp_path / "two")
    (folder / "ledger-2.pdf").write_bytes(ledger_samples.TWO_PAGES)
    case = json.loads((folder / "case.json").read_text())
    (folder / "case.json").write_text(json.dumps(dict(case, documents=case["documents"] + ["ledger-2.pdf"])))
    with pytest.raises(CaseFileError, match="one funds ledger per case, and this case has 2"):
        run_case(folder)


def _ledger_only(tmp_path: Path) -> Path:
    folder = tmp_path / "ledger-only"
    folder.mkdir()
    (folder / "ledger.pdf").write_bytes(ledger_samples.LEDGER)
    (folder / "case.json").write_text(json.dumps(dict(bank_samples.CASE, documents=["ledger.pdf"])), encoding="utf-8")
    return folder


def test_the_same_files_give_the_same_run_and_a_decision_changes_no_figure(tmp_path):
    first = run_case(make_case(tmp_path / "a", bank_samples.PROBLEMS))
    pdf.forget()
    again = run_case(make_case(tmp_path / "b", bank_samples.PROBLEMS))
    assert first.manifest_sha256 == again.manifest_sha256
    folder = make_case(tmp_path / "c", bank_samples.PROBLEMS)
    case = json.loads((folder / "case.json").read_text())
    decisions = [{"exception_id": finding.id, "decision": "rejected", "note": "", "reviewer_ref": "CA-1"}
                 for finding in first.findings]  # fmt: skip
    (folder / "case.json").write_text(json.dumps(dict(case, decisions=decisions)))
    decided = run_case(folder)
    assert decided.manifest_sha256 != first.manifest_sha256
    assert decided.manifest["computed"] == first.manifest["computed"]


def test_a_workflow_without_a_match_step_logs_its_note(tmp_path):
    folder = tmp_path / "ledger"
    folder.mkdir()
    (folder / "ledger.pdf").write_bytes(ledger_samples.LEDGER)
    (folder / "case.json").write_text(json.dumps(dict(ledger_samples.CASE, documents=["ledger.pdf"])), encoding="utf-8")
    result = run(load_case(folder), FUNDS_LEDGER, local_ports(folder))
    assert dict(result.stages)["match"] == FUNDS_LEDGER.match_note and result.matched is None
    assert "links" not in result.manifest["records"]


def test_the_files_and_the_working_paper(tmp_path):
    folder = make_case(tmp_path / "case", bank_samples.PROBLEMS)
    case = load_case(folder)
    result = run(case, LEDGER_BANK, local_ports(folder))
    out = tmp_path / "out"
    checked = write_all(result, case, out)
    stored = json.loads((out / "recon.json").read_text(encoding="utf-8"))
    assert [line["status"] for line in stored["ledger"]] == [
        "matched", "matched", "ambiguous", "missing from the bank", "matched",
    ]  # fmt: skip
    assert len(stored["links"]) == 3 and len(stored["ambiguities"]) == 1
    assert len((out / "statement_lines.jsonl").read_text(encoding="utf-8").splitlines()) == 13 + 24
    book = load_workbook(out / "working_paper.xlsx")
    assert book.sheetnames == ["Cover", "Summary", "Ledger", "Bank", "Matches", "Exceptions", "Sources"]
    summary = {row[0]: row for row in book["Summary"].iter_rows(values_only=True) if row and row[0]}
    assert summary["  withdrawals with no bank line (E15)"][2] == (
        '=SUMIFS(Ledger!$E$2:$E$6,Ledger!$D$2:$D$6,"withdrawal",Ledger!$F$2:$F$6,"missing from the bank")'
    )
    assert book["Matches"]["G2"].value == "=F2-D2"
    exceptions = [row for row in book["Exceptions"].iter_rows(min_row=2, values_only=True)]
    assert sorted(row[0] for row in exceptions) == ["E15", "E16"]
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])


def test_the_command_line_prints_the_reconciliation(tmp_path, capsys):
    folder = make_case(tmp_path / "case", bank_samples.PROBLEMS)
    out = tmp_path / "out"
    assert cli.main(["run", str(folder), "--pack", "ledger_bank", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Statement lines: 37, each tied to its source row" in printed
    assert "E15 high" in printed and "ledger.pdf page 1, line 12 (the ledger entry)" in printed
    assert "bank-1.csv row 14 (a bank line)" in printed
    assert "Withdrawals    3 for ₹37,000.00: 2 matched, 1 with no bank line (₹20,000.00)" in printed
    assert cli.main(["verify", str(folder), str(out)]) == 0


def mapped_case(folder: Path, bank: bytes = bank_samples.EXAMPLE, *raws: dict, name: str = "example-bank.csv") -> Path:
    """The ledger with a bank's own download, and the case's maps as files beside them."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ledger.pdf").write_bytes(ledger_samples.LEDGER)
    (folder / name).write_bytes(bank)
    listed = []
    for index, raw in enumerate(raws or (bank_samples.EXAMPLE_MAP,)):
        listed.append(f"map-{index + 1}.json")
        (folder / listed[-1]).write_text(json.dumps(raw), encoding="utf-8")
    case = dict(bank_samples.CASE, documents=["ledger.pdf", name], maps=listed)
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return folder


def without_rows(result) -> list[tuple]:
    return [line[1:] for line in bank_lines(result)]


def test_a_banks_own_download_read_by_a_cas_map_pairs_like_the_template(tmp_path):
    template = run_case(make_case(tmp_path / "template"))
    mapped = run_case(mapped_case(tmp_path / "mapped"))
    assert without_rows(mapped) == without_rows(template)
    assert mapped.computed.totals == template.computed.totals and mapped.findings == ()
    layouts = {document.name: document.layout for document in mapped.documents}
    assert layouts["example-bank.csv"] == "map:example-bank-savings/v1"
    (entry,) = mapped.manifest["maps"]
    assert (entry["id"], entry["version"], entry["confirmed_by"], entry["confirmed_on"]) == (
        "example-bank-savings", 1, "CA-01", "2026-12-23",
    )  # fmt: skip
    assert entry["sha256"] == maps.parse(bank_samples.EXAMPLE_MAP, "test").sha256
    assert template.manifest["maps"] == [] and [item.id for item in mapped.maps] == ["example-bank-savings"]
    assert dict(mapped.stages)["parse"].endswith("; 1 map(s) read their layouts")
    workbook = run_case(mapped_case(tmp_path / "workbook", bank_samples.EXAMPLE_WORKBOOK, name="example-bank.xlsx"))
    assert without_rows(workbook) == without_rows(template)


def test_the_working_paper_names_the_map_that_read_the_bank_statement(tmp_path):
    folder = mapped_case(tmp_path / "case")
    case = load_case(folder)
    result = run(case, LEDGER_BANK, local_ports(folder))
    checked = write_all(result, case, tmp_path / "out")
    sources = [row for row in load_workbook(tmp_path / "out" / "working_paper.xlsx")["Sources"].iter_rows(values_only=True)]
    (row,) = [row for row in sources if row[0] == "example-bank-savings v1"]
    assert row[1:] == (result.maps[0].sha256, "Example Bank (made up): savings account download", "CA-01 on 2026-12-23")
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])


def test_without_its_map_a_banks_download_is_refused_not_guessed(tmp_path):
    folder = mapped_case(tmp_path / "case")
    case = json.loads((folder / "case.json").read_text())
    (folder / "case.json").write_text(json.dumps(dict(case, maps=[])))
    with pytest.raises(UnknownLayout, match="example-bank.csv: unknown layout") as refused:
        run_case(folder)
    assert any("missing columns: date, value_date" in reason for reason in refused.value.reasons)


def test_a_new_version_of_the_map_gives_a_new_run_with_the_same_figures(tmp_path):
    first = run_case(mapped_case(tmp_path / "v1"))
    second = run_case(mapped_case(tmp_path / "v2", bank_samples.EXAMPLE, dict(bank_samples.EXAMPLE_MAP, version=2)))
    assert second.manifest_sha256 != first.manifest_sha256
    assert second.computed.totals == first.computed.totals
    assert second.documents[1].layout == "map:example-bank-savings/v2"
    confirmed_again = dict(bank_samples.EXAMPLE_MAP, confirmed_by="CA-02")  # the same map, confirmed by another CA
    third = run_case(mapped_case(tmp_path / "again", bank_samples.EXAMPLE, confirmed_again))
    assert third.maps[0].sha256 == first.maps[0].sha256 and third.manifest_sha256 != first.manifest_sha256


@pytest.mark.parametrize(
    ("raws", "error", "said"),
    [
        ((bank_samples.EXAMPLE_MAP, dict(bank_samples.EXAMPLE_MAP, version=2)), CaseFileError,
         r"the map example-bank-savings is given twice \(versions 1 and 2\)"),  # fmt: skip
        ((bank_samples.EXAMPLE_MAP, dict(bank_samples.EXAMPLE_MAP, id="example-bank-copy")), AmbiguousLayout,
         "matches more than one layout"),  # fmt: skip
        ((dict(bank_samples.EXAMPLE_MAP, columns={"date": "Txn Date", "narration": "Description", "debit": "Debit",
                                                   "credit": "Credit"}),), CaseFileError,
         "map example-bank-savings v1: the map names no column for balance"),  # fmt: skip
    ],
)
def test_maps_that_cannot_be_used_together_or_at_all_are_refused(tmp_path, raws, error, said):
    with pytest.raises(error, match=said):
        run_case(mapped_case(tmp_path / "case", bank_samples.EXAMPLE, *raws))


def test_a_map_of_a_kind_this_workflow_does_not_read_is_not_its_input(tmp_path):
    other = dict(bank_samples.EXAMPLE_MAP, kind="broker.contract_notes")
    folder = mapped_case(tmp_path / "case", bank_samples.BANK, other, name="bank.csv")
    result = run_case(folder)
    assert result.manifest["maps"] == [] and result.documents[1].layout == "arthtrace.bank_statement_csv/v1"


@pytest.mark.parametrize(
    ("listed", "files", "said"),
    [
        (["missing.json"], {}, "the map missing.json is listed but is not a file"),
        (["broken.json"], {"broken.json": "{not json"}, "the map broken.json is not valid JSON"),
        (["example-bank.csv"], {}, "is listed both as a document and as reference data, a map or a reading"),
        ("map.json", {}, "maps must list the map files"),
    ],
)
def test_a_case_files_maps_are_files_beside_it(tmp_path, listed, files, said):
    folder = mapped_case(tmp_path / "case")
    for name, text in files.items():
        (folder / name).write_text(text)
    case = json.loads((folder / "case.json").read_text())
    (folder / "case.json").write_text(json.dumps(dict(case, maps=listed)))
    with pytest.raises(CaseFileError, match=said):
        load_case(folder)


def test_the_command_line_runs_a_mapped_case_and_tries_a_map_on_a_file(tmp_path, capsys):
    folder = mapped_case(tmp_path / "case")
    assert cli.main(["run", str(folder), "--pack", "ledger_bank", "--out", str(tmp_path / "out")]) == 0
    printed = capsys.readouterr().out
    assert "example-bank.csv  map:example-bank-savings/v1" in printed
    assert "map example-bank-savings v1: Example Bank (made up): savings account download, sha256" in printed
    assert "confirmed by CA-01 on 2026-12-23" in printed
    assert cli.main(["verify", str(folder), str(tmp_path / "out")]) == 0
    capsys.readouterr()
    assert cli.main(["map", "check", str(folder / "example-bank.csv"), str(folder / "map-1.json")]) == 0
    printed = capsys.readouterr().out
    assert "example-bank.csv: header at row 7; 24 lines, rows 8 to 31; the table ends at row 33" in printed
    assert "Opening balance 120000.00 INR, closing balance 1036308.85 INR; every balance follows" in printed
    draft = {key: value for key, value in bank_samples.EXAMPLE_MAP.items() if not key.startswith("confirmed")}
    (tmp_path / "draft.json").write_text(json.dumps(draft))
    assert cli.main(["map", "check", str(folder / "example-bank.csv"), str(tmp_path / "draft.json")]) == 0
    assert "Not confirmed yet: a run reads it once it names the CA who confirmed it" in capsys.readouterr().out
    (tmp_path / "bank.csv").write_bytes(bank_samples.BANK)
    assert cli.main(["map", "check", str(tmp_path / "bank.csv"), str(folder / "map-1.json")]) == 1
    assert "bank.csv does not fit: map example-bank-savings v1: its header row" in capsys.readouterr().out
    broken = bank_samples.EXAMPLE.decode().replace('"2,350.40"', '"2,3,50.40"', 1).encode()
    (tmp_path / "broken.csv").write_bytes(broken)
    assert cli.main(["map", "check", str(tmp_path / "broken.csv"), str(folder / "map-1.json")]) == 2
    said = "Refused: broken.csv, row 9, column Debit: '2,3,50.40' is not a number written 1,23,456.78"
    assert said in capsys.readouterr().err
