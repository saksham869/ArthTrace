"""A made-up bank statement in ArthTrace's bank statement template, for reconciling the sample funds
ledger (ledger_samples.py) against the bank account its money moves through.

    BANK        2025-26 for the account the sample client pays the broker from: salary, rent and bills,
                the two deposits to the broker on the days the ledger shows them, and the three payouts
                from it a day after the ledger's withdrawals. Every ledger deposit and withdrawal has
                exactly one bank line.
    PROBLEMS    the same account with the 20,000.00 payout of 24 Sep 2025 missing, and a 15,000.00 rent
                payment on 2 Aug 2025, the day after the 15,000.00 deposit, so two bank lines fit it
    NAMED       BANK with the template's two holder columns filled on every line: the sample client's
                name and the account number as a bank prints it, most digits hidden
    OTHER       BANK as another made-up client's statement: the holder check tells it apart (E17)
    WORKBOOK    BANK as an Excel workbook a CA might keep: date cells shown as 01-04-2025, amounts as
                numbers with an empty cell for no debit or credit, and each balance a formula on the
                one above (=H2+G3-F3) with the result Excel saves, binary rounding and all
    CASE        a case.json for the ledger and BANK

The client, the broker, the employer and every amount are made up; no bank issued these files.

    python3 testpack/bank_samples.py    writes them, with the sample ledger, to testpack/out/bank
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import ledger_samples
import xlsx_writer

OPENING = Decimal("120000.00")
HEADER = "date,value_date,narration,reference,currency,debit,credit,balance"
BROKER_IN = "UPI to Sample Broker (made up), funds added"
BROKER_OUT = "Payout from Sample Broker (made up)"
SALARY = "Salary, Example Employer (made up)"
HOLDER = ("Sample Client (made up)", "XXXXXXXX4321")  # as ledger_samples names the client; most digits hidden
OTHER_HOLDER = ("Other Client (made up)", "XXXXXXXX8765")

# (date, narration, reference, debit, credit), oldest first.
LINES = (
    ("2025-04-01", SALARY, "", "0", "85000.00"),
    ("2025-04-03", "Card purchase, Sample Grocers (made up)", "", "2350.40", "0"),
    ("2025-04-07", BROKER_IN, "UPI0000000001", "25000.00", "0"),
    ("2025-04-10", "Rent, April", "", "18000.00", "0"),
    ("2025-05-01", SALARY, "", "0", "85000.00"),
    ("2025-05-03", BROKER_OUT, "NEFT0000000001", "0", "5000.00"),
    ("2025-05-10", "Rent, May", "", "18000.00", "0"),
    ("2025-06-01", SALARY, "", "0", "85000.00"),
    ("2025-06-10", "Rent, June", "", "18000.00", "0"),
    ("2025-07-01", SALARY, "", "0", "85000.00"),
    ("2025-07-15", "Electricity bill", "", "1840.75", "0"),
    ("2025-08-01", SALARY, "", "0", "85000.00"),
    ("2025-08-01", BROKER_IN, "UPI0000000002", "15000.00", "0"),
    ("2025-08-10", "Rent, August", "", "18000.00", "0"),
    ("2025-09-01", SALARY, "", "0", "85000.00"),
    ("2025-09-24", BROKER_OUT, "NEFT0000000002", "0", "20000.00"),
    ("2025-10-01", SALARY, "", "0", "85000.00"),
    ("2025-11-01", SALARY, "", "0", "85000.00"),
    ("2025-12-01", SALARY, "", "0", "85000.00"),
    ("2025-12-12", BROKER_OUT, "NEFT0000000003", "0", "12000.00"),
    ("2026-01-01", SALARY, "", "0", "85000.00"),
    ("2026-02-01", SALARY, "", "0", "85000.00"),
    ("2026-03-01", SALARY, "", "0", "85000.00"),
    ("2026-03-20", "Insurance premium", "", "24500.00", "0"),
)


def statement(
    lines: tuple[tuple[str, str, str, str, str], ...], opening: Decimal = OPENING, holder: tuple[str, str] | None = None
) -> bytes:
    """The CSV, each line with the balance after it; with holder, its name and account number on every line."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER.split(",") + (["account_holder", "account_number"] if holder else []))
    balance = opening
    for day, narration, reference, debit, credit in lines:
        balance += Decimal(credit) - Decimal(debit)
        writer.writerow([day, day, narration, reference, "INR", debit, credit, f"{balance:.2f}"] + list(holder or ()))
    return out.getvalue().encode("utf-8")


def workbook(
    lines: tuple[tuple[str, str, str, str, str], ...], opening: Decimal = OPENING, holder: tuple[str, str] | None = None
) -> bytes:
    """The statement as an Excel workbook: each balance a formula on the balance above, and the result Excel
    would save for it, worked out in binary from left to right as Excel works it out; with holder, its name
    and account number on every line."""
    rows: list[list[object]] = [HEADER.split(",") + (["account_holder", "account_number"] if holder else [])]
    balance = float(opening)
    for at, (day, narration, reference, debit, credit) in enumerate(lines, start=2):
        balance = balance + float(credit) - float(debit)
        above = f"H{at - 1}" if at > 2 else f"{opening:.0f}"
        when = date.fromisoformat(day)
        amounts = [float(debit) or None, float(credit) or None]
        result = xlsx_writer.Formula(f"{above}+G{at}-F{at}", balance)
        rows.append([when, when, narration, reference or None, "INR", *amounts, result, *(holder or ())])
    return xlsx_writer.workbook(rows)


def problems() -> tuple[tuple[str, str, str, str, str], ...]:
    lines = [line for line in LINES if not (line[0] == "2025-09-24" and line[1] == BROKER_OUT)]
    at = next(index for index, line in enumerate(lines) if line[0] == "2025-08-10")
    lines.insert(at, ("2025-08-02", "UPI to Sample Landlord (made up), rent", "UPI0000000099", "15000.00", "0"))
    return tuple(lines)


BANK = statement(LINES)
PROBLEMS = statement(problems())
NAMED = statement(LINES, holder=HOLDER)
OTHER = statement(LINES, holder=OTHER_HOLDER)
WORKBOOK = workbook(LINES)
CONSENT = dict(ledger_samples.CASE["consent"], data_categories=["broker_statements", "bank_statements"])
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-RECON-001",
    "tax_year": "2025-26",
    "consent": CONSENT,
    "documents": ["ledger.pdf", "bank.csv"],
}
FILES = {
    "ledger.pdf": ledger_samples.LEDGER,
    "bank.csv": BANK,
    "bank-problems.csv": PROBLEMS,
    "bank-named.csv": NAMED,
    "bank-other-holder.csv": OTHER,
    "bank.xlsx": WORKBOOK,
}


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in FILES.items():
        (folder / name).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(CASE, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "bank")
    print(f"Wrote {where}")
