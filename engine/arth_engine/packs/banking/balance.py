"""BANK-BALANCE: each closing balance a bank statement prints must follow from the one before it.
Raises E3, "field disagrees" (Engine Spec), as LEDGER-BALANCE does for a funds ledger, with the
kernel's walk (kernel/balance.py): a line may be missing, two may be out of order, or an amount may be
wrong. It sets nothing aside, so a CA's decision on it records the review and changes no figure.
"""
from __future__ import annotations

from arth_engine.kernel import balance
from arth_engine.model import Finding

from .model import BankLine

ID = "BANK-BALANCE"
VERSION = "0.1.0"
CODE = "E3"


def run(records: tuple[object, ...]) -> list[Finding]:
    lines = [record for record in records if isinstance(record, BankLine)]
    return balance.findings(lines, check_id=ID, check_version=VERSION, code=CODE, noun="line")
