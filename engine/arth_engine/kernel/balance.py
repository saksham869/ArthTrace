"""Running balances: a statement that prints the balance after every line, checked line by line.

Broker ledgers and bank statements both print a closing balance after each line. Taken in posting
order, each balance must equal the one before it plus the line's credit less its debit. breaks()
walks each statement's lines and returns every place where that does not hold, and findings() turns
each break into a finding on the two lines, with both balances and the difference. Where a balance
breaks, a line may be missing from the statement, two may be printed out of order, or an amount may
have been misread or changed; a person finds which. The oldest line has no balance before it, so it
is never a break: it gives the opening balance instead.

A line here is any record with sequence (its place in its statement, oldest first), credit, debit
and balance (Money) and source (SourceLocation); the statement is its source document.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ..model import Finding
from .ids import finding_id


@dataclass(frozen=True)
class Break:
    before: Any  # the line whose balance comes first
    line: Any  # the line whose printed balance does not follow from it
    expected: Decimal  # the balance before, plus this line's credit, less its debit
    printed: Decimal  # the balance the statement prints after this line

    @property
    def difference(self) -> Decimal:
        return self.printed - self.expected


def breaks(lines: Iterable[Any]) -> list[Break]:
    """Every break, statement by statement (by file hash), each in posting order."""
    statements: dict[str, list[Any]] = {}
    for line in lines:
        statements.setdefault(line.source.document_sha256, []).append(line)
    found: list[Break] = []
    for sha in sorted(statements):
        listed = sorted(statements[sha], key=lambda line: line.sequence)
        for before, line in zip(listed, listed[1:]):
            expected = before.balance.amount + line.credit.amount - line.debit.amount
            if line.balance.amount != expected:
                found.append(Break(before, line, expected, line.balance.amount))
    return found


def findings(lines: Iterable[Any], *, check_id: str, check_version: str, code: str, noun: str) -> list[Finding]:
    """One high-severity finding per break, on the line before and the line, naming both with their
    page and line (or row). noun is what the statement calls a line, such as "entry"."""
    out: list[Finding] = []
    for found in breaks(lines):
        before, line = found.before, found.line
        record_ids = (before.id, line.id)
        out.append(
            Finding(
                id=finding_id(check_id, check_version, code, record_ids),
                check_id=check_id,
                check_version=check_version,
                code=code,
                severity="high",
                record_ids=record_ids,
                detail={
                    "what": (
                        f"the balance printed after this {noun} is {found.printed}, but the balance before it "
                        f"({before.balance.amount}) plus its credit ({line.credit.amount}) less its debit "
                        f"({line.debit.amount}) is {found.expected}, a difference of {found.difference}"
                    ),
                    "expected": str(found.expected),
                    "printed": str(found.printed),
                    "difference": str(found.difference),
                    "lines": [
                        {"record": item.id, "document_sha256": item.source.document_sha256, "page": item.source.page,
                         "row": item.source.row, "role": role}
                        for item, role in ((before, "the balance before"), (line, f"the {noun}"))
                    ],
                },  # fmt: skip
            )
        )
    return out
