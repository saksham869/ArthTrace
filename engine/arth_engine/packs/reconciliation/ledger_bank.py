"""MATCH-LEDGER-BANK: each deposit and withdrawal in a funds ledger, matched to the bank account's lines.

A deposit to the broker leaves the bank as a debit, and a withdrawal from the broker arrives as a
credit. Each pairs with bank lines of the same amount, the same direction and the same currency,
dated within DAYS days of the ledger's transaction date. The kernel's matcher does the pairing: one
to one first, then one ledger entry against up to three bank lines whose amounts add up to it (a
payout split in two, say), or the reverse. Amounts must agree exactly. Settlement bills and other
ledger entries move no money to or from the bank, so they are not matched.

    E15, missing counterpart (high): a deposit or withdrawal with no bank line that fits it. The money
         may have moved through another account, or on a date the statement does not cover.
    E16, ambiguous match (medium): two or more pairings fit; the engine lists them, picks none, and
         the CA decides.

Bank lines that no ledger entry matches are most of a statement (salary, rent, shopping). They raise
nothing and are listed with their status in the working paper; a bank line that names the broker
but has no ledger entry will raise E15 once real statements show how banks name brokers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from arth_engine.kernel.canonical import digest
from arth_engine.kernel.ids import finding_id
from arth_engine.kernel.match import Link, MatchResult, MatchSpec, Side, match
from arth_engine.kernel.rules import RuleInfo
from arth_engine.model import CaseInput, Finding
from arth_engine.workflow import Matching

from ..banking.model import BankLine
from ..funds.model import DEPOSIT, WITHDRAWAL, LedgerEntry

ID = "MATCH-LEDGER-BANK"
VERSION = "0.1.0"
DAYS = 3
MISSING = "E15"
AMBIGUOUS = "E16"
INTO_BANK = "into the bank"
OUT_OF_BANK = "out of the bank"

PARAMS = {
    "pairs": "a ledger deposit with bank debits, a ledger withdrawal with bank credits, in the same currency",
    "amounts": "equal to the paisa",
    "days": DAYS,
    "dates": "the ledger's transaction date against the bank's posting date",
    "passes": "one to one, then one against up to three on the other side; ambiguous answers are listed, never picked",
    "not_matched": "settlement bills and other ledger entries; bank lines no ledger entry fits raise nothing",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="each ledger deposit or withdrawal paired with bank lines of the same amount within three days; a line "
    "that could pair more than one way is listed, never picked",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


def flow(record: LedgerEntry | BankLine) -> str:
    if isinstance(record, LedgerEntry):
        return OUT_OF_BANK if record.kind == DEPOSIT else INTO_BANK
    return INTO_BANK if record.credit.amount else OUT_OF_BANK


def amount(record: LedgerEntry | BankLine) -> Decimal:
    """What moved, as a positive amount: a deposit's credit or a withdrawal's debit, net, and a bank
    line's credit or debit."""
    if isinstance(record, LedgerEntry):
        net = record.credit.amount - record.debit.amount
        return net if record.kind == DEPOSIT else -net
    return record.credit.amount or record.debit.amount


def day(record: LedgerEntry | BankLine) -> date:
    return date.fromisoformat(record.traded if isinstance(record, LedgerEntry) else record.posted)


def _key(record: LedgerEntry | BankLine) -> tuple[str, str]:
    return (record.balance.currency, flow(record))


SPEC = MatchSpec(
    rule_id=ID,
    rule_version=VERSION,
    left=Side("ledger", key=_key, amount=amount, date=day),
    right=Side("bank", key=_key, amount=amount, date=day),
    days=DAYS,
    max_group=3,
)


@dataclass(frozen=True)
class LedgerBankMatch:
    """What MATCH-LEDGER-BANK hands to the computation and the working paper."""

    movements: tuple[LedgerEntry, ...]  # the ledger's deposits and withdrawals, oldest first
    bank: tuple[BankLine, ...]  # every bank line, oldest first
    result: MatchResult

    def link_of(self, record_id: str) -> Link | None:
        return next((link for link in self.result.links if record_id in link.left + link.right), None)

    def status(self, record_id: str) -> str:
        """matched, ambiguous, or, for a ledger entry, missing from the bank; for a bank line, not matched."""
        if self.link_of(record_id) is not None:
            return "matched"
        if any(record_id in item.left + item.right for item in self.result.ambiguous):
            return "ambiguous"
        if any(record_id == entry.id for entry in self.movements):
            return "missing from the bank"
        return "not matched"


def _place(record: LedgerEntry | BankLine, role: str) -> dict[str, Any]:
    source = record.source
    return {"record": record.id, "document_sha256": source.document_sha256, "page": source.page, "row": source.row,
            "role": role}  # fmt: skip


def run(records: tuple[Any, ...], case: CaseInput) -> Matching:
    """Stage 5: the ledger's deposits and withdrawals against the bank lines."""
    movements = tuple(
        sorted(
            (r for r in records if isinstance(r, LedgerEntry) and r.kind in (DEPOSIT, WITHDRAWAL) and amount(r) > 0),
            key=lambda entry: (entry.source.document_sha256, entry.sequence),
        )
    )
    bank = tuple(
        sorted((r for r in records if isinstance(r, BankLine)), key=lambda line: (day(line), line.source.document_sha256,
                                                                                 line.sequence))  # fmt: skip
    )
    result = match(movements, [line for line in bank if amount(line) > 0], SPEC)
    by_id: dict[str, LedgerEntry | BankLine] = {record.id: record for record in movements + bank}
    findings: list[Finding] = []
    for unmatched in result.unmatched:
        if unmatched.side != "left":
            continue
        entry = by_id[unmatched.id]
        assert isinstance(entry, LedgerEntry)
        what, counterpart = ("deposit", "debit") if entry.kind == DEPOSIT else ("withdrawal", "credit")
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, MISSING, (entry.id,)),
                check_id=ID,
                check_version=VERSION,
                code=MISSING,
                severity="high",
                record_ids=(entry.id,),
                detail={
                    "what": (
                        f"the ledger shows a {what} of {amount(entry)} on {entry.traded}, and the bank statement has no "
                        f"{counterpart} of {amount(entry)} within {DAYS} days of it"
                    ),
                    "amount": str(amount(entry)),
                    "date": entry.traded,
                    "days": DAYS,
                    "lines": [_place(entry, "the ledger entry")],
                },
            )
        )
    for item in result.ambiguous:
        members = sorted((by_id[record_id] for record_id in item.left + item.right),
                         key=lambda r: (isinstance(r, BankLine), r.source.document_sha256, r.source.page or 0, r.source.row))
        record_ids = tuple(record.id for record in members)
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, AMBIGUOUS, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=AMBIGUOUS,
                severity="medium",
                record_ids=record_ids,
                detail={
                    "what": f"{item.why}; the engine picks none, so the CA decides which pair",
                    "lines": [_place(record, "a ledger entry" if isinstance(record, LedgerEntry) else "a bank line")
                              for record in members],  # fmt: skip
                },
            )
        )
    missing = sum(1 for finding in findings if finding.code == MISSING)
    note = (
        f"{len(result.links)} of {len(movements)} deposits and withdrawals matched to bank lines within {DAYS} days; "
        f"{missing} with no bank line; {len(result.ambiguous)} ambiguous"
    )
    return Matching(
        result=LedgerBankMatch(movements=movements, bank=bank, result=result),
        groups={"links": result.links, "ambiguities": result.ambiguous, "unmatched": result.unmatched},
        findings=tuple(findings),
        note=note,
    )
