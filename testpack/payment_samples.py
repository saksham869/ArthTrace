"""A made-up company's approved payments in ArthTrace's approved payments template, and its made-up bank's report
of the payments it made, in ArthTrace's bank payment report template, for checking payments against approvals.

    PAYMENTS    March 2026 for Sample Traders (made up): eight payments to its suppliers, approved in four
                batches, each prepared by one person and approved by another. The last is approved for early
                April, after the bank's report ends, so it is not due yet.
    REPORT      Example Bank's (made up) report on the payments it made from Sample Traders' account: each
                March payment paid once, by its payment id, except the fifth, made from the bank's portal with
                no payment id (it pairs by account and amount), and the sixth, which the bank rejected once and
                paid the next day.
    PROBLEMS, PROBLEM_REPORT  the same month with one problem of each kind: a payment approved by the person who
                prepared it (E24), a payment to an account no approval covers (E25), a payment sent to a changed
                account (E26), a payment of 26300.00 approved for 23600.00 (E27), a payment paid twice (E28), a
                payment the bank rejected and nobody sent again (E29), a payment made three days after its window
                (E30), a payment made the day before it was approved (E31), the portal payment made from another
                of the company's accounts (E32), and a portal payment that fits two approved payments (E16)
    WORKBOOK, REPORT_WORKBOOK  PAYMENTS and REPORT as Excel workbooks a firm might keep: dates as date cells,
                amounts as numbers
    CASE        a case.json for PAYMENTS and REPORT; PROBLEM_CASE for PROBLEMS and PROBLEM_REPORT

Sample Traders, Example Bank, every supplier, account, bank code, reference and amount are made up; no
company or bank issued these files.

    python3 testpack/payment_samples.py   writes them to testpack/out/payments and payments-problems
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

import xlsx_writer

HEADER = ["payment_id", "batch_id", "beneficiary", "beneficiary_account", "beneficiary_bank_code", "source_account",
          "currency", "amount", "pay_from", "pay_until", "prepared_by", "approved_by", "approved_on"]  # fmt: skip
REPORT_HEADER = ["payment_id", "bank_reference", "debit_account", "beneficiary", "beneficiary_account",
                 "beneficiary_bank_code", "currency", "amount", "executed_on", "status", "reason"]  # fmt: skip
FROM = "0001 2233 4455"  # Sample Traders' account at Example Bank, written in groups as a list might
OTHER = "0001 2233 9999"  # another of its accounts

# batch id: (approved on, window from, window until)
BATCHES = {
    "BATCH-2603-A": ("2026-03-02", "2026-03-03", "2026-03-06"),
    "BATCH-2603-B": ("2026-03-16", "2026-03-17", "2026-03-20"),
    "BATCH-2603-C": ("2026-03-24", "2026-03-25", "2026-03-27"),
    "BATCH-2604-A": ("2026-03-30", "2026-04-01", "2026-04-03"),
}
# (payment id, batch id, beneficiary, account, bank code, amount, prepared by)
APPROVED = (
    ("P-2603-001", "BATCH-2603-A", "Sample Supplies", "5010 0000 0101", "EXBK0000101", "48500.00", "MAKER-01"),
    ("P-2603-002", "BATCH-2603-A", "Sample Logistics", "6010 0000 0202", "EXBK0000202", "12750.00", "MAKER-02"),
    ("P-2603-003", "BATCH-2603-A", "Sample Packaging", "7010 0000 0303", "SMPB0000303", "23600.00", "MAKER-01"),
    ("P-2603-004", "BATCH-2603-B", "Sample Printing", "8010 0000 0404", "EXBK0000404", "8260.00", "MAKER-02"),
    ("P-2603-005", "BATCH-2603-B", "Sample Facilities", "9010 0000 0505", "SMPB0000505", "15000.00", "MAKER-01"),
    ("P-2603-006", "BATCH-2603-B", "Sample Software", "1110 0000 0606", "EXBK0000606", "35400.00", "MAKER-02"),
    ("P-2603-007", "BATCH-2603-C", "Sample Utilities", "1210 0000 0707", "EXBK0000707", "6240.00", "MAKER-01"),
    ("P-2604-001", "BATCH-2604-A", "Sample Supplies", "5010 0000 0101", "EXBK0000101", "51200.00", "MAKER-01"),
)
PROBLEM_APPROVED = APPROVED[:7] + (
    ("P-2603-008", "BATCH-2603-B", "Sample Maintenance", "1310 0000 0808", "EXBK0000808", "9440.00", "MAKER-02"),
    ("P-2603-009", "BATCH-2603-B", "Sample Security", "1510 0000 1010", "SMPB0001010", "11800.00", "MAKER-01"),
    ("P-2603-010", "BATCH-2603-B", "Sample Security", "1510 0000 1010", "SMPB0001010", "11800.00", "MAKER-01"),
    APPROVED[7],
)
# What the problem list says differently, by payment: approved by the person who prepared it (E24), and a window
# of March and April for the second security payment, so both fit the portal payment of 19 March (E16).
PROBLEM_CHANGES = {"P-2603-002": {"approved_by": "MAKER-02"}, "P-2603-010": {"pay_until": "2026-03-31"}}

# (payment id, bank reference, from account, beneficiary, account, bank code, amount, executed on, status, reason)
LINES = (
    ("P-2603-001", "EXBKN26030300011", FROM, "SAMPLE SUPPLIES", "501000000101", "EXBK0000101", "48500.00", "2026-03-03",
     "paid", ""),
    ("P-2603-002", "EXBKN26030300012", FROM, "SAMPLE LOGISTICS", "601000000202", "EXBK0000202", "12750.00", "2026-03-03",
     "paid", ""),
    ("P-2603-003", "EXBKN26030400013", FROM, "SAMPLE PACKAGING", "701000000303", "SMPB0000303", "23600.00", "2026-03-04",
     "paid", ""),
    ("P-2603-004", "EXBKN26031700014", FROM, "SAMPLE PRINTING", "801000000404", "EXBK0000404", "8260.00", "2026-03-17",
     "paid", ""),
    ("P-2603-006", "", FROM, "SAMPLE SOFTWARE", "111000000606", "EXBK0000606", "35400.00", "2026-03-17", "rejected",
     "the beneficiary's bank did not respond"),
    ("P-2603-006", "EXBKN26031800016", FROM, "SAMPLE SOFTWARE", "111000000606", "EXBK0000606", "35400.00", "2026-03-18",
     "paid", ""),
    ("", "EXBKN26031800017", FROM, "SAMPLE FACILITIES", "901000000505", "SMPB0000505", "15000.00", "2026-03-18", "paid",
     ""),
    ("P-2603-007", "EXBKN26032500018", FROM, "SAMPLE UTILITIES", "121000000707", "EXBK0000707", "6240.00", "2026-03-25",
     "paid", ""),
)  # fmt: skip
PROBLEM_LINES = (
    LINES[0],
    LINES[1],
    LINES[2][:6] + ("26300.00",) + LINES[2][7:],  # E27: paid 26300.00, approved for 23600.00
    ("P-2603-001", "EXBKN26030500019", FROM, "SAMPLE SUPPLIES", "501000000101", "EXBK0000101", "48500.00", "2026-03-05",
     "paid", ""),  # E28: the first payment paid a second time
    ("", "EXBKN26031200020", FROM, "EXAMPLE CONSULTANTS", "141000000999", "EXBK0000999", "27500.00", "2026-03-12", "paid",
     ""),  # E25: no approval covers it
    LINES[3][:4] + ("801000009999",) + LINES[3][5:],  # E26: sent to a changed account
    LINES[4],
    ("", "EXBKN26031800017", OTHER) + LINES[6][3:],  # E32: the portal payment, from another account
    ("P-2603-008", "", FROM, "SAMPLE MAINTENANCE", "131000000808", "EXBK0000808", "9440.00", "2026-03-19", "rejected",
     "the beneficiary's account is closed"),  # E29: rejected, and not sent again by its window's end
    ("", "EXBKN26031900021", FROM, "SAMPLE SECURITY", "151000001010", "SMPB0001010", "11800.00", "2026-03-19", "paid",
     ""),  # E16: fits both security payments
    LINES[5][:7] + ("2026-03-23",) + LINES[5][8:],  # E30: three days after its window closed
    LINES[7][:7] + ("2026-03-23",) + LINES[7][8:],  # E31: the day before it was approved
)  # fmt: skip


def rows(approved: tuple = APPROVED, changes: dict | None = None) -> list[dict[str, str]]:
    """Each approved payment as the template's fields, as text."""
    out = []
    for payment_id, batch, beneficiary, account, bank_code, amount, prepared in approved:
        approved_on, pay_from, pay_until = BATCHES[batch]
        row = {"payment_id": payment_id, "batch_id": batch, "beneficiary": beneficiary, "beneficiary_account": account,
               "beneficiary_bank_code": bank_code, "source_account": FROM, "currency": "INR", "amount": amount,
               "pay_from": pay_from, "pay_until": pay_until, "prepared_by": prepared, "approved_by": "CHECKER-01",
               "approved_on": approved_on}  # fmt: skip
        row.update((changes or {}).get(payment_id, {}))
        out.append(row)
    return out


def report_rows(lines: tuple = LINES) -> list[dict[str, str]]:
    """Each line of the bank's report as the template's fields, as text."""
    return [dict(zip(REPORT_HEADER, (pid, ref, source, name, account, code, "INR", amount, day, status, reason)))
            for pid, ref, source, name, account, code, amount, day, status, reason in lines]  # fmt: skip


def _csv(header: list[str], table: list[dict[str, str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    for row in table:
        writer.writerow([row[column] for column in header])
    return out.getvalue().encode("utf-8")


def _workbook(header: list[str], table: list[dict[str, str]], dates: tuple[str, ...]) -> bytes:
    """A table as an Excel workbook: date cells, and amounts as numbers."""
    cells: list[list[object]] = [list(header)]
    for row in table:
        cells.append([date.fromisoformat(row[column]) if column in dates and row[column]
                      else float(row[column]) if column == "amount" else row[column] or None for column in header])  # fmt: skip
    return xlsx_writer.workbook(cells, sheet="Payments")


def approved_list(approved: tuple = APPROVED, changes: dict | None = None) -> bytes:
    return _csv(HEADER, rows(approved, changes))


def bank_report(lines: tuple = LINES) -> bytes:
    return _csv(REPORT_HEADER, report_rows(lines))


PAYMENTS = approved_list()
REPORT = bank_report()
WORKBOOK = _workbook(HEADER, rows(), ("pay_from", "pay_until", "approved_on"))
REPORT_WORKBOOK = _workbook(REPORT_HEADER, report_rows(), ("executed_on",))
PROBLEMS = approved_list(PROBLEM_APPROVED, PROBLEM_CHANGES)
PROBLEM_REPORT = bank_report(PROBLEM_LINES)
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-PAY-001",
    "tax_year": "2025-26",
    "consent": {
        "notice_version": "synthetic-v1",
        "purposes": ["payment_assurance"],
        "data_categories": ["approved_payments", "bank_payment_reports"],
        "given_at": "2026-12-25T00:00:00+05:30",
        "channel": "synthetic test case",
    },
    "documents": ["approved.csv", "bank-report.csv"],
}
PROBLEM_CASE = dict(CASE, case_ref="SYN-PAY-002")


def write(folder: Path, approved: bytes = PAYMENTS, report: bytes = REPORT, case: dict = CASE) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "approved.csv").write_bytes(approved)
    (folder / "bank-report.csv").write_bytes(report)
    (folder / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out"
    print(write(out / "payments"))
    print(write(out / "payments-problems", PROBLEMS, PROBLEM_REPORT, PROBLEM_CASE))
