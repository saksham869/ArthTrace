"""LEDGER-BALANCE: each closing balance a funds ledger prints must follow from the one before it.
Raises E3, "field disagrees" (Engine Spec): the balance the statement prints disagrees with the
balance its own entries give.

Taken oldest first, every balance must equal the balance before it plus the entry's credit less its
debit. Where it does not, an entry may be missing from the statement, two may be printed out of
order, or an amount may be wrong; the CA finds which. Each break is one finding, high severity, on
the entry and the one before it, with both balances and the difference. The oldest entry has no
balance before it, so it gives the opening balance instead (LEDGER-TOTALS). The walk is the
kernel's (kernel/balance.py), shared with bank statements.

The check sets nothing aside: every entry counts as the statement prints it, so a CA's decision on
the finding records the review and changes no figure.
"""
from __future__ import annotations

from arth_engine.kernel import balance
from arth_engine.model import Finding

from .model import LedgerEntry

ID = "LEDGER-BALANCE"
VERSION = "0.1.0"
CODE = "E3"


def run(records: tuple[object, ...]) -> list[Finding]:
    entries = [record for record in records if isinstance(record, LedgerEntry)]
    return balance.findings(entries, check_id=ID, check_version=VERSION, code=CODE, noun="entry")
