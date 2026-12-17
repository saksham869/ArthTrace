"""LEDGER-BALANCE: each closing balance a funds ledger prints must follow from the one before it.
Raises E3, "field disagrees" (Engine Spec): the balance the statement prints disagrees with the
balance its own entries give.

Taken oldest first, every balance must equal the balance before it plus the entry's credit less its
debit. Where it does not, an entry may be missing from the statement, two may be printed out of
order, or an amount may be wrong; the CA finds which. Each break is one finding, high severity, on
the entry and the one before it, with both balances and the difference. The oldest entry has no
balance before it, so it gives the opening balance instead (LEDGER-TOTALS).

The check sets nothing aside: every entry counts as the statement prints it, so a CA's decision on
the finding records the review and changes no figure.
"""
from __future__ import annotations

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from .model import LedgerEntry

ID = "LEDGER-BALANCE"
VERSION = "0.1.0"
CODE = "E3"


def run(entries: tuple[LedgerEntry, ...]) -> list[Finding]:
    statements: dict[str, list[LedgerEntry]] = {}
    for entry in entries:
        statements.setdefault(entry.source.document_sha256, []).append(entry)
    findings: list[Finding] = []
    for sha in sorted(statements):
        listed = sorted(statements[sha], key=lambda entry: entry.sequence)
        for before, entry in zip(listed, listed[1:]):
            expected = before.balance.amount + entry.credit.amount - entry.debit.amount
            printed = entry.balance.amount
            if printed == expected:
                continue
            record_ids = (before.id, entry.id)
            findings.append(
                Finding(
                    id=finding_id(ID, VERSION, CODE, record_ids),
                    check_id=ID,
                    check_version=VERSION,
                    code=CODE,
                    severity="high",
                    record_ids=record_ids,
                    detail={
                        "what": (
                            f"the balance printed after this entry is {printed}, but the balance before it "
                            f"({before.balance.amount}) plus its credit ({entry.credit.amount}) less its debit "
                            f"({entry.debit.amount}) is {expected}, a difference of {printed - expected}"
                        ),
                        "expected": str(expected),
                        "printed": str(printed),
                        "difference": str(printed - expected),
                        "lines": [
                            {"record": item.id, "document_sha256": sha, "page": item.source.page,
                             "row": item.source.row, "role": role}
                            for item, role in ((before, "the balance before"), (entry, "the entry"))
                        ],
                    },  # fmt: skip
                )
            )
    return findings
