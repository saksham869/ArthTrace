"""A made-up payment gateway's settlement report in ArthTrace's settlement report template, and the made-up bank
statement of the account it pays into, for reconciling settlements against the bank.

    REPORT      March 2026 for Sample Store (made up) at Example Gateway (made up): thirteen payments, a refund, a
                chargeback and an adjustment in four settlements, and one payment not settled yet, taken on the
                report's last day. Each fee is 2% of its payment and the tax on it 18% of the fee, to the paisa.
    BANK        the store's bank account for March: rent, a supplier, the electricity bill, salaries, and the four
                settlements. The first and the fourth print their UTR as the reference; the second prints it in its
                narration only, a day after it was settled; the third prints no UTR at all, a day after.
    PROBLEMS, PROBLEM_BANK  the same month with one problem of each kind: a payment whose credit is 0.38 more than
                its fee and tax give (E20), a sixth settlement whose two lines give different dates (E21), the fourth
                settlement credited 15.00 short (E22), a fifth settlement with no bank line (E15), a second bank credit
                of the third settlement's amount the day after the first (E16), and a payment taken on 12 March and
                not settled by the report's end on 30 March (E23)
    WORKBOOK    REPORT as an Excel workbook a CA might keep: dates as date cells, amounts as numbers
    CASE        a case.json for REPORT and BANK; PROBLEM_CASE for PROBLEMS and PROBLEM_BANK

Sample Store, Example Gateway, every UTR and every amount are made up; no gateway or bank issued these files.

    python3 testpack/settlement_samples.py   writes them to testpack/out/settlements and settlements-problems
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import bank_samples
import xlsx_writer

PAISA = Decimal("0.01")
FEE_RATE = Decimal("0.02")  # 2% of the payment, without tax
TAX_RATE = Decimal("0.18")  # the tax on the fee
HEADER = ["type", "entity_id", "order_id", "created_on", "currency", "amount", "fee", "tax", "debit", "credit",
          "settlement_id", "settlement_utr", "settled_on"]  # fmt: skip
OPENING = Decimal("250000.00")

# settlement id: (UTR, the day it was settled)
SETTLEMENTS = {
    "setl_EX0001": ("EXGWN26030400001", "2026-03-04"),
    "setl_EX0002": ("EXGWN26031100002", "2026-03-11"),
    "setl_EX0003": ("EXGWN26031800003", "2026-03-18"),
    "setl_EX0004": ("EXGWN26032500004", "2026-03-25"),
    "setl_EX0005": ("EXGWN26033000005", "2026-03-30"),
    "setl_EX0006": ("EXGWN26032900006", "2026-03-29"),
}

# (type, entity_id, order_id, created_on, amount, settlement id or "")
LINES = (
    ("payment", "pay_EX0001", "ord_1001", "2026-03-02", "1499.00", "setl_EX0001"),
    ("payment", "pay_EX0002", "ord_1002", "2026-03-02", "2999.00", "setl_EX0001"),
    ("payment", "pay_EX0003", "ord_1003", "2026-03-02", "799.00", "setl_EX0001"),
    ("payment", "pay_EX0004", "ord_1004", "2026-03-03", "4500.00", "setl_EX0001"),
    ("payment", "pay_EX0005", "ord_1005", "2026-03-09", "1250.00", "setl_EX0002"),
    ("payment", "pay_EX0006", "ord_1006", "2026-03-09", "3200.00", "setl_EX0002"),
    ("payment", "pay_EX0007", "ord_1007", "2026-03-10", "650.00", "setl_EX0002"),
    ("refund", "rfnd_EX0001", "ord_1003", "2026-03-10", "799.00", "setl_EX0002"),
    ("payment", "pay_EX0008", "ord_1008", "2026-03-16", "2100.00", "setl_EX0003"),
    ("payment", "pay_EX0009", "ord_1009", "2026-03-16", "999.00", "setl_EX0003"),
    ("payment", "pay_EX0010", "ord_1010", "2026-03-17", "5600.00", "setl_EX0003"),
    ("chargeback", "cbk_EX0001", "ord_1002", "2026-03-17", "2999.00", "setl_EX0003"),
    ("adjustment", "adj_EX0001", "", "2026-03-17", "150.00", "setl_EX0003"),
    ("payment", "pay_EX0011", "ord_1011", "2026-03-23", "1800.00", "setl_EX0004"),
    ("payment", "pay_EX0012", "ord_1012", "2026-03-23", "2750.00", "setl_EX0004"),
    ("payment", "pay_EX0013", "ord_1013", "2026-03-24", "499.00", "setl_EX0004"),
    ("payment", "pay_EX0014", "ord_1014", "2026-03-30", "3999.00", ""),
)
PROBLEM_LINES = LINES[:-1] + (
    ("payment", "pay_EX0015", "ord_1015", "2026-03-27", "1500.00", "setl_EX0005"),
    ("payment", "pay_EX0016", "ord_1016", "2026-03-27", "800.00", "setl_EX0006"),
    ("payment", "pay_EX0017", "ord_1017", "2026-03-27", "1200.00", "setl_EX0006"),
    ("payment", "pay_EX0018", "ord_1018", "2026-03-12", "2200.00", ""),
    LINES[-1],
)
# What the problem report says differently, by entity: a credit 0.38 more than the fee and tax give (E20), and a
# settled date that disagrees with the other line of its settlement (E21).
PROBLEM_CHANGES = {"pay_EX0001": {"credit": "1464.00"}, "pay_EX0017": {"settled_on": "2026-03-30"}}


def charges(amount: Decimal) -> tuple[Decimal, Decimal]:
    """The gateway's fee on a payment, without tax, and the tax on the fee, each to the paisa."""
    fee = (amount * FEE_RATE).quantize(PAISA, rounding=ROUND_HALF_UP)
    return fee, (fee * TAX_RATE).quantize(PAISA, rounding=ROUND_HALF_UP)


def rows(lines: tuple = LINES, changes: dict | None = None) -> list[dict[str, str]]:
    """Each line as the template's fields, as text."""
    out = []
    for kind, entity, order, created, amount_text, settlement in lines:
        amount = Decimal(amount_text)
        fee, tax = charges(amount) if kind == "payment" else (Decimal("0.00"), Decimal("0.00"))
        debit = amount if kind in ("refund", "chargeback") else Decimal("0.00")
        credit = amount - fee - tax if kind in ("payment", "adjustment") else Decimal("0.00")
        utr, settled = SETTLEMENTS[settlement] if settlement else ("", "")
        row = {"type": kind, "entity_id": entity, "order_id": order, "created_on": created, "currency": "INR",
               "amount": f"{amount:.2f}", "fee": f"{fee:.2f}", "tax": f"{tax:.2f}", "debit": f"{debit:.2f}",
               "credit": f"{credit:.2f}", "settlement_id": settlement, "settlement_utr": utr, "settled_on": settled}  # fmt: skip
        row.update((changes or {}).get(entity, {}))
        out.append(row)
    return out


def report(lines: tuple = LINES, changes: dict | None = None) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    for row in rows(lines, changes):
        writer.writerow([row[column] for column in HEADER])
    return out.getvalue().encode("utf-8")


def workbook(lines: tuple = LINES, changes: dict | None = None) -> bytes:
    """The report as an Excel workbook: date cells, and amounts as numbers."""
    table: list[list[object]] = [list(HEADER)]
    for row in rows(lines, changes):
        cells: list[object] = []
        for column in HEADER:
            value = row[column]
            if column in ("created_on", "settled_on"):
                cells.append(date.fromisoformat(value) if value else None)
            elif column in ("amount", "fee", "tax", "debit", "credit"):
                cells.append(float(value))
            else:
                cells.append(value or None)
        table.append(cells)
    return xlsx_writer.workbook(table)


def nets(lines: tuple = LINES, changes: dict | None = None) -> dict[str, Decimal]:
    """Each settlement's net as the report gives it: what its lines gave less what they took."""
    found: dict[str, Decimal] = {}
    for row in rows(lines, changes):
        if row["settlement_id"]:
            found[row["settlement_id"]] = found.get(row["settlement_id"], Decimal("0.00")) + Decimal(row["credit"]) - Decimal(row["debit"])
    return found


GATEWAY = "EXAMPLE GATEWAY"


def bank_lines(net: dict[str, Decimal], problems: bool = False) -> tuple[tuple[str, str, str, str, str], ...]:
    """(date, narration, reference, debit, credit), oldest first, as bank_samples.statement takes them."""
    utr = {settlement: SETTLEMENTS[settlement][0] for settlement in SETTLEMENTS}
    fourth = net["setl_EX0004"] - (Decimal("15.00") if problems else Decimal("0.00"))
    lines = [
        ("2026-03-01", "Rent, store, March", "", "45000.00", "0"),
        ("2026-03-04", f"NEFT CR {GATEWAY} SETTLEMENT", utr["setl_EX0001"], "0", f"{net['setl_EX0001']:.2f}"),
        ("2026-03-06", "Supplier payment, Sample Supplies (made up)", "", "18500.00", "0"),
        ("2026-03-12", f"NEFT CR {utr['setl_EX0002']} {GATEWAY}", "", "0", f"{net['setl_EX0002']:.2f}"),
        ("2026-03-15", "Electricity bill, store", "", "6240.00", "0"),
        ("2026-03-19", f"NEFT CR {GATEWAY}", "", "0", f"{net['setl_EX0003']:.2f}"),
        ("2026-03-25", f"NEFT CR {GATEWAY} SETTLEMENT", utr["setl_EX0004"], "0", f"{fourth:.2f}"),
        ("2026-03-28", "Salaries, store staff", "", "32000.00", "0"),
    ]
    if problems:
        lines.insert(6, ("2026-03-20", "Refund from Sample Supplies (made up)", "", "0", f"{net['setl_EX0003']:.2f}"))
        lines.append(("2026-03-29", f"NEFT CR {GATEWAY} SETTLEMENT", utr["setl_EX0006"], "0", f"{net['setl_EX0006']:.2f}"))
    return tuple(lines)


REPORT = report()
WORKBOOK = workbook()
BANK = bank_samples.statement(bank_lines(nets()), OPENING)
PROBLEMS = report(PROBLEM_LINES, PROBLEM_CHANGES)
PROBLEM_BANK = bank_samples.statement(bank_lines(nets(PROBLEM_LINES, PROBLEM_CHANGES), problems=True), OPENING)
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-SETTLE-001",
    "tax_year": "2025-26",
    "consent": {
        "notice_version": "synthetic-v1",
        "purposes": ["payment_reconciliation"],
        "data_categories": ["gateway_settlements", "bank_statements"],
        "given_at": "2026-12-25T00:00:00+05:30",
        "channel": "synthetic test case",
    },
    "documents": ["settlements.csv", "bank.csv"],
}
PROBLEM_CASE = dict(CASE, case_ref="SYN-SETTLE-002")


def write(folder: Path, settlement_report: bytes = REPORT, bank: bytes = BANK, case: dict = CASE) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settlements.csv").write_bytes(settlement_report)
    (folder / "bank.csv").write_bytes(bank)
    (folder / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out"
    print(write(out / "settlements"))
    print(write(out / "settlements-problems", PROBLEMS, PROBLEM_BANK, PROBLEM_CASE))
