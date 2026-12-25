"""A company's approved payments against its bank's payment report: the first workflow of Payment Assurance.

Each line of the bank's report pairs with the approved payment whose payment id it gives back, or, for a paid
line without one, with the one approved payment to the same account, of its amount, whose approval covers
that day (MATCH-PAYMENT-EXECUTION). Each paid line is checked against its approval: E26 a changed account,
E27 a different amount, E32 another account paid from, E31 paid before approval, E30 paid outside its window;
E28 is a payment paid more than once, E29 one not paid once its window closed, E25 a paid line no approval
covers and E16 a pairing that could go more than one way. PAYMENT-APPROVER adds E24, a payment approved by
the person who prepared it. The files come from testpack/payment_samples.py: a made-up company's approved
payments and a made-up bank's report, each in ArthTrace's template.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import CaseFileError, ConsentMissing, MissingInput, RowError
from arth_engine.export import formula_check
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import PACKS, PAYMENT_EXECUTION
from arth_engine.packs.assurance.adapters import approved_payments, payment_report
from arth_engine.packs.assurance.adapters.approved_payments import ApprovedPaymentsTemplate
from arth_engine.packs.assurance.adapters.payment_report import PaymentReportTemplate
from arth_engine.runner import run

import payment_samples as samples  # testpack is on the path (conftest.py)


def make_case(folder: Path, approved: bytes | None = samples.PAYMENTS, *reports: bytes, case: dict | None = None,
              extra_lists: tuple[bytes, ...] = ()) -> Path:  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for index, blob in enumerate(((approved,) if approved is not None else ()) + extra_lists):
        names.append(f"approved-{index + 1}.{'xlsx' if blob[:2] == b'PK' else 'csv'}")
        (folder / names[-1]).write_bytes(blob)
    for index, blob in enumerate(reports or (samples.REPORT,)):
        names.append(f"bank-report-{index + 1}.{'xlsx' if blob[:2] == b'PK' else 'csv'}")
        (folder / names[-1]).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(dict(case or samples.CASE, documents=names)), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), PAYMENT_EXECUTION, local_ports(folder))


def problems(tmp_path: Path):
    return run_case(make_case(tmp_path / "problems", samples.PROBLEMS, samples.PROBLEM_REPORT, case=samples.PROBLEM_CASE))


def by_payment(result) -> dict[str, tuple[str, str]]:
    matched = result.matched
    return {p.payment_id: (matched.status(p.id), matched.paired_by(p.id)) for p in matched.payments}


def test_every_payment_pairs_with_its_approval_by_its_payment_id_or_by_account_and_amount(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    assert result.findings == ()
    assert by_payment(result) == {
        "P-2603-001": ("paid as approved", "payment id"),
        "P-2603-002": ("paid as approved", "payment id"),
        "P-2603-003": ("paid as approved", "payment id"),
        "P-2603-004": ("paid as approved", "payment id"),
        "P-2603-005": ("paid as approved", "account and amount"),  # made from the bank's portal, with no payment id
        "P-2603-006": ("paid as approved", "payment id"),  # rejected once, then paid the next day
        "P-2603-007": ("paid as approved", "payment id"),
        "P-2604-001": ("not due yet", ""),  # approved for April; the report runs to 25 March
    }
    matched = result.matched
    assert [matched.status(line.id) for line in matched.lines] == ["matched"] * 4 + ["rejected"] + ["matched"] * 3
    totals = result.computed.totals["payments"]
    assert totals["runs_to"] == "2026-03-25" and totals["approved"]["count"] == 8
    assert (totals["flow"]["approved"], totals["flow"]["not_due"], totals["flow"]["paid"]) == (
        Decimal("200950.00"), Decimal("51200.00"), Decimal("149750.00"))  # fmt: skip
    assert totals["lines"]["rejected"] == {"count": 1, "amount": Decimal("35400.00")}


def test_each_kind_of_problem_raises_its_own_exception_once(tmp_path):
    result = problems(tmp_path)
    found = {finding.code: finding for finding in result.findings}
    assert sorted(found) == ["E16", "E24", "E25", "E26", "E27", "E28", "E29", "E30", "E31", "E32"]
    assert len(result.findings) == 10
    assert found["E24"].detail["approved_by"] == "MAKER-02" and found["E24"].severity == "high"
    assert found["E25"].detail["amount"] == "27500.00" and "gives no payment id" in found["E25"].detail["what"]
    assert found["E26"].detail["paid_account"] == "801000009999" and "a different account" in found["E26"].detail["what"]
    assert (found["E27"].detail["difference"], found["E27"].detail["approved"]) == ("2700.00", "23600.00")
    assert (found["E28"].detail["times"], found["E28"].detail["paid_again"]) == (2, "48500.00")
    assert "the beneficiary's account is closed" in found["E29"].detail["what"] and found["E29"].severity == "medium"
    assert (found["E30"].detail["days"], found["E30"].detail["side"], found["E30"].severity) == (3, "after", "medium")
    assert found["E31"].detail["days"] == 1 and "1 day before it was approved" in found["E31"].detail["what"]
    assert found["E32"].detail["paid_from"] == "000122339999"
    assert found["E16"].detail["payments"] == ["P-2603-009", "P-2603-010"] and len(found["E16"].detail["lines"]) == 3
    assert by_payment(result) == {
        "P-2603-001": ("paid more than once", "payment id"),
        "P-2603-002": ("paid as approved", "payment id"),
        "P-2603-003": ("paid with differences", "payment id"),
        "P-2603-004": ("paid with differences", "payment id"),
        "P-2603-005": ("paid with differences", "account and amount"),
        "P-2603-006": ("paid with differences", "payment id"),
        "P-2603-007": ("paid with differences", "payment id"),
        "P-2603-008": ("not paid", ""),
        "P-2603-009": ("ambiguous", ""),
        "P-2603-010": ("ambiguous", ""),
        "P-2604-001": ("not due yet", ""),
    }
    records = {record.id for record in result.records}
    assert all(record in records for finding in result.findings for record in finding.record_ids)


def test_the_flow_accounts_for_every_amount_the_bank_paid(tmp_path):
    flow = problems(tmp_path).computed.totals["payments"]["flow"]
    assert flow == {
        "approved": Decimal("233990.00"), "not_paid": Decimal("9440.00"), "not_due": Decimal("51200.00"),
        "held": Decimal("23600.00"), "paid_again": Decimal("48500.00"), "differences": Decimal("2700.00"),
        "not_approved": Decimal("27500.00"), "held_lines": Decimal("11800.00"), "from_approvals": Decimal("240250.00"),
        "paid": Decimal("240250.00"),
    }  # fmt: skip


def _report_with(*extra: tuple) -> bytes:
    return samples.bank_report(samples.LINES + extra)


def test_a_second_payment_without_its_payment_id_names_the_approval_it_may_repeat(tmp_path):
    again = ("", "EXBKN26030600031", samples.FROM, "SAMPLE SUPPLIES", "501000000101", "EXBK0000101", "48500.00",
             "2026-03-06", "paid", "")  # fmt: skip
    result = run_case(make_case(tmp_path / "case", samples.PAYMENTS, _report_with(again)))
    assert [finding.code for finding in result.findings] == ["E25"]
    detail = result.findings[0].detail
    assert detail["repeats"] == "P-2603-001" and "may pay it a second time" in detail["what"]
    assert [item["role"] for item in detail["lines"]] == ["the bank's line", "the approved payment"]


def test_a_portal_payment_outside_the_approved_window_does_not_pair_by_account_and_amount(tmp_path):
    lines = tuple(line if line[1] != "EXBKN26031800017" else line[:7] + ("2026-03-24",) + line[8:] for line in samples.LINES)
    result = run_case(make_case(tmp_path / "case", samples.PAYMENTS, samples.bank_report(lines)))
    assert sorted(finding.code for finding in result.findings) == ["E25", "E29"]
    assert by_payment(result)["P-2603-005"] == ("not paid", "")


def test_a_payment_id_the_bank_gives_back_in_another_case_still_pairs(tmp_path):
    lines = tuple(line if line[0] != "P-2603-002" else ("p-2603-002",) + line[1:] for line in samples.LINES)
    result = run_case(make_case(tmp_path / "case", samples.PAYMENTS, samples.bank_report(lines)))
    assert result.findings == () and by_payment(result)["P-2603-002"] == ("paid as approved", "payment id")


def test_a_returned_payment_is_not_paid_and_says_why(tmp_path):
    lines = tuple(line if line[1] != "EXBKN26030300012" else line[:8] + ("returned", "the account name does not match")
                  for line in samples.LINES)  # fmt: skip
    result = run_case(make_case(tmp_path / "case", samples.PAYMENTS, samples.bank_report(lines)))
    assert [finding.code for finding in result.findings] == ["E29"]
    assert "the bank returned it on 2026-03-03: the account name does not match" in result.findings[0].detail["what"]
    assert result.computed.totals["payments"]["lines"]["returned"] == {"count": 1, "amount": Decimal("12750.00")}


def test_the_templates_are_recognised_by_their_columns_only():
    approved, report = ApprovedPaymentsTemplate(), PaymentReportTemplate()
    assert approved.detect(samples.PAYMENTS) == approved_payments.LAYOUT
    assert approved.detect(samples.WORKBOOK) == approved_payments.XLSX_LAYOUT
    assert report.detect(samples.REPORT) == payment_report.LAYOUT
    assert report.detect(samples.REPORT_WORKBOOK) == payment_report.XLSX_LAYOUT
    assert approved.detect(samples.REPORT) is None and report.detect(samples.PAYMENTS) is None
    assert "missing columns: approved_on" in approved.explain(samples.PAYMENTS.replace(b",approved_on", b",approved_at"))


def _changed(blob: bytes, header: list[str], row: int, column: str, value: str) -> bytes:
    """A sample file with one cell changed: row as a spreadsheet numbers it, the header being row 1."""
    lines = blob.decode().splitlines()
    cells = lines[row - 1].split(",")
    cells[header.index(column)] = value
    lines[row - 1] = ",".join(cells)
    return ("\n".join(lines) + "\n").encode()


@pytest.mark.parametrize(
    "row, column, value, said",
    [
        (2, "payment_id", "", "is empty"),
        (3, "payment_id", "P-2603-001", "repeats row 2: the same payment id twice in one list"),
        (2, "beneficiary_account", "****0101", "hides some of its characters"),
        (2, "beneficiary_account", "XXXXXXXX0101", "hides some of its characters"),
        (2, "beneficiary_account", "5010/0000", "is not letters and digits"),
        (2, "amount", "0", "is not above zero"),
        (2, "amount", "Rs48500", "is not a plain decimal number"),  # a comma would split the CSV row
        (2, "currency", "RUPEES", "is not a three-letter currency code"),
        (2, "pay_until", "2026-03-02", "is before pay_from, 2026-03-03"),
        (2, "approved_on", "2026-02-30", "is not a real date"),
        (2, "approved_by", "", "is empty"),
    ],
)
def test_an_approved_payment_that_does_not_read_is_refused_at_its_row_and_column(tmp_path, row, column, value, said):
    folder = make_case(tmp_path / "case", _changed(samples.PAYMENTS, samples.HEADER, row, column, value))
    with pytest.raises(RowError) as refused:
        run_case(folder)
    message = str(refused.value)
    assert f"row {row}" in message and column in message and said in message


@pytest.mark.parametrize(
    "row, column, value, said",
    [
        (2, "status", "success", "is not one of paid, rejected, returned"),
        (3, "bank_reference", "EXBKN26030300011", "repeats row 2: the same bank reference twice in one report"),
        (2, "debit_account", "", "is empty"),
        (2, "amount", "-48500.00", "is not above zero"),
        (2, "executed_on", "03/03/2026", "is not a YYYY-MM-DD date"),
        (2, "currency", "USD", "one report is in one currency, not INR, USD"),
    ],
)
def test_a_bank_line_that_does_not_read_is_refused_at_its_row_and_column(tmp_path, row, column, value, said):
    folder = make_case(tmp_path / "case", samples.PAYMENTS, _changed(samples.REPORT, samples.REPORT_HEADER, row, column, value))
    with pytest.raises(RowError) as refused:
        run_case(folder)
    message = str(refused.value)
    assert column in message and said in message


def test_the_files_kept_in_excel_give_the_same_payments_matches_and_totals_as_their_csv(tmp_path):
    from_csv = run_case(make_case(tmp_path / "csv"))
    from_workbooks = run_case(make_case(tmp_path / "xlsx", samples.WORKBOOK, samples.REPORT_WORKBOOK))
    assert by_payment(from_workbooks) == by_payment(from_csv)
    assert from_workbooks.computed.totals == from_csv.computed.totals


def test_both_files_one_currency_each_payment_once_and_the_consent_purpose_are_needed(tmp_path):
    with pytest.raises(MissingInput):
        run_case(make_case(tmp_path / "no-list", None))
    with pytest.raises(CaseFileError, match="the payment id P-2603-001 is in two of the case's files"):
        run_case(make_case(tmp_path / "twice", samples.PAYMENTS, extra_lists=(samples.PROBLEMS,)))
    dollars = samples.REPORT.replace(b",INR,", b",USD,")
    with pytest.raises(CaseFileError, match="in INR, USD; check one currency per case"):
        run_case(make_case(tmp_path / "dollars", samples.PAYMENTS, dollars))
    taxed = dict(samples.CASE, consent=dict(samples.CASE["consent"], purposes=["payment_reconciliation"]))
    with pytest.raises(ConsentMissing, match="payment_assurance"):
        run_case(make_case(tmp_path / "purpose", case=taxed))


def test_two_reports_are_read_together_and_a_reference_in_both_is_refused(tmp_path):
    first, second = samples.bank_report(samples.LINES[:4]), samples.bank_report(samples.LINES[4:])
    together = run_case(make_case(tmp_path / "two", samples.PAYMENTS, first, second))
    assert together.findings == () and by_payment(together) == by_payment(run_case(make_case(tmp_path / "one")))
    with pytest.raises(CaseFileError, match="the bank reference EXBKN26030300011 is in two of the case's files"):
        run_case(make_case(tmp_path / "overlap", samples.PAYMENTS, samples.REPORT, first))


def test_the_same_files_give_the_same_run_and_a_decision_changes_no_figure(tmp_path):
    folder = make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_REPORT, case=samples.PROBLEM_CASE)
    first, again = run_case(folder), run_case(folder)
    assert first.manifest_sha256 == again.manifest_sha256
    finding = next(f for f in first.findings if f.code == "E27")
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    case["decisions"] = [{"exception_id": finding.id, "decision": "accepted", "note": "the supplier refunded 2700.00",
                          "reviewer_ref": "CA-01", "decided_at": "2026-12-25T10:00:00+05:30"}]  # fmt: skip
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    decided = run_case(folder)
    assert decided.manifest_sha256 != first.manifest_sha256
    assert decided.computed.totals == first.computed.totals


def test_the_files_and_the_working_paper(tmp_path):
    folder = make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_REPORT, case=samples.PROBLEM_CASE)
    case = load_case(folder)
    result = run(case, PAYMENT_EXECUTION, local_ports(folder))
    out = tmp_path / "out"
    checked = write_all(result, case, out)
    stored = json.loads((out / "payments.json").read_text(encoding="utf-8"))
    assert [p["status"] for p in stored["payments"]][:4] == [
        "paid more than once", "paid as approved", "paid with differences", "paid with differences",
    ]  # fmt: skip
    assert [line["status"] for line in stored["lines"]].count("not approved") == 1
    assert len((out / "payment_records.jsonl").read_text(encoding="utf-8").splitlines()) == 11 + 12
    book = load_workbook(out / "working_paper.xlsx")
    assert book.sheetnames == ["Cover", "Summary", "Payments", "Bank", "Exceptions", "Sources"]
    assert book["Payments"]["R2"].value == '=SUMIFS(Bank!$J$2:$J$13,Bank!$O$2:$O$13,B2,Bank!$K$2:$K$13,"paid")'
    assert book["Payments"]["S2"].value == "=R2-Q2*I2" and book["Payments"]["T2"].value == "=IF(Q2>1,(Q2-1)*I2,0)"
    assert sorted(row[0] for row in book["Exceptions"].iter_rows(min_row=2, values_only=True)) == [
        "E16", "E24", "E25", "E26", "E27", "E28", "E29", "E30", "E31", "E32",
    ]  # fmt: skip
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])


def test_the_command_line_prints_the_payments(tmp_path, capsys):
    folder = make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_REPORT, case=samples.PROBLEM_CASE)
    out = tmp_path / "out"
    assert cli.main(["run", str(folder), "--pack", "payment_execution", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Approved payments against the bank's payment report, which runs to 2026-03-23" in printed
    assert "7 paid (6 by payment id, 1 by account and amount), of which 5 with a difference and 1 paid more than once" in printed
    assert "1 paid with no approval (₹27,500.00)" in printed and "₹2,40,250.00 paid in all" in printed
    assert "E31 high" in printed and "bank-report-1.csv row 13 (the bank's line)" in printed
    assert cli.main(["verify", str(folder), str(out)]) == 0


def test_the_workflow_is_listed_with_what_it_reads():
    pack = PACKS["payment_execution"]
    assert pack.purpose == "payment_assurance"
    assert pack.inputs == ("company.approved_payments", "bank.payment_report")
    assert "beneficiary_bank_code" in pack.reads and [rule.id for rule in pack.rule_catalog] == [
        "MATCH-PAYMENT-EXECUTION", "PAYMENT-EXECUTION-TOTALS",
    ]  # fmt: skip
