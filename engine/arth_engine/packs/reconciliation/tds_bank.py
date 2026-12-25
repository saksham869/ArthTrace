"""MATCH-TDS-BANK: each payment of interest or a dividend in Form 26AS, found in the client's bank statement.

Interest and dividends reach the client's bank account net of the tax deducted from them, so each line of Form 26AS
under a section for interest or dividends (tds/model.py) pairs with the one bank credit of exactly its net, the amount
paid or credited less the tax deducted, posted within DAYS days of its date of payment or credit. One line pairs with
one bank credit. Lines of any other section, such as salary, reach the bank net of other deductions too, so they are
listed and not compared; so is a line whose tax takes all of it.

    E36, no bank credit (medium): an interest or dividend line with no bank credit of its net within DAYS days. The
         interest may have been added to the deposit itself, as a cumulative deposit's is, or accrued and not yet paid,
         or paid into an account whose statement the case does not have; the CA asks, and notes it.
    E16, ambiguous match (medium): two or more pairings fit; the engine lists them, picks none, and the CA decides.

Bank credits that no line pairs with are most of a statement (salary, transfers, refunds). They raise nothing and are
listed with their status in the working paper.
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
from ..payments.lines import place as bank_place
from ..tds.credit import place
from ..tds.model import TdsLine

ID = "MATCH-TDS-BANK"
VERSION = "0.1.0"
DAYS = 3
NO_CREDIT = "E36"
AMBIGUOUS = "E16"
FOUND = "found"
LINE_STATUSES = (FOUND, "no bank credit", "ambiguous", "not compared")
BANK_STATUSES = (FOUND, "ambiguous", "not matched")
CURRENCY = "INR"

PARAMS = {
    "pairs": "a line of Form 26AS under a section for interest or dividends with a bank credit, in rupees, one each",
    "amounts": "the line's amount paid or credited less its tax deducted, equal to the bank credit to the paisa",
    "days": DAYS,
    "dates": "the line's date of payment or credit against the bank's posting date",
    "sections": "interest: 193 and 194A, or 1019 to 1022 and 393(1) [Table: Sl. No. 5]; dividend: 194, or 1029 and "
    "393(1) [Table: Sl. No. 7]",
    "not_compared": "lines of any other section, and lines whose tax takes all of the payment",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="each payment of interest or a dividend in Form 26AS paired with the one bank credit of its exact net, the "
    "amount paid less the tax deducted, within three days; a pairing that could go more than one way is listed, never "
    "picked",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


def compared(line: TdsLine) -> bool:
    """Whether a line is compared with the bank: interest or a dividend that leaves something after the tax."""
    return bool(line.kind) and line.net > 0


def _key(record: TdsLine | BankLine) -> tuple[str]:
    return (CURRENCY,) if isinstance(record, TdsLine) else (record.balance.currency,)


def _amount(record: TdsLine | BankLine) -> Decimal:
    return record.net if isinstance(record, TdsLine) else record.credit.amount


def _day(record: TdsLine | BankLine) -> date:
    return date.fromisoformat(record.paid_on if isinstance(record, TdsLine) else record.posted)


SPEC = MatchSpec(
    rule_id=ID,
    rule_version=VERSION,
    left=Side("Form 26AS", key=_key, amount=_amount, date=_day),
    right=Side("bank", key=_key, amount=_amount, date=_day),
    days=DAYS,
    max_group=1,
)


@dataclass(frozen=True)
class TdsBankMatch:
    """What MATCH-TDS-BANK hands to the computation and the working paper."""

    lines: tuple[TdsLine, ...]  # every line of tax deducted, by date, then as its file lists it
    bank: tuple[BankLine, ...]  # every bank line, oldest first
    result: MatchResult

    def link_of(self, record_id: str) -> Link | None:
        return next((link for link in self.result.links if record_id in link.left + link.right), None)

    def status(self, record_id: str) -> str:
        """A line's status, one of LINE_STATUSES, or a bank line's, one of BANK_STATUSES."""
        if self.link_of(record_id) is not None:
            return FOUND
        if any(record_id in item.left + item.right for item in self.result.ambiguous):
            return "ambiguous"
        line = next((item for item in self.lines if item.id == record_id), None)
        if line is None:
            return "not matched"
        return "no bank credit" if compared(line) else "not compared"

    def partner_of(self, record_id: str) -> TdsLine | BankLine | None:
        """The record on the other side of a pair: the bank credit a line was found as, or the reverse."""
        link = self.link_of(record_id)
        if link is None:
            return None
        other = link.right[0] if record_id in link.left else link.left[0]
        return next((item for item in (*self.lines, *self.bank) if item.id == other), None)


def run(records: tuple[Any, ...], case: CaseInput) -> Matching:
    """Stage 5: the interest and dividends in Form 26AS against the bank's credits."""
    lines = tuple(
        sorted((r for r in records if isinstance(r, TdsLine)), key=lambda line: (line.paid_on, line.source.document_sha256,
                                                                                 line.sequence))  # fmt: skip
    )
    bank = tuple(
        sorted((r for r in records if isinstance(r, BankLine)), key=lambda line: (line.posted, line.source.document_sha256,
                                                                                  line.sequence))  # fmt: skip
    )
    credits = [line for line in bank if line.credit.amount > 0]
    result = match([line for line in lines if compared(line)], credits, SPEC)
    matched = TdsBankMatch(lines=lines, bank=bank, result=result)
    line_by_id = {line.id: line for line in lines}
    bank_by_id = {line.id: line for line in bank}

    findings: list[Finding] = []
    for item in result.unmatched:
        if item.side != "left":
            continue
        line = line_by_id[item.id]
        what = "interest" if line.kind == "interest" else "a dividend"
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, NO_CREDIT, (line.id,)),
                check_id=ID,
                check_version=VERSION,
                code=NO_CREDIT,
                severity="medium",
                record_ids=(line.id,),
                detail={
                    "what": (
                        f"Form 26AS shows {what} of {line.amount_paid.amount} paid or credited by {line.deductor} "
                        f"({line.tan}) on {line.paid_on}, with {line.tax_deducted.amount} of tax deducted, and the bank "
                        f"statement has no credit of the {line.net} left within {DAYS} days: the interest may have "
                        "been added to the deposit itself, as a cumulative deposit's is, or accrued and not yet paid, or "
                        "paid into an account whose statement the case does not have; the CA asks, and notes it"
                    ),
                    "kind": line.kind,
                    "deductor": line.deductor,
                    "tan": line.tan,
                    "paid_on": line.paid_on,
                    "net": str(line.net),
                    "days": DAYS,
                    "lines": [place(line)],
                },
            )
        )
    for item in result.ambiguous:
        held = sorted((line_by_id[record] for record in item.left),
                      key=lambda line: (line.source.document_sha256, line.source.page or 0, line.source.row))  # fmt: skip
        credited = sorted((bank_by_id[record] for record in item.right),
                          key=lambda line: (line.posted, line.source.document_sha256, line.sequence))  # fmt: skip
        record_ids = tuple(line.id for line in held) + tuple(line.id for line in credited)
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, AMBIGUOUS, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=AMBIGUOUS,
                severity="medium",
                record_ids=record_ids,
                detail={
                    "what": f"{item.why}; the engine picks none, so the CA decides which pair, from the bank's narration",
                    "lines": [place(line, "a line in Form 26AS") for line in held]
                    + [bank_place(line, "a bank credit") for line in credited],
                },
            )
        )
    missing = sum(1 for finding in findings if finding.code == NO_CREDIT)
    note = (
        f"{len(result.links)} of {sum(1 for line in lines if compared(line))} interest and dividend lines found in the "
        f"bank; {missing} with no bank credit, {len(result.ambiguous)} ambiguous; "
        f"{sum(1 for line in lines if not compared(line))} lines of other sections not compared"
    )
    return Matching(
        result=matched,
        groups={"links": result.links, "ambiguities": result.ambiguous, "unmatched": result.unmatched},
        findings=tuple(findings),
        note=note,
    )
