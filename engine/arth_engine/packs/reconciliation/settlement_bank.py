"""MATCH-SETTLEMENT-BANK: each settlement a payment gateway paid out, matched to its bank credit.

A settlement is one bank transfer, so it pairs with one bank line, in the same currency and direction: a
credit for a settlement that pays the merchant, a debit for one that takes money back. The kernel's matcher
pairs them in two passes. First by reference: a settlement whose UTR the bank line prints, in its reference
or anywhere in its narration, pairs with it whatever the amounts. Then, for settlements left, by amount: a
bank line of exactly the settlement's net, posted within DAYS days of the day it was settled. A settlement
whose lines disagree on its UTR or date (E21) is not matched, nor one whose lines net to nothing.

    E22, settlement credited short or over (high): the bank line with the settlement's UTR is not the
         settlement's net. The difference is what the gateway kept back or added, or a fee the report
         does not show.
    E15, missing counterpart (high): a settlement with no bank line of its UTR, and none of its amount
         within DAYS days.
    E16, ambiguous match (medium): two or more pairings fit; the engine lists them, picks none, and the CA
         decides.

Bank lines that no settlement matches are most of a statement (rent, salaries, suppliers). They raise
nothing and are listed with their status in the working paper.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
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
from ..payments.lines import place
from ..payments.settlements import Settlement, group

ID = "MATCH-SETTLEMENT-BANK"
VERSION = "0.1.0"
DAYS = 3
MISSING = "E15"
AMBIGUOUS = "E16"
SHORT = "E22"
SHORTEST_REFERENCE = 6  # a shorter word is not a UTR: NEFT, CR, a bank's code
INTO_BANK = "into the bank"
OUT_OF_BANK = "out of the bank"
SETTLEMENT_STATUSES = (
    "matched", "credited short", "credited over", "ambiguous", "missing from the bank", "lines disagree",
    "nothing to pay",
)  # fmt: skip
BANK_STATUSES = ("matched", "ambiguous", "not matched")

PARAMS = {
    "pairs": "a settlement that pays the merchant with a bank credit, one that takes money back with a bank debit, "
    "in the same currency, one bank line each",
    "references": f"first, a bank line printing the settlement's UTR (a word of {SHORTEST_REFERENCE} or more "
    "characters, in its reference or narration, in any case) pairs with it whatever the amounts",
    "amounts": "then, for settlements left, a bank line equal to the settlement's net to the paisa",
    "days": DAYS,
    "dates": "the day the settlement was settled against the bank's posting date",
    "not_matched": "settlements whose lines disagree on their UTR or date, and settlements that net to nothing",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="each settlement paired with the bank line that prints its UTR, or else with the one bank line of its exact "
    "net within three days; a pairing that could go more than one way is listed, never picked",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


def flow(record: Settlement | BankLine) -> str:
    if isinstance(record, Settlement):
        return INTO_BANK if record.net > 0 else OUT_OF_BANK
    return INTO_BANK if record.credit.amount else OUT_OF_BANK


def amount(record: Settlement | BankLine) -> Decimal:
    """What moved, as a positive amount: a settlement's net, and a bank line's credit or debit."""
    if isinstance(record, Settlement):
        return abs(record.net)
    return record.credit.amount or record.debit.amount


def day(record: Settlement | BankLine) -> date:
    return date.fromisoformat(record.settled_on if isinstance(record, Settlement) else record.posted)


def currency(record: Settlement | BankLine) -> str:
    return record.currency if isinstance(record, Settlement) else record.balance.currency


def references(record: Settlement | BankLine) -> Iterable[str]:
    """A settlement's UTR, and every word of a bank line's reference and narration, in upper case."""
    text = record.utr if isinstance(record, Settlement) else f"{record.reference} {record.narration}"
    return tuple(word.upper() for word in re.split(r"[^0-9A-Za-z]+", text) if len(word) >= SHORTEST_REFERENCE)


def _key(record: Settlement | BankLine) -> tuple[str, str]:
    return (currency(record), flow(record))


SPEC = MatchSpec(
    rule_id=ID,
    rule_version=VERSION,
    left=Side("settlement", key=_key, amount=amount, date=day, references=references),
    right=Side("bank", key=_key, amount=amount, date=day, references=references),
    days=DAYS,
    max_group=1,
)


@dataclass(frozen=True)
class SettlementBankMatch:
    """What MATCH-SETTLEMENT-BANK hands to the computation and the working paper."""

    settlements: tuple[Settlement, ...]  # every settlement in the report, in the order it first shows each
    bank: tuple[BankLine, ...]  # every bank line, oldest first
    result: MatchResult

    def link_of(self, record_id: str) -> Link | None:
        return next((link for link in self.result.links if record_id in link.left + link.right), None)

    def status(self, record_id: str) -> str:
        """A settlement's status, one of SETTLEMENT_STATUSES, or a bank line's, one of BANK_STATUSES."""
        settlement = next((item for item in self.settlements if item.id == record_id), None)
        link = self.link_of(record_id)
        if link is not None:
            if settlement is None or link.difference == 0:
                return "matched"
            return "credited short" if self.difference(settlement) < 0 else "credited over"
        if any(record_id in item.left + item.right for item in self.result.ambiguous):
            return "ambiguous"
        if settlement is None:
            return "not matched"
        if not settlement.agrees:
            return "lines disagree"
        return "nothing to pay" if settlement.net == 0 else "missing from the bank"

    def difference(self, settlement: Settlement) -> Decimal:
        """The bank line less the settlement, each signed as money into the bank: below zero when the merchant
        was paid less than the settlement, or had more taken back. Zero for a settlement not paired."""
        link = self.link_of(settlement.id)
        if link is None:
            return Decimal("0.00")
        return link.difference if settlement.net > 0 else -link.difference

    def paired_by(self, record_id: str) -> str:
        """How a settlement or a bank line was paired: by its UTR, or by its amount and date; "" if it was not."""
        link = self.link_of(record_id)
        if link is None:
            return ""
        return "UTR" if link.kind == "reference" else "amount and date"


def first_line(settlement: Settlement, role: str) -> dict[str, Any]:
    """Where a settlement is in its report: its first line, which a person opens to find the rest."""
    source = settlement.source
    return {"record": settlement.lines[0], "document_sha256": source.document_sha256, "page": source.page,
            "row": source.row, "role": role}  # fmt: skip


def _settled(settlement: Settlement) -> str:
    utr = f", UTR {settlement.utr}" if settlement.utr else ""
    return f"settlement {settlement.settlement_id} of {settlement.net} settled on {settlement.settled_on}{utr}"


def run(records: tuple[Any, ...], case: CaseInput) -> Matching:
    """Stage 5: the report's settlements against the bank lines."""
    settlements = group(records)
    bank = tuple(
        sorted((r for r in records if isinstance(r, BankLine)), key=lambda line: (day(line), line.source.document_sha256,
                                                                                 line.sequence))  # fmt: skip
    )
    matchable = [settlement for settlement in settlements if settlement.agrees and settlement.net != 0]
    result = match(matchable, [line for line in bank if amount(line) > 0], SPEC)
    by_id: dict[str, Settlement | BankLine] = {record.id: record for record in (*settlements, *bank)}
    findings: list[Finding] = []

    matched = SettlementBankMatch(settlements=settlements, bank=bank, result=result)
    for link in result.links:
        if link.difference == 0:
            continue
        settlement, line = by_id[link.left[0]], by_id[link.right[0]]
        assert isinstance(settlement, Settlement) and isinstance(line, BankLine)
        record_ids = (*settlement.lines, line.id)
        signed = matched.difference(settlement)
        what = "short" if signed < 0 else "over"
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, SHORT, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=SHORT,
                severity="high",
                record_ids=record_ids,
                detail={
                    "what": (
                        f"the bank line with the UTR {settlement.utr} of settlement {settlement.settlement_id} is "
                        f"{amount(line)} on {line.posted}, and the settlement, settled on {settlement.settled_on}, is "
                        f"{amount(settlement)}: credited {what} by {abs(signed)}"
                    ),
                    "settlement_id": settlement.settlement_id,
                    "settlement": str(settlement.net),
                    "bank": str(amount(line)),
                    "difference": str(signed),
                    "lines": [first_line(settlement, "the settlement's first line"), place(line, "the bank line")],
                },
            )
        )
    for unmatched in result.unmatched:
        if unmatched.side != "left":
            continue
        settlement = by_id[unmatched.id]
        assert isinstance(settlement, Settlement)
        counterpart = "credit" if settlement.net > 0 else "debit"
        printing = "that prints its UTR, nor one of" if settlement.utr else "of"
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, MISSING, settlement.lines),
                check_id=ID,
                check_version=VERSION,
                code=MISSING,
                severity="high",
                record_ids=settlement.lines,
                detail={
                    "what": (
                        f"the bank statement has no {counterpart} for {_settled(settlement)}: no bank line {printing} "
                        f"{amount(settlement)} within {DAYS} days of it"
                    ),
                    "settlement_id": settlement.settlement_id,
                    "amount": str(amount(settlement)),
                    "date": settlement.settled_on,
                    "days": DAYS,
                    "lines": [first_line(settlement, "the settlement's first line")],
                },
            )
        )
    for item in result.ambiguous:
        members = [by_id[record_id] for record_id in item.left + item.right]
        held = [member for member in members if isinstance(member, Settlement)]
        lines = sorted((member for member in members if isinstance(member, BankLine)),
                       key=lambda line: (line.source.document_sha256, line.source.page or 0, line.source.row))  # fmt: skip
        record_ids = tuple(record for settlement in held for record in settlement.lines) + tuple(l.id for l in lines)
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
                    "settlements": [settlement.settlement_id for settlement in held],
                    "lines": [first_line(settlement, "a settlement's first line") for settlement in held]
                    + [place(line, "a bank line") for line in lines],
                },
            )
        )
    short = sum(1 for finding in findings if finding.code == SHORT)
    missing = sum(1 for finding in findings if finding.code == MISSING)
    by_utr = sum(1 for link in result.links if link.kind == "reference")
    note = (
        f"{len(result.links)} of {len(matchable)} settlements matched to bank lines ({by_utr} by UTR); "
        f"{short} credited short or over; {missing} with no bank line; {len(result.ambiguous)} ambiguous"
    )
    return Matching(
        result=matched,
        groups={"settlements": settlements, "links": result.links, "ambiguities": result.ambiguous,
                "unmatched": result.unmatched},  # fmt: skip
        findings=tuple(findings),
        note=note,
    )
